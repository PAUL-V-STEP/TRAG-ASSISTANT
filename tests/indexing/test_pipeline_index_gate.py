from __future__ import annotations

import pytest

from assistant_api.index_registry import IndexConsistencyError
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import load_settings
from assistant_api.vector_store import VectorStore


def test_pipeline_does_not_autobuild_missing_index(tmp_path):
    source = tmp_path / "manual.txt"
    source.write_text(
        "Достаточно длинный фрагмент руководства для локальной проверки индекса. "
        + "x" * 70,
        encoding="utf-8",
    )
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path / "data"),
            "DATA_FILE": str(source),
        }
    )
    with pytest.raises(IndexConsistencyError, match="--rebuild-index"):
        RAGPipeline(settings=settings, llm_client=object())
    assert not settings.chroma_dir().exists()
    assert not settings.resolve_path("CACHE_DIR").exists()


def test_vector_store_cannot_create_collection_without_manager():
    with pytest.raises(ValueError, match="IndexManager"):
        VectorStore(collection_name="must-not-be-created", llm_client=object())
