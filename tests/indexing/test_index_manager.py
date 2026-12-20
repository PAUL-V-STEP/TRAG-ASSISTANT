from __future__ import annotations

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
from assistant_api.settings import load_settings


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
    chunks = chunk_canonical_text(
        source_text(),
        source_path="manual.txt",
        chunk_size=settings.CHUNK_SIZE,
        overlap=settings.CHUNK_OVERLAP,
    )
    registry.save_chunks(index_version, chunks)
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
