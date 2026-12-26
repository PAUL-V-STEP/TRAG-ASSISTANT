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
# 2 — правила отбора 1.4.20: тип ответа при близких расстояниях, отказ модели, мягкие слоты.
QA_HYBRID_VERSION = "2"
# 3 — второй шаг по пунктам ответа (1.4.22), только при включённом QA_ITEM_ROWS.
QA_HYBRID_VERSION_ITEMS = "3"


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
    ref_notices TEXT,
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
        self.qa_content_version = ""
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
            columns = {row[1] for row in conn.execute("PRAGMA table_info(cache_v2)")}
            if "ref_notices" not in columns:
                conn.execute("ALTER TABLE cache_v2 ADD COLUMN ref_notices TEXT")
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
        qa_decision: str | None = None,
        qa_id: str | None = None,
    ) -> dict[str, Any]:
        del canonical  # Канонический вопрос хранится, но не блокирует semantic lookup.
        from assistant_api.normalization.topic_guard import TOPIC_GUARD_VERSION
        from assistant_api.qa_layer.absent_ref import QA_REF_RULES_VERSION
        from assistant_api.qa_layer.items import QA_ITEM_RULES_VERSION, items_enabled
        from assistant_api.qa_layer.review import QA_SOURCE_HASH_VERSION, REVIEW_HASH_VERSION

        settings = self.settings
        missing_path = settings.resolve_path("MISSING_DOCS_FILE")
        missing_sha256 = (
            hashlib.sha256(missing_path.read_bytes()).hexdigest()
            if missing_path and missing_path.exists()
            else None
        )
        return {
            "index_version": self.index_version,
            "generation_model": self.generation_model,
            "normalizer_model": self.normalizer_model,
            "normalizer_version": settings.NORMALIZER_VERSION,
            "lemma_rules_version": settings.LEMMA_RULES_VERSION,
            "topic_guard_version": TOPIC_GUARD_VERSION,
            "prompt_version": self.prompt_version,
            "response_schema_version": RESPONSE_SCHEMA_VERSION,
            "reasoning_effort": settings.LLM_REASONING_EFFORT,
            "temperature": settings.LLM_TEMPERATURE,
            "llm_max_tokens": settings.LLM_MAX_TOKENS,
            "normalizer_max_tokens": settings.NORMALIZER_MAX_TOKENS,
            "postprocessing_version": POSTPROCESSING_VERSION,
            "qa_hybrid_version": QA_HYBRID_VERSION_ITEMS if items_enabled(settings) else QA_HYBRID_VERSION,
            "qa_item_rows": str(getattr(settings, "QA_ITEM_ROWS", "off")),
            "qa_item_text": str(getattr(settings, "QA_ITEM_TEXT", "with_question")),
            "qa_item_rules_version": QA_ITEM_RULES_VERSION,
            "qa_ref_rules_version": QA_REF_RULES_VERSION,
            "qa_hybrid_number_check": settings.QA_HYBRID_NUMBER_CHECK,
            "qa_hybrid_draft_mode": getattr(settings, "QA_HYBRID_DRAFT_MODE", "exclude"),
            "qa_content_version": self.qa_content_version,
            "review_hash_version": REVIEW_HASH_VERSION,
            "qa_source_hash_version": QA_SOURCE_HASH_VERSION,
            "qa_mode": settings.QA_MODE,
            "qa_require_verified": settings.QA_REQUIRE_VERIFIED,
            "qa_direct_max_distance": settings.QA_DIRECT_MAX_DISTANCE,
            "qa_direct_mode": getattr(settings, "QA_DIRECT_MODE", "confirmed"),
            "qa_confirm_prompt_version": __import__("assistant_api.qa_layer.confirm", fromlist=["effective_prompt_version"]).effective_prompt_version(settings),
            "qa_confirm_show_matched": bool(getattr(settings, "QA_CONFIRM_SHOW_MATCHED", False)),
            "qa_confirm_matched_max_chars": int(getattr(settings, "QA_CONFIRM_MATCHED_MAX_CHARS", 300)),
            "qa_confirm_band_max_distance": float(getattr(settings, "QA_CONFIRM_BAND_MAX_DISTANCE", 0.25)),
            "qa_embed_text_version": str(getattr(settings, "QA_EMBED_TEXT_VERSION", "1")),
            "qa_confirm_top_k": getattr(settings, "QA_CONFIRM_TOP_K", 5),
            "intent_rules_version": __import__("assistant_api.normalization.intent_rules", fromlist=["INTENT_RULES_VERSION"]).INTENT_RULES_VERSION,
            "qa_hybrid_max_distance": settings.QA_HYBRID_MAX_DISTANCE,
            "qa_min_margin": settings.QA_MIN_MARGIN,
            "qa_lexical_weight": settings.QA_LEXICAL_WEIGHT,
            "qa_embedding_weight": 1 - settings.QA_LEXICAL_WEIGHT,
            "qa_candidate_k": settings.QA_CANDIDATE_K,
            "qa_vector_query_k": settings.QA_VECTOR_QUERY_K,
            "qa_decision": qa_decision or "none",
            "qa_id": qa_id or "",
            "retriever_version": getattr(settings, "RETRIEVER_VERSION", 3),
            "assembly_version": getattr(settings, "ASSEMBLY_VERSION", 1),
            "context_units_k": getattr(settings, "CONTEXT_UNITS_K", 4),
            "context_max_chars": getattr(settings, "CONTEXT_MAX_CHARS", 6000),
            "context_min_unit_chars": getattr(settings, "CONTEXT_MIN_UNIT_CHARS", 300),
            "section_max_chars": getattr(settings, "SECTION_MAX_CHARS", 2000),
            "section_window_radius": getattr(settings, "SECTION_WINDOW_RADIUS", 1),
            "ref_expand_enabled": getattr(settings, "REF_EXPAND_ENABLED", False),
            "ref_units_k": getattr(settings, "REF_UNITS_K", 1),
            "ref_notice_version": getattr(settings, "REF_NOTICE_VERSION", 1),
            "ref_notice_max": getattr(settings, "REF_NOTICE_MAX", 2),
            "ref_notice_fallback_ratio": getattr(settings, "REF_NOTICE_FALLBACK_RATIO", 80),
            "missing_docs_sha256": missing_sha256,
            "retriever_candidate_k": getattr(settings, "RETRIEVER_CANDIDATE_K", 20),
            "retriever_lexical_k": getattr(settings, "RETRIEVER_LEXICAL_K", 20),
            "retriever_semantic_weight": getattr(settings, "RETRIEVER_SEMANTIC_WEIGHT", 0.7),
            "retriever_lexical_weight": getattr(settings, "RETRIEVER_LEXICAL_WEIGHT", 0.3),
            "retriever_mmr_lambda": getattr(settings, "RETRIEVER_MMR_LAMBDA", 0.75),
            "retriever_bm25_k1": 1.5,
            "retriever_bm25_b": 0.75,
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
        qa_decision: str | None = None,
        qa_id: str | None = None,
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
            qa_decision,
            qa_id,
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
        try:
            ref_notices = json.loads(row["ref_notices"]) if row["ref_notices"] else []
        except json.JSONDecodeError:
            ref_notices = []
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
            "ref_notices": ref_notices,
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
        qa_decision: str | None = None,
        qa_id: str | None = None,
        ref_notices: list | None = None,
    ) -> str | None:
        del cache_key  # Старый одно-query_hash ключ намеренно не используется.
        if status != "ok" or not cost_accounted:
            return None
        normalized = self._normalized_query(query, standalone)
        if not normalized:
            return None
        signature = self._signature(canonical, intent, node, maintenance_level, qa_decision, qa_id)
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
                    answer, answer_source, ref_notices, context, created_utc,
                    cache_ttl_s, semantic_ttl_s, cache_ref_request_uuid
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                          ?, ?, ?, ?, ?, ?, ?, ?)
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
                    json.dumps(ref_notices, ensure_ascii=False) if ref_notices else None,
                    json.dumps(context, ensure_ascii=False) if context else None,
                    utc_now().isoformat(),
                    self.settings.CACHE_TTL_S,
                    self.settings.SEMANTIC_CACHE_TTL_S,
                    cache_ref_request_uuid,
                ),
            )
        return full_key

    def discard_request(self, request_uuid: str) -> None:
        """Удаляет только новую запись незавершённого запроса, не затрагивая старые hits."""
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM cache_v2 WHERE cache_ref_request_uuid=?",
                (request_uuid,),
            )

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
