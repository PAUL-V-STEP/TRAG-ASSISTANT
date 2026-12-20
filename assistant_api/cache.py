"""Кеш cache_v2: полная подпись ответа, stable index_version и два TTL."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from assistant_api.indexing import canonical_json
from assistant_api.settings import get_settings

RESPONSE_SCHEMA_VERSION = "1"
POSTPROCESSING_VERSION = "1"
QA_HYBRID_VERSION = "1"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def query_hash(query: str) -> str:
    return hashlib.sha256(query.strip().encode("utf-8")).hexdigest()


def make_cache_key(query_hash: str, signature: dict[str, Any]) -> str:
    payload = {"query_hash": query_hash, "signature": signature}
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


_SCHEMA = """
CREATE TABLE IF NOT EXISTS cache_v2 (
    cache_key TEXT PRIMARY KEY,
    query_hash TEXT NOT NULL,
    query TEXT NOT NULL,
    signature_json TEXT NOT NULL,
    index_version TEXT NOT NULL CHECK(length(index_version) > 0),
    generation_model TEXT NOT NULL,
    normalizer_model TEXT NOT NULL,
    normalizer_version TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    response_schema_version TEXT NOT NULL,
    reasoning_effort TEXT NOT NULL,
    temperature REAL,
    postprocessing_version TEXT NOT NULL,
    qa_hybrid_version TEXT NOT NULL,
    canonical TEXT,
    intent TEXT,
    node TEXT,
    maintenance_level TEXT,
    embedding TEXT,
    answer TEXT NOT NULL,
    answer_source TEXT NOT NULL,
    context TEXT,
    created_utc TEXT NOT NULL,
    cache_ttl_s INTEGER NOT NULL,
    semantic_ttl_s INTEGER NOT NULL,
    cache_ref_request_uuid TEXT
);
CREATE INDEX IF NOT EXISTS idx_cache_v2_exact
    ON cache_v2(query_hash, index_version, cache_key);
CREATE INDEX IF NOT EXISTS idx_cache_v2_semantic
    ON cache_v2(index_version, signature_json);
