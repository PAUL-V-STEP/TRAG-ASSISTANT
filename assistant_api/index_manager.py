"""Согласованное открытие и явная пересборка версионированного индекса."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import chromadb

from assistant_api.index_registry import (
    IndexConsistencyError,
    IndexRegistry,
    validate_collection_metadata,
)
from assistant_api.indexing import (
    chunk_canonical_text,
    compute_index_version,
    index_collection_name,
    index_components,
    kb_source_path,
)
from assistant_api.llm_client import LLMError, ProxyAPIClient
from assistant_api.settings import Settings
from assistant_api.vector_store import VectorStore

logger = logging.getLogger(__name__)


class IndexManager:
    def __init__(
        self,
        settings: Settings,
        llm_client: ProxyAPIClient,
        *,
        registry: IndexRegistry | None = None,
        chroma_client: Any | None = None,
    ) -> None:
        self.settings = settings
        self.llm_client = llm_client
        self.registry = registry or IndexRegistry(settings.resolve_path("INDEX_REGISTRY_DB"))
        self._chroma = chroma_client

    @property
    def chroma(self):
        if self._chroma is None:
            self._chroma = chromadb.PersistentClient(path=str(self.settings.chroma_dir()))
        return self._chroma

    def expected(self, kb_version: str) -> tuple[dict[str, Any], str]:
        components = index_components(self.settings, kb_version)
        return components, compute_index_version(components)

    def open_ready(self, kb_version: str) -> VectorStore:
        components, index_version = self.expected(kb_version)
        record = self.registry.require_ready(components)
        name = index_collection_name(index_version)
        try:
            collection = self.chroma.get_collection(name=name)
        except Exception as exc:
            raise IndexConsistencyError(
                f"Коллекция {name} отсутствует или ChromaDB повреждена. "
                "Сохранённая ChromaDB без согласованного реестра не используется. "
                "Выполните --rebuild-index."
            ) from exc
        validate_collection_metadata(collection.metadata, components, record)
        if collection.count() != record["chunks_count"]:
            raise IndexConsistencyError(
                f"Коллекция {name} содержит {collection.count()} фрагментов, "
                f"реестр — {record['chunks_count']}. Требуется --rebuild-index."
            )
        return VectorStore(
            collection_name=name,
            persist_directory=str(self.settings.chroma_dir()),
            kb_version=kb_version,
            index_version=index_version,
            llm_client=self.llm_client,
            client=self.chroma,
            collection=collection,
        )

    def rebuild(self, kb_text: str, kb_path: Path, kb_version: str) -> VectorStore:
        """Полностью пересоздаёт только вычисленную версию текущей конфигурации."""
        components, index_version = self.expected(kb_version)
        name = index_collection_name(index_version)

        # Удаление разрешено только этой явной командой и только выбранной версии.
        try:
            existing = self.chroma.get_collection(name=name)
        except Exception:
            existing = None
        if existing is not None:
            self.chroma.delete_collection(name=name)
        self.registry.delete_version(index_version)
        self.registry.start_build(components)
        record = self.registry.get_version(index_version)
        assert record is not None

        try:
            chunks = chunk_canonical_text(
                kb_text,
                source_path=kb_source_path(kb_path),
                chunk_size=self.settings.CHUNK_SIZE,
                overlap=self.settings.CHUNK_OVERLAP,
            )
            if not chunks:
                raise IndexConsistencyError("База знаний не дала ни одного фрагмента")
            collection = self.chroma.create_collection(
                name=name,
                metadata={
                    **components,
                    "built_utc": record["built_utc"],
                    "hnsw:space": "cosine",
                },
            )
            self.registry.save_chunks(index_version, chunks)

            embeddings: list[list[float]] = []
            expected_dimensions = self.settings.EMBEDDING_DIMENSIONS
            for batch in self.llm_client.embedding_batches([chunk.text for chunk in chunks]):
                try:
                    result = self.llm_client.embed(
                        batch,
                        kind="embed_index",
                        origin="index",
                        index_version=index_version,
                    )
                except LLMError as exc:
                    self._record_attempts(index_version, exc.attempts)
                    raise
                self._record_attempts(index_version, result.attempts)
                vectors = [
                    list(item.embedding)
                    for item in result.response.data
                ]
                if not vectors or any(
                    len(vector) != expected_dimensions for vector in vectors
                ):
                    actual = len(vectors[0]) if vectors else 0
                    raise IndexConsistencyError(
                        "Фактическая размерность embeddings "
                        f"{actual} не совпадает с EMBEDDING_DIMENSIONS={expected_dimensions}; "
                        f"версия {index_version} остаётся building"
                    )
                embeddings.extend(vectors)

            if len(embeddings) != len(chunks):
                raise IndexConsistencyError("Число embeddings не совпадает с числом фрагментов")
            collection.add(
                ids=[chunk.chunk_id for chunk in chunks],
                documents=[chunk.text for chunk in chunks],
                embeddings=embeddings,
                metadatas=[
                    {
                        "position": chunk.position,
                        "source_path": chunk.source_path,
                        "char_start": chunk.char_start,
                        "char_end": chunk.char_end,
                        "text_sha256": chunk.text_sha256,
                    }
                    for chunk in chunks
                ],
            )
            if collection.count() != len(chunks):
                raise IndexConsistencyError("ChromaDB сохранила не все фрагменты")
            self.registry.mark_ready(index_version, len(chunks))
        except Exception:
            # Статус failed намеренно отсутствует: building никогда не используется.
            logger.exception("Построение индекса %s не завершено; статус building", index_version)
            raise

        logger.info("Индекс %s построен: %s фрагментов", index_version, len(chunks))
        return VectorStore(
            collection_name=name,
            persist_directory=str(self.settings.chroma_dir()),
            kb_version=kb_version,
            index_version=index_version,
            llm_client=self.llm_client,
            client=self.chroma,
            collection=collection,
        )

    def _record_attempts(self, index_version: str, attempts) -> None:
        if getattr(self.llm_client, "_accounting", None) is not None:
            return
        for attempt in attempts:
            self.registry.record_call(index_version, attempt)
