from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest

from assistant_api.index_manager import IndexManager
from assistant_api.index_registry import IndexConsistencyError, IndexRegistry
from assistant_api.indexing import (
    chunk_canonical_text,
    compute_index_version,
    index_collection_name,
    index_components,
)
from assistant_api.llm_client import LLMAttempt, LLMError, LLMResult
from assistant_api.section_chunking import (
    chunk_canonical_sections,
    parse_canonical_sections,
)
from assistant_api.settings import load_settings


@pytest.fixture(autouse=True)
def fake_report_tokenizer(monkeypatch):
    monkeypatch.setattr(
        "assistant_api.index_manager._token_count",
        lambda text: len(text.split()),
    )


class FakeCollection:
    def __init__(self, name, metadata):
        self.name = name
        self.metadata = metadata
        self.ids = []
        self.documents = []
        self.embeddings = []
        self.metadatas = []

    def add(self, *, ids, documents, embeddings, metadatas):
        self.ids.extend(ids)
        self.documents.extend(documents)
        self.embeddings.extend(embeddings)
        self.metadatas.extend(metadatas)

    def count(self):
        return len(self.ids)

    def get(self, *, where=None, include=None):
        where = where or {}
        ids = [
            chunk_id
            for chunk_id, metadata in zip(self.ids, self.metadatas)
            if all(metadata.get(key) == value for key, value in where.items())
        ]
        return {"ids": ids}


class FakeChroma:
    def __init__(self):
        self.collections = {}
        self.created = []
        self.deleted = []

    def get_collection(self, name):
        if name not in self.collections:
            raise KeyError(name)
        return self.collections[name]

    def create_collection(self, name, metadata):
        assert name not in self.collections
        collection = FakeCollection(name, dict(metadata))
        self.collections[name] = collection
        self.created.append(name)
        return collection

    def delete_collection(self, name):
        del self.collections[name]
        self.deleted.append(name)


class FakeLLM:
    def __init__(self, dimensions=1536, fail_at=None):
        self.dimensions = dimensions
        self.fail_at = fail_at
        self.calls = []

    def embedding_batches(self, texts):
        for start in range(0, len(texts), 2):
            yield list(texts[start:start + 2])

    def _attempt(self, error=None):
        return LLMAttempt(
            kind="embed_index",
            attempt_no=1,
            model="openai/text-embedding-3-small",
            latency_ms=1,
            embedding_tokens=2,
            total_tokens=2,
            cost_rub=None if error else 0.01,
            cost_source="unknown" if error else "actual",
            http_status=500 if error else 200,
            error_type="ServerError" if error else None,
            origin="index",
        )

    def embed(self, texts, *, kind, origin, index_version=None):
        self.calls.append(list(texts))
        if self.fail_at == len(self.calls):
            attempt = self._attempt(error=True)
            raise LLMError(
                "failure",
                kind=kind,
                model="openai/text-embedding-3-small",
                attempts=[attempt],
                http_status=500,
                error_type="ServerError",
            )
        response = SimpleNamespace(
            data=[
                SimpleNamespace(index=index, embedding=[0.1] * self.dimensions)
                for index, _ in enumerate(texts)
            ]
        )
        return LLMResult(response=response, attempts=[self._attempt()])


def settings_for(tmp_path, **overrides):
    return load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "CHUNK_SIZE": 120,
            "CHUNK_OVERLAP": 0,
            **overrides,
        }
    )


def source_text():
    return "Фрагмент руководства с достаточным количеством текста для индексации. " + "x" * 60


def ready_registry(tmp_path, settings, kb_version="kb"):
    registry = IndexRegistry(tmp_path / "registry.sqlite")
    components = index_components(settings, kb_version)
    index_version = registry.start_build(components)
    if settings.CHUNKER_VERSION == "2":
        sections = parse_canonical_sections(
            source_text(),
            source_path="manual.txt",
            section_context_prefix=settings.SECTION_CONTEXT_PREFIX,
        )
        chunks = chunk_canonical_sections(
            source_text(),
            source_path="manual.txt",
            chunk_size=settings.CHUNK_SIZE,
            overlap=settings.CHUNK_OVERLAP,
            section_context_prefix=settings.SECTION_CONTEXT_PREFIX,
        )
    else:
        sections = []
        chunks = chunk_canonical_text(
            source_text(),
            source_path="manual.txt",
            chunk_size=settings.CHUNK_SIZE,
            overlap=settings.CHUNK_OVERLAP,
        )
    registry.save_chunks(index_version, chunks, sections=sections)
    registry.mark_ready(index_version, len(chunks))
    return registry, components, index_version


