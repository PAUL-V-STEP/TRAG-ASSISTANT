from __future__ import annotations

import json
from types import SimpleNamespace

import chromadb

from assistant_api.assembly import SectionAssembler
from assistant_api.context import RequestContext
from assistant_api.index_manager import IndexManager
from assistant_api.index_registry import IndexRegistry
from assistant_api.indexing import kb_source_path
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.references import extract_references, load_reference_catalog
from assistant_api.retrieval import HybridRetriever
from assistant_api.section_chunking import parse_canonical_sections
from assistant_api.settings import load_settings


class FakeEmbeddings:
    def __init__(self, settings):
        self.settings = settings
        self._accounting = object()

    def embedding_batches(self, texts):
        yield texts

    @staticmethod
    def _vector(text):
        return [1.0, 0.0] if "акб" in text.lower() else [0.0, 1.0]

    def embed(self, texts, **kwargs):
        if isinstance(texts, str):
            texts = [texts]
        data = [SimpleNamespace(index=index, embedding=self._vector(text)) for index, text in enumerate(texts)]
        return SimpleNamespace(response=SimpleNamespace(data=data), attempts=[])


def test_real_v2_index_retrieval_markers_and_answer_notice(tmp_path, monkeypatch):
    source = tmp_path / "manual.txt"
    text = (
        "1. ОБСЛУЖИВАНИЕ АКБ\n\n"
        "Профилактические работы выполняют согласно «Инструкции по обслуживанию аккумуляторных батарей» "
        "(документ отсутствует в базе знаний).\n\n"
        "2. ОСМОТР ФУРГОНА\n\n"
        "Осмотрите внутреннюю поверхность фургона и удалите загрязнения. "
        "Дополнительные сведения см. «Руководство по осмотру фургона».\n"
    )
    source.write_text(text, encoding="utf-8")
    catalog_path = tmp_path / "missing_docs.yaml"
    catalog_path.write_text(
        "documents:\n"
        "  - doc_id: battery-instruction\n"
        "    title: Инструкция по обслуживанию аккумуляторных батарей\n"
        "    status: missing\n"
        "    aliases: []\n"
        "    verified_by: owner\n"
        "  - doc_id: cabin-guide\n"
        "    title: Руководство по осмотру фургона\n"
        "    status: in_kb\n"
        "    target_heading: 2. ОСМОТР ФУРГОНА\n"
        "    aliases: []\n"
        "    verified_by: owner\n",
        encoding="utf-8",
    )
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "DATA_FILE": str(source),
            "MISSING_DOCS_FILE": str(catalog_path),
            "CHUNKER_VERSION": "2",
            "EMBEDDING_DIMENSIONS": 1536,
        }
    )
    # Вектора фейка двумерны; проверка фактической размерности подменяется только в тесте.
    monkeypatch.setattr(settings, "EMBEDDING_DIMENSIONS", 2)
    monkeypatch.setattr("assistant_api.index_manager._token_count", lambda _: 1)
    registry = IndexRegistry(tmp_path / "registry.sqlite")
    llm = FakeEmbeddings(settings)
    manager = IndexManager(settings, llm, registry=registry, chroma_client=chromadb.EphemeralClient())
    vector_store = manager.rebuild(text, source, "kb-test")

    pipeline = RAGPipeline.__new__(RAGPipeline)
    pipeline.settings = settings
    pipeline.vector_store = vector_store
    pipeline.index_registry = registry
    pipeline.index_version = vector_store.index_version
    pipeline.kb_text = text
    pipeline.request_log = None
    pipeline.hybrid_retriever = HybridRetriever.from_chroma(
        vector_store.collection, registry, vector_store.index_version
    )
    pipeline.section_assembler = SectionAssembler(
        vector_store.collection, registry, vector_store.index_version, text
    )
    pipeline.reference_catalog = load_reference_catalog(catalog_path)
    sections = parse_canonical_sections(text, source_path=kb_source_path(source))
    pipeline.extracted_references = extract_references(text, sections, catalog=pipeline.reference_catalog)

    retrieval = pipeline._retrieve_context("АКБ", RequestContext(request_no=1, session_id="test"), None)
    assert 1 <= retrieval["context_units_count"] <= settings.CONTEXT_UNITS_K
    assert all(unit["mode"] == "whole" for unit in retrieval["context_units"])
    assert not retrieval["section_incomplete"]
    assert "[Д1]" in retrieval["chunks"]
    assert "Инструкция по обслуживанию аккумуляторных батарей" in retrieval["chunks"]
    assert registry.external_refs(vector_store.index_version)[0]["doc_id"] == "battery-instruction"
    second_section = next(row for row in registry.sections(vector_store.index_version) if row["section_title"] == "2. ОСМОТР ФУРГОНА")
    internal = json.loads(second_section["refs_json"])["refs_internal"]
    assert internal[0]["target_section_id"] == second_section["section_id"]
    assert len(registry.external_refs(vector_store.index_version)) == 1
    assert "[Д2]" not in retrieval["chunks"]

    processed = retrieval["reference_builder"].process_answer("Работы выполняют по инструкции [Д1].")
    assert processed.answer == "Работы выполняют по инструкции ."
    assert processed.ref_notices == [{
        "notice_identity": "doc:battery-instruction",
        "doc_id": "battery-instruction",
        "n": 1,
        "source": "marker",
    }]
    assert "которого нет в моей базе знаний" in processed.notices_text
