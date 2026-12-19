"""SQLite-реестр версий индекса, фрагментов и вызовов индексации."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from assistant_api.indexing import SourceChunk, compute_index_version, index_collection_name
from assistant_api.llm_client import LLMAttempt


class IndexConsistencyError(RuntimeError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


_SCHEMA = """
CREATE TABLE IF NOT EXISTS index_versions (
    index_version TEXT PRIMARY KEY,
    kb_version TEXT NOT NULL,
    provider TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    embedding_dimensions INTEGER NOT NULL,
    chunker_version TEXT NOT NULL,
    chunk_size INTEGER NOT NULL,
    overlap INTEGER NOT NULL,
    chunks_count INTEGER NOT NULL DEFAULT 0,
    built_utc TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('building', 'ready'))
);

CREATE TABLE IF NOT EXISTS chunk_registry (
    index_version TEXT NOT NULL,
    chunk_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    source_path TEXT NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    text_sha256 TEXT NOT NULL,
    created_utc TEXT NOT NULL,
    PRIMARY KEY(index_version, chunk_id),
    UNIQUE(index_version, position),
    FOREIGN KEY(index_version) REFERENCES index_versions(index_version) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS index_llm_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    index_version TEXT NOT NULL,
    ledger_id INTEGER,
    ts_utc TEXT NOT NULL,
    kind TEXT NOT NULL,
    attempt_no INTEGER NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    embedding_tokens INTEGER,
    total_tokens INTEGER,
    reasoning_effort TEXT,
    reasoning_tokens INTEGER,
    cost_rub REAL,
    cost_source TEXT NOT NULL,
    budget_amount_rub REAL,
    latency_ms REAL,
    http_status INTEGER,
    error_type TEXT,
    error_message TEXT,
    raw_json TEXT,
    FOREIGN KEY(index_version) REFERENCES index_versions(index_version) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_chunk_registry_position
    ON chunk_registry(index_version, position);
CREATE UNIQUE INDEX IF NOT EXISTS idx_index_llm_calls_ledger
    ON index_llm_calls(ledger_id);
CREATE INDEX IF NOT EXISTS idx_index_llm_calls_version
    ON index_llm_calls(index_version, id);
"""


class IndexRegistry:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "index_llm_calls" in tables:
                columns = {row[1] for row in conn.execute("PRAGMA table_info(index_llm_calls)")}
                if "ledger_id" not in columns:
                    conn.execute("ALTER TABLE index_llm_calls ADD COLUMN ledger_id INTEGER")
            conn.executescript(_SCHEMA)
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                conn.execute("PRAGMA user_version=1")
            elif version != 1:
                raise IndexConsistencyError(
                    f"Неподдерживаемая версия реестра индексов: {version}"
                )

    def start_build(self, components: dict[str, Any], *, built_utc: str | None = None) -> str:
        index_version = compute_index_version(components)
        timestamp = built_utc or utc_now()
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM index_versions WHERE index_version=?",
                (index_version,),
            ).fetchone():
                raise IndexConsistencyError(
                    f"Версия {index_version} уже существует; используйте явную пересборку"
                )
            conn.execute(
                """
                INSERT INTO index_versions (
                    index_version, kb_version, provider, embedding_model,
                    embedding_dimensions, chunker_version, chunk_size, overlap,
                    chunks_count, built_utc, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'building')
                """,
                (
                    index_version,
                    components["kb_version"],
                    components["provider"],
                    components["embedding_model_canonical"],
                    components["embedding_dimensions"],
                    components["CHUNKER_VERSION"],
                    components["chunk_size"],
                    components["overlap"],
                    timestamp,
                ),
            )
        return index_version

    def save_chunks(self, index_version: str, chunks: Iterable[SourceChunk]) -> None:
        rows = list(chunks)
        timestamp = utc_now()
        with self._connect() as conn:
            self._require_status(conn, index_version, "building")
            conn.executemany(
                """
                INSERT INTO chunk_registry (
                    index_version, chunk_id, position, source_path,
                    char_start, char_end, text_sha256, created_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        index_version,
                        chunk.chunk_id,
                        chunk.position,
                        chunk.source_path,
                        chunk.char_start,
                        chunk.char_end,
                        chunk.text_sha256,
                        timestamp,
                    )
                    for chunk in rows
                ],
            )
            conn.execute(
                "UPDATE index_versions SET chunks_count=? WHERE index_version=?",
                (len(rows), index_version),
            )

    def record_call(self, index_version: str, attempt: LLMAttempt) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO index_llm_calls (
                    index_version, ledger_id, ts_utc, kind, attempt_no, model,
                    prompt_tokens, completion_tokens, embedding_tokens, total_tokens,
                    reasoning_effort, reasoning_tokens, cost_rub, cost_source,
                    budget_amount_rub, latency_ms, http_status, error_type,
                    error_message, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    index_version,
                    attempt.ledger_id,
                    attempt.ts_utc,
                    attempt.kind,
                    attempt.attempt_no,
                    attempt.model,
                    attempt.prompt_tokens,
                    attempt.completion_tokens,
                    attempt.embedding_tokens,
                    attempt.total_tokens,
                    attempt.reasoning_effort,
                    attempt.reasoning_tokens,
                    attempt.cost_rub,
                    attempt.cost_source,
                    attempt.budget_amount_rub,
                    attempt.latency_ms,
                    attempt.http_status,
                    attempt.error_type,
                    attempt.error_message,
                    json.dumps(
                        {
                            "finish_reason": attempt.finish_reason,
                            "request_uuid": attempt.request_uuid,
                            "origin": attempt.origin,
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                ),
            )
            return int(cursor.lastrowid)

    def mark_ready(self, index_version: str, expected_chunks: int) -> None:
        with self._connect() as conn:
            self._require_status(conn, index_version, "building")
            actual = conn.execute(
                "SELECT COUNT(*) FROM chunk_registry WHERE index_version=?",
                (index_version,),
            ).fetchone()[0]
            if actual != expected_chunks:
                raise IndexConsistencyError(
                    f"Реестр содержит {actual} фрагментов вместо {expected_chunks}"
                )
            conn.execute(
                "UPDATE index_versions SET status='ready' WHERE index_version=?",
                (index_version,),
            )

    def get_version(self, index_version: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM index_versions WHERE index_version=?",
                (index_version,),
            ).fetchone()
            return dict(row) if row else None

    def require_ready(self, components: dict[str, Any]) -> dict[str, Any]:
        index_version = compute_index_version(components)
        record = self.get_version(index_version)
        rebuild = "Выполните явную пересборку: python -m assistant_api.app --rebuild-index"
        if record is None:
            raise IndexConsistencyError(
                f"Версия индекса {index_version} отсутствует в реестре. {rebuild}"
            )
        if record["status"] != "ready":
            raise IndexConsistencyError(
                f"Версия индекса {index_version} имеет статус {record['status']}, "
                f"а не ready. {rebuild}"
            )
        expected = {
            "kb_version": components["kb_version"],
            "provider": components["provider"],
            "embedding_model": components["embedding_model_canonical"],
            "embedding_dimensions": components["embedding_dimensions"],
            "chunker_version": components["CHUNKER_VERSION"],
            "chunk_size": components["chunk_size"],
            "overlap": components["overlap"],
        }
        mismatches = [
            f"{key}: registry={record[key]!r}, expected={value!r}"
            for key, value in expected.items()
            if record[key] != value
        ]
        if mismatches:
            raise IndexConsistencyError(
                "Реестр не соответствует вычисленной версии: " + "; ".join(mismatches)
            )
        return record

    def chunks(self, index_version: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM chunk_registry WHERE index_version=? ORDER BY position",
                (index_version,),
            ).fetchall()
            return [dict(row) for row in rows]

    def calls(self, index_version: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM index_llm_calls WHERE index_version=? ORDER BY id",
                (index_version,),
            ).fetchall()
            return [dict(row) for row in rows]

    def find_call_by_ledger_id(self, ledger_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM index_llm_calls WHERE ledger_id=?",
                (ledger_id,),
            ).fetchone()
            return dict(row) if row else None

    def delete_version(self, index_version: str) -> None:
        """Удаляет записи только выбранной версии, не затрагивая остальные."""
        with self._connect() as conn:
            conn.execute("DELETE FROM index_versions WHERE index_version=?", (index_version,))

    @staticmethod
    def _require_status(conn: sqlite3.Connection, index_version: str, status: str) -> None:
        row = conn.execute(
            "SELECT status FROM index_versions WHERE index_version=?",
            (index_version,),
        ).fetchone()
        if row is None:
            raise IndexConsistencyError(f"Версия {index_version} не зарегистрирована")
        if row[0] != status:
            raise IndexConsistencyError(
                f"Операция допустима только в статусе {status}, текущий: {row[0]}"
            )


def validate_collection_metadata(
    metadata: dict[str, Any] | None,
    components: dict[str, Any],
    record: dict[str, Any],
) -> None:
    expected: dict[str, Any] = {
        **components,
        "built_utc": record["built_utc"],
    }
    actual = metadata or {}
    mismatches = [
        f"{key}: collection={actual.get(key)!r}, expected={value!r}"
        for key, value in expected.items()
        if actual.get(key) != value
    ]
    if actual.get("hnsw:space") != "cosine":
        mismatches.append(
            f"hnsw:space: collection={actual.get('hnsw:space')!r}, expected='cosine'"
        )
    if mismatches:
        name = index_collection_name(record["index_version"])
        raise IndexConsistencyError(
            f"Метаданные коллекции {name} не совпадают с конфигурацией: "
            + "; ".join(mismatches)
            + ". Автоматическая перезапись запрещена; используйте --rebuild-index."
        )
