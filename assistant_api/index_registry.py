"""SQLite-реестр версий индекса, фрагментов и вызовов индексации."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from assistant_api.indexing import SourceChunk, compute_index_version, index_collection_name
from assistant_api.llm_client import LLMAttempt
from assistant_api.section_chunking import DocumentSection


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
    section_context_prefix TEXT NOT NULL DEFAULT '',
    ref_extract_version INTEGER NOT NULL DEFAULT 1,
    missing_docs_sha256 TEXT,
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
    section_path TEXT,
    embedding_text_sha256 TEXT,
    section_id TEXT,
    section_no INTEGER,
    section_part_no INTEGER,
    section_parts_total INTEGER,
    section_char_start INTEGER,
    section_char_end INTEGER,
    section_norm_sha256 TEXT,
    section_kind TEXT,
    created_utc TEXT NOT NULL,
    PRIMARY KEY(index_version, chunk_id),
    UNIQUE(index_version, position),
    FOREIGN KEY(index_version) REFERENCES index_versions(index_version) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS section_registry (
    index_version TEXT NOT NULL,
    section_id TEXT NOT NULL,
    section_no INTEGER NOT NULL,
    source_path TEXT NOT NULL,
    section_kind TEXT NOT NULL,
    section_path TEXT NOT NULL,
    section_title TEXT NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    chars INTEGER NOT NULL,
    parts_total INTEGER NOT NULL CHECK(parts_total >= 1),
    norm_sha256 TEXT NOT NULL,
    refs_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY(index_version, section_id),
    UNIQUE(index_version, section_no),
    FOREIGN KEY(index_version) REFERENCES index_versions(index_version) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS external_refs (
    index_version TEXT NOT NULL,
    ref_no INTEGER NOT NULL,
    section_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('external','unresolved')),
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    ref_text TEXT NOT NULL,
    ref_key TEXT NOT NULL,
    doc_id TEXT,
    map_source TEXT NOT NULL CHECK(map_source IN ('title','alias','override','none')),
    PRIMARY KEY(index_version, ref_no),
    FOREIGN KEY(index_version) REFERENCES index_versions(index_version) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS index_alerts (
    index_version TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('section_incomplete')),
    first_ts_utc TEXT NOT NULL,
    last_ts_utc TEXT NOT NULL,
    events_count INTEGER NOT NULL DEFAULT 0,
    notified_ts_utc TEXT,
    PRIMARY KEY(index_version, kind),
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
CREATE UNIQUE INDEX IF NOT EXISTS idx_chunk_registry_section_part
    ON chunk_registry(index_version, section_id, section_part_no)
    WHERE section_id IS NOT NULL;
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
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if "index_versions" in tables:
                self._add_columns(
                    conn,
                    "index_versions",
                    {
                        "section_context_prefix": "TEXT NOT NULL DEFAULT ''",
                        "ref_extract_version": "INTEGER NOT NULL DEFAULT 1",
                        "missing_docs_sha256": "TEXT",
                    },
                )
            if "chunk_registry" in tables:
                self._add_columns(
                    conn,
                    "chunk_registry",
                    {
                        "section_path": "TEXT",
                        "embedding_text_sha256": "TEXT",
                        "section_id": "TEXT",
                        "section_no": "INTEGER",
                        "section_part_no": "INTEGER",
                        "section_parts_total": "INTEGER",
                        "section_char_start": "INTEGER",
                        "section_char_end": "INTEGER",
                        "section_norm_sha256": "TEXT",
                        "section_kind": "TEXT",
                    },
                )
            if "index_llm_calls" in tables:
                self._add_columns(conn, "index_llm_calls", {"ledger_id": "INTEGER"})
            conn.executescript(_SCHEMA)
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version in (0, 1):
                conn.execute("PRAGMA user_version=2")
            elif version != 2:
                raise IndexConsistencyError(
                    f"Неподдерживаемая версия реестра индексов: {version}"
                )

    @staticmethod
    def _add_columns(
        conn: sqlite3.Connection, table: str, definitions: dict[str, str]
    ) -> None:
        columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, definition in definitions.items():
            if name not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

    def start_build(
        self,
        components: dict[str, Any],
        *,
        built_utc: str | None = None,
        missing_docs_sha256: str | None = None,
    ) -> str:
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
                    section_context_prefix, ref_extract_version, missing_docs_sha256,
                    chunks_count, built_utc, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'building')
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
                    components["section_context_prefix"],
                    components["REF_EXTRACT_VERSION"],
                    missing_docs_sha256,
                    timestamp,
                ),
            )
        return index_version

    def save_chunks(
        self,
        index_version: str,
        chunks: Iterable[SourceChunk],
        *,
        sections: Iterable[DocumentSection] | None = None,
        references: Iterable[Any] = (),
    ) -> None:
        rows = list(chunks)
        section_rows = list(sections) if sections is not None else []
        reference_rows = list(references)
        refs_by_section: dict[str, dict[str, list[dict[str, Any]]]] = {}
        for reference in reference_rows:
            section_refs = refs_by_section.setdefault(
                reference.section_id,
                {"refs_internal": [], "refs_external": [], "refs_unresolved": [], "refs_nav": []},
            )
            item = {"ref_no": reference.ref_no}
            if reference.target_section_id:
                item["target_section_id"] = reference.target_section_id
            section_refs[f"refs_{reference.kind}"].append(item)
        timestamp = utc_now()
        with self._connect() as conn:
            self._require_status(conn, index_version, "building")
            if section_rows:
                grouped: dict[str, list[SourceChunk]] = {}
                for chunk in rows:
                    section_id = getattr(chunk, "section_id", None)
                    if section_id is not None:
                        grouped.setdefault(section_id, []).append(chunk)
                if set(grouped) != {section.section_id for section in section_rows}:
                    raise IndexConsistencyError(
                        "Разделы и части содержат несовпадающие section_id"
                    )
                for section in section_rows:
                    parts = sorted(
                        grouped[section.section_id],
                        key=lambda chunk: getattr(chunk, "section_part_no"),
                    )
                    numbers = [getattr(chunk, "section_part_no") for chunk in parts]
                    if numbers != list(range(1, len(parts) + 1)) or any(
                        getattr(chunk, "section_parts_total") != len(parts)
                        for chunk in parts
                    ):
                        raise IndexConsistencyError(
                            f"Нарушена нумерация частей раздела {section.section_id}"
                        )
                    conn.execute(
                        """
                        INSERT INTO section_registry (
                            index_version, section_id, section_no, source_path,
                            section_kind, section_path, section_title,
                            char_start, char_end, chars, parts_total, norm_sha256, refs_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            index_version,
                            section.section_id,
                            section.section_no,
                            parts[0].source_path,
                            section.section_kind,
                            section.section_path,
                            section.section_title,
                            section.char_start,
                            section.char_end,
                            section.char_end - section.char_start,
                            len(parts),
                            section.norm_sha256,
                            json.dumps(
                                refs_by_section.get(section.section_id, {}),
                                ensure_ascii=False,
                                sort_keys=True,
                            ),
                        ),
                    )
            for reference in reference_rows:
                if reference.kind not in {"external", "unresolved"}:
                    continue
                conn.execute(
                    """
                    INSERT INTO external_refs (
                        index_version, ref_no, section_id, kind, char_start, char_end,
                        ref_text, ref_key, doc_id, map_source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        index_version,
                        reference.ref_no,
                        reference.section_id,
                        reference.kind,
                        reference.char_start,
                        reference.char_end,
                        reference.ref_text,
                        reference.ref_key,
                        reference.doc_id,
                        reference.map_source,
                    ),
                )
            conn.executemany(
                """
                INSERT INTO chunk_registry (
                    index_version, chunk_id, position, source_path,
                    char_start, char_end, text_sha256, section_path,
                    embedding_text_sha256, section_id, section_no,
                    section_part_no, section_parts_total, section_char_start,
                    section_char_end, section_norm_sha256, section_kind, created_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                        getattr(chunk, "section_path", None),
                        getattr(chunk, "embedding_text_sha256", None),
                        getattr(chunk, "section_id", None),
                        getattr(chunk, "section_no", None),
                        getattr(chunk, "section_part_no", None),
                        getattr(chunk, "section_parts_total", None),
                        getattr(chunk, "section_char_start", None),
                        getattr(chunk, "section_char_end", None),
                        getattr(chunk, "section_norm_sha256", None),
                        getattr(chunk, "section_kind", None),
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
            self._validate_section_counts(conn, index_version)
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
            "section_context_prefix": components["section_context_prefix"],
            "ref_extract_version": components["REF_EXTRACT_VERSION"],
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

    def sections(self, index_version: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM section_registry "
                "WHERE index_version=? ORDER BY section_no",
                (index_version,),
            ).fetchall()
            return [dict(row) for row in rows]

    def external_refs(self, index_version: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM external_refs WHERE index_version=? ORDER BY ref_no",
                (index_version,),
            ).fetchall()
            return [dict(row) for row in rows]

    def record_alert(self, index_version: str, kind: str, *, ts_utc: str | None = None) -> dict[str, Any]:
        if kind != "section_incomplete":
            raise ValueError(f"Неизвестный тип index alert: {kind}")
        timestamp = ts_utc or utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO index_alerts (
                    index_version, kind, first_ts_utc, last_ts_utc, events_count
                ) VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(index_version, kind) DO UPDATE SET
                    last_ts_utc=excluded.last_ts_utc,
                    events_count=index_alerts.events_count+1
                """,
                (index_version, kind, timestamp, timestamp),
            )
            row = conn.execute(
                "SELECT * FROM index_alerts WHERE index_version=? AND kind=?",
                (index_version, kind),
            ).fetchone()
            return dict(row)

    def alert(self, index_version: str, kind: str = "section_incomplete") -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM index_alerts WHERE index_version=? AND kind=?",
                (index_version, kind),
            ).fetchone()
            return dict(row) if row else None

    def mark_alert_notified(self, index_version: str, kind: str, *, ts_utc: str | None = None) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE index_alerts SET notified_ts_utc=?
                WHERE index_version=? AND kind=? AND notified_ts_utc IS NULL
                """,
                (ts_utc or utc_now(), index_version, kind),
            )

    def validate_section_counts(self, index_version: str) -> None:
        with self._connect() as conn:
            self._validate_section_counts(conn, index_version)

    @staticmethod
    def _validate_section_counts(conn: sqlite3.Connection, index_version: str) -> None:
        version = conn.execute(
            "SELECT chunker_version FROM index_versions WHERE index_version=?",
            (index_version,),
        ).fetchone()
        if version is None or version[0] != "2":
            return
        rows = conn.execute(
            """
            SELECT s.section_id, s.parts_total, COUNT(c.chunk_id) AS actual
            FROM section_registry AS s
            LEFT JOIN chunk_registry AS c
              ON c.index_version=s.index_version AND c.section_id=s.section_id
            WHERE s.index_version=?
            GROUP BY s.section_id, s.parts_total
            ORDER BY s.section_no
            """,
            (index_version,),
        ).fetchall()
        if not rows:
            raise IndexConsistencyError(
                f"Версия {index_version} не содержит section_registry"
            )
        mismatches = [
            f"{row['section_id']}: registry={row['actual']}, expected={row['parts_total']}"
            for row in rows
            if row["actual"] != row["parts_total"]
        ]
        orphan_count = conn.execute(
            """
            SELECT COUNT(*) FROM chunk_registry
            WHERE index_version=? AND (
                section_id IS NULL OR section_id NOT IN (
                    SELECT section_id FROM section_registry WHERE index_version=?
                )
            )
            """,
            (index_version, index_version),
        ).fetchone()[0]
        if orphan_count:
            mismatches.append(f"частей вне section_registry: {orphan_count}")
        if mismatches:
            raise IndexConsistencyError(
                "Нарушена полнота разделов в реестре: " + "; ".join(mismatches)
            )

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