"""


class RAGCache:
    """Новый кеш; старая таблица cache не мигрируется и не читается."""

    def __init__(
        self,
        db_path: str = "rag_cache.db",
        embed_fn: Optional[Callable[[str], List[float]]] = None,
        settings=None,
        kb_version: str = "",
        index_version: str = "",
        prompt_version: str = "1",
        generation_model: str | None = None,
        normalizer_model: str | None = None,
    ):
        self.settings = settings or get_settings()
        if not index_version:
            raise ValueError("cache_v2 требует непустой index_version")
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.embed_fn = embed_fn
        self.kb_version = kb_version
        self.index_version = index_version
        self.prompt_version = prompt_version
        self.generation_model = generation_model or self.settings.LLM_MODEL
        self.normalizer_model = normalizer_model or self.settings.NORMALIZER_MODEL
        self.semantic_threshold = self.settings.SEMANTIC_CACHE_MIN_SIMILARITY
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                conn.execute("PRAGMA user_version=2")
            elif version != 2:
                raise ValueError(f"Неподдерживаемая версия cache_v2: {version}")

    def _signature(
        self,
        canonical: str | None,
        intent: str | None,
        node: str | None,
        maintenance_level: str | None,
    ) -> dict[str, Any]:
        del canonical  # Канонический вопрос хранится, но не блокирует semantic lookup.
        return {
            "index_version": self.index_version,
            "generation_model": self.generation_model,
            "normalizer_model": self.normalizer_model,
            "normalizer_version": self.settings.NORMALIZER_VERSION,
            "prompt_version": self.prompt_version,
            "response_schema_version": RESPONSE_SCHEMA_VERSION,
            "reasoning_effort": self.settings.LLM_REASONING_EFFORT,
            "temperature": self.settings.LLM_TEMPERATURE,
            "llm_max_tokens": self.settings.LLM_MAX_TOKENS,
            "normalizer_max_tokens": self.settings.NORMALIZER_MAX_TOKENS,
            "retriever_top_k": self.settings.RETRIEVER_TOP_K,
            "postprocessing_version": POSTPROCESSING_VERSION,
            "qa_hybrid_version": (
                f"{QA_HYBRID_VERSION}:number_check={int(self.settings.QA_HYBRID_NUMBER_CHECK)}"
            ),
            "intent": intent or "",
            "node": node or "",
            "maintenance_level": maintenance_level or "",
        }

    @staticmethod
    def _normalized_query(query: str, standalone: str | None) -> str:
        return (standalone if standalone is not None else query).strip()

    def _cosine_similarity(self, a: List[float], b: List[float]) -> float:
        va = np.asarray(a, dtype=np.float64)
        vb = np.asarray(b, dtype=np.float64)
        if va.shape != vb.shape:
            return -1.0
        denominator = np.linalg.norm(va) * np.linalg.norm(vb)
        if denominator == 0:
            return 0.0
        return float(np.dot(va, vb) / denominator)

    @staticmethod
    def _expired(created_utc: str, *ttl_values: int) -> bool:
        try:
            created = datetime.fromisoformat(created_utc)
            if created.tzinfo is None:
                return True
            age = (utc_now() - created.astimezone(timezone.utc)).total_seconds()
        except (TypeError, ValueError):
            return True
        return any(ttl > 0 and age > ttl for ttl in ttl_values)

    def get(
        self,
        query: str,
        cache_key: str | None = None,
        standalone: str | None = None,
        slots: dict | None = None,
        canonicalization: bool | None = None,
        canonical: str | None = None,
        request_uuid: str | None = None,
        origin: str = "request",
    ) -> Optional[Dict[str, Any]]:
        del cache_key, canonicalization  # Старый ключ и схема не участвуют в cache_v2.
        normalized = self._normalized_query(query, standalone)
        if not normalized:
            return None
        slots = slots or {}
        signature = self._signature(
            canonical,
            slots.get("intent"),
            slots.get("node"),
            slots.get("maintenance_level"),
        )
        signature_json = canonical_json(signature)
        qh = query_hash(normalized)
        full_key = make_cache_key(qh, signature)

        if self.settings.EXACT_CACHE_ENABLED:
            with self._connect() as conn:
                row = conn.execute(
                    """
                    SELECT * FROM cache_v2
                    WHERE cache_key=? AND query_hash=? AND index_version=?
                    """,
                    (full_key, qh, self.index_version),
                ).fetchone()
            if row is not None and not self._expired(row["created_utc"], row["cache_ttl_s"]):
                return self._hit(row, "exact", 1.0)

        if not self.settings.SEMANTIC_CACHE_ENABLED or not self.embed_fn:
            return None
        query_embedding = self.embed_fn(
            normalized,
            request_uuid=request_uuid,
            origin=origin,
        )
        if query_embedding is None:
            return None
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM cache_v2
                WHERE index_version=? AND signature_json=? AND embedding IS NOT NULL
                """,
                (self.index_version, signature_json),
            ).fetchall()

        best: tuple[float, sqlite3.Row] | None = None
        for row in rows:
            if self._expired(
                row["created_utc"],
                row["cache_ttl_s"],
                row["semantic_ttl_s"],
            ):
                continue
            try:
                cached_embedding = json.loads(row["embedding"])
            except (TypeError, json.JSONDecodeError):
                continue
            similarity = self._cosine_similarity(query_embedding, cached_embedding)
            if similarity < self.semantic_threshold:
                continue
            if best is None or similarity > best[0]:
                best = (similarity, row)
        if best is None:
            return None
        return self._hit(best[1], "semantic", round(best[0], 4))

    @staticmethod
    def _hit(row: sqlite3.Row, match_type: str, similarity: float) -> dict[str, Any]:
        try:
            context = json.loads(row["context"]) if row["context"] else None
        except json.JSONDecodeError:
            context = None
        return {
            "query": row["query"],
            "answer": row["answer"],
            "context": context,
            "created_at": row["created_utc"],
            "created_utc": row["created_utc"],
            "from_cache": True,
            "match_type": match_type,
            "similarity": similarity,
            "answer_source": row["answer_source"],
            "cache_ref_request_uuid": row["cache_ref_request_uuid"],
            "index_version": row["index_version"],
            "cache_key": row["cache_key"],
        }

    def set(
        self,
        query: str,
        answer: str,
        context: list | None = None,
        standalone: str | None = None,
        canonical: str | None = None,
        intent: str | None = None,
        node: str | None = None,
        maintenance_level: str | None = None,
        cache_key: str | None = None,
        answer_source: str = "rag",
        status: str = "ok",
        cost_accounted: bool = True,
        cache_ref_request_uuid: str | None = None,
        request_uuid: str | None = None,
        origin: str = "request",
    ) -> str | None:
        del cache_key  # Старый одно-query_hash ключ намеренно не используется.
        if status != "ok" or not cost_accounted:
            return None
        normalized = self._normalized_query(query, standalone)
        if not normalized:
            return None
        signature = self._signature(canonical, intent, node, maintenance_level)
        qh = query_hash(normalized)
        full_key = make_cache_key(qh, signature)
        embedding_json = None
        if self.settings.SEMANTIC_CACHE_ENABLED and self.embed_fn:
            embedding = self.embed_fn(
                normalized,
                request_uuid=request_uuid,
                origin=origin,
            )
            if embedding is not None:
                embedding_json = json.dumps(
                    embedding,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO cache_v2 (
                    cache_key, query_hash, query, signature_json, index_version,
                    generation_model, normalizer_model, normalizer_version,
                    prompt_version, response_schema_version, reasoning_effort,
                    temperature, postprocessing_version, qa_hybrid_version,
                    canonical, intent, node, maintenance_level, embedding,
                    answer, answer_source, context, created_utc,
                    cache_ttl_s, semantic_ttl_s, cache_ref_request_uuid
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                          ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    full_key,
                    qh,
                    normalized,
                    canonical_json(signature),
                    self.index_version,
                    self.generation_model,
                    self.normalizer_model,
                    self.settings.NORMALIZER_VERSION,
                    self.prompt_version,
                    RESPONSE_SCHEMA_VERSION,
                    self.settings.LLM_REASONING_EFFORT,
                    self.settings.LLM_TEMPERATURE,
                    POSTPROCESSING_VERSION,
                    signature["qa_hybrid_version"],
                    canonical,
                    intent,
                    node,
                    maintenance_level,
                    embedding_json,
                    answer,
                    answer_source,
                    json.dumps(context, ensure_ascii=False) if context else None,
                    utc_now().isoformat(),
                    self.settings.CACHE_TTL_S,
                    self.settings.SEMANTIC_CACHE_TTL_S,
                    cache_ref_request_uuid,
                ),
            )
        return full_key

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM cache_v2")

    def count(self) -> int:
        with self._connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM cache_v2").fetchone()[0]

    def get_stats(self) -> Dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n, MIN(created_utc), MAX(created_utc) FROM cache_v2"
            ).fetchone()
        return {
            "total_entries": row[0],
            "oldest_entry": row[1],
            "newest_entry": row[2],
            "db_size_mb": (
                os.path.getsize(self.db_path) / (1024 * 1024)
                if os.path.exists(self.db_path)
                else 0
            ),
            "semantic_similarity_threshold": self.semantic_threshold,
            "kb_version": self.kb_version,
            "index_version": self.index_version,
            "schema": "cache_v2",
        }


CacheV2 = RAGCache