def test_only_ready_computed_version_can_be_opened(tmp_path):
    settings = settings_for(tmp_path)
    registry = IndexRegistry(tmp_path / "registry.sqlite")
    components = index_components(settings, "kb")
    manager = IndexManager(settings, FakeLLM(), registry=registry, chroma_client=FakeChroma())
    with pytest.raises(IndexConsistencyError, match="отсутствует"):
        manager.open_ready("kb")

    index_version = registry.start_build(components)
    with pytest.raises(IndexConsistencyError, match="building"):
        manager.open_ready("kb")
    assert index_version == compute_index_version(components)


def test_metadata_mismatch_stops_without_overwrite(tmp_path):
    settings = settings_for(tmp_path)
    registry, components, index_version = ready_registry(tmp_path, settings)
    record = registry.get_version(index_version)
    name = index_collection_name(index_version)
    metadata = {
        **components,
        "built_utc": record["built_utc"],
        "hnsw:space": "cosine",
        "chunk_size": settings.CHUNK_SIZE + 1,
    }
    chroma = FakeChroma()
    chroma.collections[name] = FakeCollection(name, metadata)
    manager = IndexManager(settings, FakeLLM(), registry=registry, chroma_client=chroma)
    with pytest.raises(IndexConsistencyError, match="Метаданные"):
        manager.open_ready("kb")
    assert chroma.deleted == []
    assert chroma.created == []


def test_saved_chroma_without_registry_is_not_consistent(tmp_path):
    settings = settings_for(tmp_path)
    registry, components, index_version = ready_registry(tmp_path, settings)
    record = registry.get_version(index_version)
    name = index_collection_name(index_version)
    chroma = FakeChroma()
    chroma.collections[name] = FakeCollection(
        name,
        {**components, "built_utc": record["built_utc"], "hnsw:space": "cosine"},
    )
    chroma.collections[name].ids = ["existing"]
    missing_registry = IndexRegistry(tmp_path / "lost" / "registry.sqlite")
    manager = IndexManager(
        settings,
        FakeLLM(),
        registry=missing_registry,
        chroma_client=chroma,
    )
    with pytest.raises(IndexConsistencyError, match="отсутствует"):
        manager.open_ready("kb")
    assert chroma.created == []


def test_rebuild_creates_stable_ids_and_records_calls(tmp_path):
    settings = settings_for(tmp_path)
    registry = IndexRegistry(tmp_path / "registry.sqlite")
    chroma = FakeChroma()
    llm = FakeLLM()
    manager = IndexManager(settings, llm, registry=registry, chroma_client=chroma)
    store = manager.rebuild(source_text(), tmp_path / "manual.txt", "kb")
    components, index_version = manager.expected("kb")

    assert store.index_version == index_version
    assert registry.get_version(index_version)["status"] == "ready"
    assert len(registry.calls(index_version)) == len(llm.calls)
    collection = chroma.collections[index_collection_name(index_version)]
    assert collection.ids[0] == chunk_canonical_text(
        source_text(),
        source_path="manual.txt",
        chunk_size=120,
        overlap=0,
    )[0].chunk_id
    assert collection.metadatas[0]["source_path"] == "manual.txt"
    assert len(collection.embeddings[0]) == 1536

    calls_before = len(llm.calls)
    opened = manager.open_ready("kb")
    assert opened.collection is collection
    assert len(llm.calls) == calls_before


def test_rebuild_touches_only_selected_version(tmp_path):
    settings = settings_for(tmp_path)
    registry, other_components, other_version = ready_registry(
        tmp_path, settings, kb_version="other-kb"
    )
    chroma = FakeChroma()
    other_name = index_collection_name(other_version)
    other_record = registry.get_version(other_version)
    chroma.collections[other_name] = FakeCollection(
        other_name,
        {
            **other_components,
            "built_utc": other_record["built_utc"],
            "hnsw:space": "cosine",
        },
    )
    manager = IndexManager(settings, FakeLLM(), registry=registry, chroma_client=chroma)
    manager.rebuild(source_text(), tmp_path / "manual.txt", "kb")
    _, selected_version = manager.expected("kb")
    manager.rebuild(source_text(), tmp_path / "manual.txt", "kb")

    assert other_name in chroma.collections
    assert registry.get_version(other_version)["status"] == "ready"
    assert set(chroma.deleted) == {index_collection_name(selected_version)}
    assert registry.get_version(selected_version)["status"] == "ready"


def test_failed_batch_leaves_building_and_preserves_call_log(tmp_path):
    settings = settings_for(tmp_path)
    registry = IndexRegistry(tmp_path / "registry.sqlite")
    llm = FakeLLM(fail_at=1)
    manager = IndexManager(settings, llm, registry=registry, chroma_client=FakeChroma())
    with pytest.raises(LLMError):
        manager.rebuild(source_text(), tmp_path / "manual.txt", "kb")
    _, index_version = manager.expected("kb")
    assert registry.get_version(index_version)["status"] == "building"
    assert len(registry.calls(index_version)) == 1
    with pytest.raises(IndexConsistencyError):
        manager.open_ready("kb")


