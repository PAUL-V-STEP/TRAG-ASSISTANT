"""ChromaDB-хранилище готовой версии индекса и поиск по фрагментам."""

from __future__ import annotations

import logging
from typing import Any, Dict, List

from assistant_api.chroma_client import open_chroma
from assistant_api.indexing import _legacy_chunk_text
from assistant_api.llm_client import ProxyAPIClient

logger = logging.getLogger(__name__)


class VectorStore:
    """Обёртка над уже согласованной коллекцией ChromaDB."""

    def __init__(
        self,
        collection_name: str = "rag_collection",
        persist_directory: str = "./chroma_db",
        kb_version: str = "",
        llm_client: ProxyAPIClient | None = None,
        index_version: str = "",
        client: Any | None = None,
        collection: Any | None = None,
    ):
        if collection is None:
            raise ValueError(
                "VectorStore открывается только через IndexManager после проверки ready"
            )
        self.collection_name = collection_name
        self.persist_directory = persist_directory
        self.kb_version = kb_version
        self.index_version = index_version
        self.llm_client = llm_client or ProxyAPIClient()
        self.client = client or open_chroma(persist_directory)
        self.collection = collection

    def _chunk_text(self, text: str, chunk_size: int = 500, overlap: int = 100) -> List[str]:
        """Совместимость с базовыми вызовами; новая сборка использует SourceChunk."""
        return _legacy_chunk_text(text, chunk_size, overlap)

    def _create_embeddings(self, texts: List[str]) -> List[List[float]]:
        result = self.llm_client.embed_many(texts, kind="embed_index")
        expected = self.llm_client.settings.EMBEDDING_DIMENSIONS
        if result.vectors and any(len(vector) != expected for vector in result.vectors):
            raise ValueError(
                "Фактическая размерность embeddings не совпадает с "
                f"EMBEDDING_DIMENSIONS={expected}"
            )
        return result.vectors

    def _create_embedding(
        self,
        text: str,
        kind: str = "embed_retrieval",
        request_uuid: str | None = None,
        origin: str = "request",
        index_version: str | None = None,
    ) -> List[float]:
        result = self.llm_client.embed(
            text,
            kind=kind,
            request_uuid=request_uuid,
            origin=origin,
            index_version=index_version,
        )
        return list(result.response.data[0].embedding)

    def search(
        self,
        query: str,
        top_k: int = 3,
        request_uuid: str | None = None,
        origin: str = "request",
    ) -> List[Dict[str, Any]]:
        query_embedding = self._create_embedding(
            query,
            kind="embed_retrieval",
            request_uuid=request_uuid,
            origin=origin,
        )
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            include=["documents", "metadatas", "distances"],
        )
        documents: list[dict[str, Any]] = []
        ids = (results.get("ids") or [[]])[0]
        texts = (results.get("documents") or [[]])[0]
        distances = (results.get("distances") or [[None]])[0]
        metadatas = (results.get("metadatas") or [[{}]])[0]
        for index, chunk_id in enumerate(ids):
            distance = distances[index] if index < len(distances) else None
            documents.append(
                {
                    "id": chunk_id,
                    "chunk_id": chunk_id,
                    "text": texts[index],
                    "distance": distance,
                    "similarity": 1 - distance if distance is not None else None,
                    "metadata": metadatas[index] if index < len(metadatas) else {},
                }
            )
        return documents

    def get_collection_stats(self) -> Dict[str, Any]:
        return {
            "name": self.collection_name,
            "count": self.collection.count(),
            "persist_directory": self.persist_directory,
            "kb_version": self.kb_version,
            "index_version": self.index_version,
        }
