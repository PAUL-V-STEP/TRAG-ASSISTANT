"""Коллекции не вытесняют индексы друг друга при размере кеша, как в Windows."""

from __future__ import annotations

import platform
from types import SimpleNamespace

import pytest

from assistant_api.chroma_client import MIN_INDEX_SLOTS, RustBindingsAPI, open_chroma


@pytest.mark.skipif(RustBindingsAPI is None, reason="в этой версии Chroma нет кеша индексов")
def test_small_collections_stay_searchable(tmp_path, monkeypatch):
    if platform.system() != "Windows":
        import chromadb.api.rust as rust

        fake = SimpleNamespace(RLIMIT_NOFILE=0, getrlimit=lambda _kind: (512, 512))
        monkeypatch.setattr(rust, "resource", fake)
    client = open_chroma(tmp_path / "chroma")
    assert client._server.hnsw_cache_size >= MIN_INDEX_SLOTS
    names = [f"collection-{i}" for i in range(16)]
    for name in names:
        client.create_collection(name, metadata={"hnsw:space": "cosine"}).add(
            ids=["a", "b"], embeddings=[[1.0, 0.0], [0.0, 1.0]]
        )
    for name in names * 2:
        found = client.get_collection(name).query(query_embeddings=[[1.0, 0.1]], n_results=1)
        assert found["ids"] == [["a"]]