def test_dimension_mismatch_leaves_version_unusable(tmp_path):
    settings = settings_for(tmp_path)
    registry = IndexRegistry(tmp_path / "registry.sqlite")
    manager = IndexManager(
        settings,
        FakeLLM(dimensions=1535),
        registry=registry,
        chroma_client=FakeChroma(),
    )
    with pytest.raises(IndexConsistencyError, match="размерность"):
        manager.rebuild(source_text(), tmp_path / "manual.txt", "kb")
    _, index_version = manager.expected("kb")
    assert registry.get_version(index_version)["status"] == "building"
    assert len(registry.calls(index_version)) == 1


def test_v2_metadata_embedding_text_report_and_missing_docs_hash(tmp_path):
    missing_docs = tmp_path / "missing_docs.yaml"
    missing_docs.write_text("version: 1\n", encoding="utf-8")
    settings = settings_for(
        tmp_path,
        CHUNK_OVERLAP=20,
        MISSING_DOCS_FILE=str(missing_docs),
    )
    registry = IndexRegistry(tmp_path / "registry.sqlite")
    chroma = FakeChroma()
    llm = FakeLLM()
    manager = IndexManager(settings, llm, registry=registry, chroma_client=chroma)
    source = "1. ГЛАВА\n\n" + "а" * 100 + "\n\nКороткий хвост."

    manager.rebuild(source, tmp_path / "manual.txt", "kb")
    _, index_version = manager.expected("kb")
    chunks = chunk_canonical_sections(
        source,
        source_path="manual.txt",
        chunk_size=120,
        overlap=20,
    )
    collection = chroma.collections[index_collection_name(index_version)]

    assert len(chunks) == 2
    assert sum(llm.calls, []) == [chunk.embedding_text for chunk in chunks]
    assert collection.documents == [chunk.text for chunk in chunks]
    rows = registry.chunks(index_version)
    metadata_fields = (
        "section_id",
        "section_no",
        "section_part_no",
        "section_parts_total",
        "section_char_start",
        "section_char_end",
        "section_norm_sha256",
        "section_path",
        "section_kind",
        "char_start",
        "char_end",
        "text_sha256",
        "embedding_text_sha256",
    )
    for row, metadata, chunk in zip(rows, collection.metadatas, chunks):
        for field in metadata_fields:
            assert row[field] == metadata[field] == getattr(chunk, field)
    sections = registry.sections(index_version)
    assert len(sections) == 1
    assert sections[0]["parts_total"] == 2
    assert sections[0]["section_title"] == "1. ГЛАВА"
    assert registry.get_version(index_version)["missing_docs_sha256"] == hashlib.sha256(
        missing_docs.read_bytes()
    ).hexdigest()

    assert manager.last_report_path == tmp_path / "reports" / f"index_{index_version}.md"
    report = manager.last_report_path.read_text(encoding="utf-8")
    assert "| section_no | section_id | section_path | chars | parts_total | режим |" in report
    assert "| position | chunk_id | section_part_no/parts_total | chars | tokens |" in report
    assert "| 0 |" in report and "| 1 |" in report
    assert "1/2" in report and "2/2" in report
    assert "- Разделов: 1" in report
    assert "- Частей: 2" in report


def test_open_ready_rejects_incomplete_chroma_section(tmp_path):
    settings = settings_for(tmp_path)
    registry = IndexRegistry(tmp_path / "registry.sqlite")
    chroma = FakeChroma()
    manager = IndexManager(settings, FakeLLM(), registry=registry, chroma_client=chroma)
    manager.rebuild(source_text(), tmp_path / "manual.txt", "kb")
    _, index_version = manager.expected("kb")
    collection = chroma.collections[index_collection_name(index_version)]
    collection.metadatas[0]["section_id"] = "missing-section"

    with pytest.raises(IndexConsistencyError, match="Требуется --rebuild-index"):
        manager.open_ready("kb")


def test_chunker_v1_remains_supported_without_section_metadata(tmp_path):
    settings = settings_for(tmp_path, CHUNKER_VERSION="1")
    registry = IndexRegistry(tmp_path / "registry.sqlite")
    chroma = FakeChroma()
    llm = FakeLLM()
    manager = IndexManager(settings, llm, registry=registry, chroma_client=chroma)

    manager.rebuild(source_text(), tmp_path / "manual.txt", "kb")
    _, index_version = manager.expected("kb")
    expected = chunk_canonical_text(
        source_text(),
        source_path="manual.txt",
        chunk_size=120,
        overlap=0,
    )
    collection = chroma.collections[index_collection_name(index_version)]

    assert collection.ids == [chunk.chunk_id for chunk in expected]
    assert collection.documents == [chunk.text for chunk in expected]
    assert sum(llm.calls, []) == [chunk.text for chunk in expected]
    assert "section_id" not in collection.metadatas[0]
    assert registry.sections(index_version) == []
    assert registry.chunks(index_version)[0]["section_id"] is None
    assert manager.open_ready("kb").collection is collection
