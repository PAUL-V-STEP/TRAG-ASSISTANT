"""Бессрочный журнал запросов и транзакционный расходный ledger."""

from __future__ import annotations

import csv
import json
import logging
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from assistant_api.context import RequestContext
from assistant_api.errors import (
    AccountingUnavailableError,
    BudgetLimitError,
    PaidCallsBlockedError,
)
from assistant_api.llm_client import LLMAttempt, mask_sensitive

logger = logging.getLogger(__name__)
CURRENT_SCHEMA_VERSION = 8
NO_CHARGE_STATUSES = {400, 401, 402, 403, 429}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_uuid TEXT UNIQUE NOT NULL,
    ts_utc TEXT NOT NULL,
    session_id TEXT,
    request_no INTEGER,
    source TEXT,
    user_id TEXT,
    username TEXT,
    query_raw TEXT,
    query_standalone TEXT,
    query_canonical TEXT,
    intent TEXT,
    rewrite_source TEXT,
    fallback_reason TEXT,
    depends_on_history INTEGER,
    topic_guard TEXT,
    qa_direct_basis TEXT,
    direct_band TEXT,
    slot_unknown INTEGER NOT NULL DEFAULT 0,
    qa_base_sha256 TEXT,
    qa_reason TEXT,
    answer TEXT,
    ref_notices TEXT,
    status TEXT NOT NULL CHECK(status IN (
        'in_progress', 'ok', 'no_context', 'clarification', 'error', 'abandoned',
        'payment_required', 'budget_limit', 'provider_unavailable', 'provider_429',
        'user_minute_limit', 'user_daily_limit'
    )),
    payment_reason TEXT,
    error_code TEXT,
    error_type TEXT,
    error_message TEXT,
    answer_source TEXT CHECK(answer_source IS NULL OR answer_source IN (
        'qa_direct', 'qa_hybrid', 'cache_exact', 'cache_semantic', 'rag', 'none'
    )),
    qa_id TEXT,
    cache_ref_request_uuid TEXT,
    kb_version TEXT,
    index_version TEXT,
    llm_model TEXT,
    embedding_model TEXT,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    embedding_tokens INTEGER,
    cost_rub REAL,
    normalize_ms REAL,
    qa_ms REAL,
    cache_ms REAL,
    retrieval_ms REAL,
    generation_ms REAL,
    total_ms REAL,
    context_units_count INTEGER,
    context_chars INTEGER,
    finish_reason TEXT,
    created_utc TEXT NOT NULL,
    finalized_utc TEXT,
    CHECK(
        (status='payment_required' AND payment_reason IN ('insufficient_funds', 'key_budget', 'unknown'))
        OR (status<>'payment_required' AND payment_reason IS NULL)
    )
);

CREATE TABLE IF NOT EXISTS llm_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_uuid TEXT NOT NULL,
    request_log_id INTEGER NOT NULL,
    ledger_id INTEGER,
    ts_utc TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('normalize', 'generate', 'qa_confirm', 'call1', 'call2', 'embed_retrieval', 'embed_cache', 'embed_qa', 'embed_norms')),
    attempt_no INTEGER NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    embedding_tokens INTEGER,
    total_tokens INTEGER,
    reasoning_effort TEXT,
    reasoning_tokens INTEGER,
    cost_rub REAL,
    cost_source TEXT NOT NULL CHECK(cost_source IN ('actual', 'estimated', 'unknown')),
    budget_amount_rub REAL,
    latency_ms REAL,
    http_status INTEGER,
    error_type TEXT,
    error_message TEXT,
    finish_reason TEXT,
    FOREIGN KEY(request_log_id) REFERENCES requests(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_llm_calls_ledger ON llm_calls(ledger_id);
CREATE INDEX IF NOT EXISTS idx_llm_calls_request ON llm_calls(request_uuid);

CREATE TABLE IF NOT EXISTS retrieved_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_uuid TEXT NOT NULL,
    request_log_id INTEGER NOT NULL,
    rank INTEGER,
    chunk_id TEXT NOT NULL,
    distance REAL,
    similarity REAL,
    used_in_prompt INTEGER NOT NULL,
    section_id TEXT,
    section_part_no INTEGER,
    in_pool INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY(request_log_id) REFERENCES requests(id)
);
CREATE INDEX IF NOT EXISTS idx_retrieved_request ON retrieved_chunks(request_uuid);

CREATE TABLE IF NOT EXISTS context_units (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_uuid TEXT NOT NULL,
    request_log_id INTEGER,
    unit_rank INTEGER NOT NULL,
    section_id TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('whole','window','chunk')),
    part_from INTEGER NOT NULL,
    part_to INTEGER NOT NULL,
    parts_total INTEGER NOT NULL,
    chars INTEGER NOT NULL,
    section_score REAL NOT NULL,
    partial INTEGER NOT NULL,
    check_failed TEXT,
    via_ref INTEGER NOT NULL DEFAULT 0,
    ref_from TEXT,
    FOREIGN KEY(request_log_id) REFERENCES requests(id)
);
CREATE INDEX IF NOT EXISTS idx_context_units_request ON context_units(request_uuid);

CREATE TABLE IF NOT EXISTS qa_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_uuid TEXT NOT NULL,
    request_log_id INTEGER NOT NULL,
    rank INTEGER NOT NULL,
    qa_id TEXT,
    distance REAL,
    d_eff REAL,
    emb_score REAL,
    lex_score REAL,
    combined_score REAL,
    emb_norm REAL,
    lex_norm REAL,
    rank_vector INTEGER,
    match_kind TEXT NOT NULL DEFAULT 'embedding',
    decision_reason TEXT,
    confirm_qa_id TEXT,
    confirm_scope TEXT,
    confirm_intent TEXT,
    matched_vid TEXT,
    matched_kind TEXT,
    FOREIGN KEY(request_log_id) REFERENCES requests(id)
);
CREATE INDEX IF NOT EXISTS idx_qa_candidates_request ON qa_candidates(request_uuid);

CREATE TABLE IF NOT EXISTS spend_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    day_local TEXT NOT NULL,
    month_local TEXT NOT NULL,
    origin TEXT NOT NULL CHECK(origin IN ('request', 'index', 'eval')),
    request_uuid TEXT,
    llm_call_id INTEGER REFERENCES llm_calls(id),
    index_version TEXT,
    index_call_id INTEGER,
    kind TEXT NOT NULL,
    model TEXT NOT NULL,
    reserved_rub REAL NOT NULL,
    cost_rub REAL,
    cost_source TEXT NOT NULL CHECK(cost_source IN ('actual', 'estimated', 'unknown')),
    budget_amount_rub REAL NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('reserved', 'settled', 'failed_no_charge')),
    recovered_without_detail INTEGER NOT NULL DEFAULT 0 CHECK(recovered_without_detail IN (0, 1)),
    CHECK(origin<>'index' OR index_version IS NOT NULL),
    CHECK(
        (origin IN ('request', 'eval') AND request_uuid IS NOT NULL AND index_version IS NULL AND index_call_id IS NULL)
        OR
        (origin='index' AND request_uuid IS NULL AND llm_call_id IS NULL)
    ),
    CHECK(cost_source='unknown' OR cost_rub IS NOT NULL),
    CHECK(cost_source<>'unknown' OR cost_rub IS NULL),
    CHECK(recovered_without_detail=0 OR (state='settled' AND cost_source='unknown')),
    CHECK(
        state='reserved'
        OR (
            recovered_without_detail=0
            AND ((origin IN ('request', 'eval') AND llm_call_id IS NOT NULL)
                 OR (origin='index' AND index_call_id IS NOT NULL))
        )
        OR (
            state='settled' AND recovered_without_detail=1 AND cost_source='unknown'
            AND llm_call_id IS NULL AND index_call_id IS NULL
        )
    ),
    CHECK(state<>'failed_no_charge' OR (cost_rub IS NULL AND cost_source='unknown' AND budget_amount_rub=0))
);
CREATE INDEX IF NOT EXISTS idx_ledger_day ON spend_ledger(day_local);
CREATE INDEX IF NOT EXISTS idx_ledger_month ON spend_ledger(month_local);
CREATE INDEX IF NOT EXISTS idx_ledger_request ON spend_ledger(request_uuid);
CREATE INDEX IF NOT EXISTS idx_ledger_state ON spend_ledger(state);

CREATE TABLE IF NOT EXISTS spend_daily (
    period TEXT PRIMARY KEY,
    budget_rub REAL NOT NULL,
    actual_rub REAL NOT NULL,
    estimated_rub REAL NOT NULL,
    unknown_count INTEGER NOT NULL,
    calls_count INTEGER NOT NULL,
    limit_rub REAL NOT NULL,
    updated_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS spend_monthly (
    period TEXT PRIMARY KEY,
    budget_rub REAL NOT NULL,
    actual_rub REAL NOT NULL,
    estimated_rub REAL NOT NULL,
    unknown_count INTEGER NOT NULL,
    calls_count INTEGER NOT NULL,
    limit_rub REAL NOT NULL,
    updated_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS spend_adjustments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    ledger_id INTEGER NOT NULL REFERENCES spend_ledger(id),
    old_budget_rub REAL NOT NULL,
    new_budget_rub REAL NOT NULL,
    delta_rub REAL NOT NULL,
    reason TEXT NOT NULL CHECK(reason IN ('settle', 'no_charge', 'recover_reserved', 'manual'))
);
CREATE TABLE IF NOT EXISTS budget_alerts (
    period_kind TEXT NOT NULL,
    period TEXT NOT NULL,
    level TEXT NOT NULL CHECK(level IN ('warn', 'exhausted', 'restored')),
    sent_utc TEXT NOT NULL,
    PRIMARY KEY(period_kind, period, level)
);
CREATE TABLE IF NOT EXISTS balance_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    balance_rub REAL,
    key_budget_limit_rub REAL,
    key_budget_used_rub REAL,
    http_status INTEGER,
    error_type TEXT,
    state_after TEXT NOT NULL CHECK(state_after IN ('normal', 'low', 'critical', 'unknown'))
);
CREATE TABLE IF NOT EXISTS balance_alerts (
    id INTEGER PRIMARY KEY CHECK(id=1),
    state TEXT NOT NULL,
    state_since_utc TEXT NOT NULL,
    last_alert_utc TEXT,
    last_balance_rub REAL
);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN (
        'finalize_failed', 'ledger_recovery', 'backup_skipped', 'backup_stale',
        'backup_inconsistent', 'jsonl_damaged', 'index_alert'
    )),
    request_uuid TEXT,
    details_json TEXT NOT NULL,
    notified INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_incidents_kind ON incidents(kind, id);

CREATE TABLE IF NOT EXISTS paid_calls_block (
    id INTEGER PRIMARY KEY CHECK(id=1),
    active INTEGER NOT NULL CHECK(active IN (0, 1)),
    reason TEXT,
    error_code TEXT,
    since_utc TEXT,
    cleared_utc TEXT,
    cleared_by TEXT CHECK(cleared_by IS NULL OR cleared_by IN ('balance_check', 'restart')),
    CHECK(active=1 OR reason IS NULL),
    CHECK(active=0 OR (reason IN ('payment_required', 'provider_auth') AND error_code IN ('TRAG-201', 'TRAG-202', 'TRAG-203', 'TRAG-303')))
);

CREATE INDEX IF NOT EXISTS idx_requests_ts ON requests(ts_utc);
CREATE UNIQUE INDEX IF NOT EXISTS idx_requests_uuid ON requests(request_uuid);
CREATE INDEX IF NOT EXISTS idx_requests_session ON requests(session_id);
CREATE INDEX IF NOT EXISTS idx_requests_user ON requests(user_id);
CREATE INDEX IF NOT EXISTS idx_requests_source ON requests(source);
CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status);
CREATE INDEX IF NOT EXISTS idx_requests_index ON requests(index_version);
"""

# Минимальная последовательная миграция синтетической v1: существующие строки сохраняются.
_REQUEST_COLUMNS = {
    "request_uuid": "TEXT",
    "ts_utc": "TEXT",
    "session_id": "TEXT",
    "request_no": "INTEGER",
    "source": "TEXT",
    "user_id": "TEXT",
    "username": "TEXT",
    "query_raw": "TEXT",
    "query_standalone": "TEXT",
    "query_canonical": "TEXT",
    "intent": "TEXT",
    "rewrite_source": "TEXT",
    "fallback_reason": "TEXT",
    "depends_on_history": "INTEGER",
    "topic_guard": "TEXT",
    "qa_direct_basis": "TEXT",
    "direct_band": "TEXT",
    "slot_unknown": "INTEGER NOT NULL DEFAULT 0",
    "qa_base_sha256": "TEXT",
    "qa_reason": "TEXT",
    "answer": "TEXT",
    "ref_notices": "TEXT",
    "status": "TEXT DEFAULT 'in_progress'",
    "payment_reason": "TEXT",
    "error_code": "TEXT",
    "error_type": "TEXT",
    "error_message": "TEXT",
    "answer_source": "TEXT",
    "qa_id": "TEXT",
    "cache_ref_request_uuid": "TEXT",
    "kb_version": "TEXT",
    "index_version": "TEXT",
    "llm_model": "TEXT",
    "embedding_model": "TEXT",
    "prompt_tokens": "INTEGER",
    "completion_tokens": "INTEGER",
    "embedding_tokens": "INTEGER",
    "cost_rub": "REAL",
    "normalize_ms": "REAL",
    "qa_ms": "REAL",
    "cache_ms": "REAL",
    "retrieval_ms": "REAL",
    "generation_ms": "REAL",
    "total_ms": "REAL",
    "context_units_count": "INTEGER",
    "context_chars": "INTEGER",
    "finish_reason": "TEXT",
    "created_utc": "TEXT",
    "finalized_utc": "TEXT",
}


_QA_CANDIDATE_COLUMNS = {
    "d_eff": "REAL",
    "emb_score": "REAL",
    "lex_score": "REAL",
    "combined_score": "REAL",
    "emb_norm": "REAL",
    "lex_norm": "REAL",
    "rank_vector": "INTEGER",
    "decision_reason": "TEXT",
    "confirm_qa_id": "TEXT",
    "confirm_scope": "TEXT",
    "confirm_intent": "TEXT",
    "matched_vid": "TEXT",
    "matched_kind": "TEXT",
}

_RETRIEVED_CHUNK_COLUMNS = {
    "section_id": "TEXT",
    "section_part_no": "INTEGER",
    "in_pool": "INTEGER NOT NULL DEFAULT 1",
}


class RequestLog:
    def __init__(self, settings, *, clock=utc_now) -> None:
        self.settings = settings
        self.db_path = Path(settings.resolve_path("REQUEST_LOG_DB"))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.tz = ZoneInfo(settings.DISPLAY_TZ)
        self._secrets = [
            value for name, value in settings.values.items() if name.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSWORD"))
        ]
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        timeout = float(getattr(self.settings, "DB_WRITE_LOCK_TIMEOUT_S", 10.0))
        conn = sqlite3.connect(self.db_path, timeout=timeout)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > CURRENT_SCHEMA_VERSION:
                raise AccountingUnavailableError(f"Неподдерживаемая схема журнала: {version}")
            if version < CURRENT_SCHEMA_VERSION:
                self._migrate_requests(conn)
            conn.executescript(_SCHEMA)
            self._migrate_llm_call_kinds(conn)
            self._migrate_norms_call_kinds(conn)
            self._repair_adjustments_fk(conn)
            conn.execute(f"PRAGMA user_version={CURRENT_SCHEMA_VERSION}")
            conn.execute(
                "INSERT OR IGNORE INTO paid_calls_block(id, active) VALUES (1, 0)"
            )

    @staticmethod
    def _migrate_requests(conn: sqlite3.Connection) -> None:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "requests" in tables:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(requests)")}
            for name, definition in _REQUEST_COLUMNS.items():
                if name not in columns:
                    conn.execute(f"ALTER TABLE requests ADD COLUMN {name} {definition}")
        if "qa_candidates" in tables:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(qa_candidates)")}
            for name, definition in _QA_CANDIDATE_COLUMNS.items():
                if name not in columns:
                    conn.execute(f"ALTER TABLE qa_candidates ADD COLUMN {name} {definition}")
        if "retrieved_chunks" in tables:
            RequestLog._migrate_retrieved_chunks(conn)
        RequestLog._migrate_llm_call_kinds(conn)
        RequestLog._migrate_norms_call_kinds(conn)
        # Расходные таблицы и агрегаты намеренно не удаляются и не пересоздаются.

    @staticmethod
    def _migrate_llm_call_kinds(conn: sqlite3.Connection) -> None:
        tables = {item[0] for item in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='llm_calls'"
        ).fetchone()
        if "llm_calls_v5" not in tables and (row is None or "qa_confirm" in (row[0] or "")):
            return
        if "llm_calls_v5" not in tables:
            conn.execute("ALTER TABLE llm_calls RENAME TO llm_calls_v5")
            conn.execute(
                """
                CREATE TABLE llm_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_uuid TEXT NOT NULL,
                    request_log_id INTEGER NOT NULL,
                    ledger_id INTEGER,
                    ts_utc TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN ('normalize', 'generate', 'qa_confirm', 'call1', 'call2', 'embed_retrieval', 'embed_cache', 'embed_qa', 'embed_norms')),
                    attempt_no INTEGER NOT NULL,
                    model TEXT NOT NULL,
                    prompt_tokens INTEGER,
                    completion_tokens INTEGER,
                    embedding_tokens INTEGER,
                    total_tokens INTEGER,
                    reasoning_effort TEXT,
                    reasoning_tokens INTEGER,
                    cost_rub REAL,
                    cost_source TEXT NOT NULL CHECK(cost_source IN ('actual', 'estimated', 'unknown')),
                    budget_amount_rub REAL,
                    latency_ms REAL,
                    http_status INTEGER,
                    error_type TEXT,
                    error_message TEXT,
                    finish_reason TEXT,
                    FOREIGN KEY(request_log_id) REFERENCES requests(id)
                )
                """
            )
        if conn.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0] == 0:
            columns = [item[1] for item in conn.execute("PRAGMA table_info(llm_calls_v5)")]
            shared = ", ".join(columns)
            conn.execute(f"INSERT INTO llm_calls ({shared}) SELECT {shared} FROM llm_calls_v5")
        RequestLog._retarget_ledger_fk(conn)
        conn.execute("DROP TABLE llm_calls_v5")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_llm_calls_ledger ON llm_calls(ledger_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_llm_calls_request ON llm_calls(request_uuid)")
        max_id = conn.execute("SELECT MAX(id) FROM llm_calls").fetchone()[0]
        if max_id is not None:
            conn.execute(
                "INSERT OR REPLACE INTO sqlite_sequence(name, seq) VALUES ('llm_calls', ?)",
                (max_id,),
            )

    @staticmethod
    def _repair_adjustments_fk(conn: sqlite3.Connection) -> None:
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='spend_adjustments'"
        ).fetchone()
        if row is None:
            return
        targets = {item[2] for item in conn.execute("PRAGMA foreign_key_list(spend_adjustments)")}
        if targets == {"spend_ledger"}:
            return
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            """
            CREATE TABLE spend_adjustments_repaired (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_utc TEXT NOT NULL,
                ledger_id INTEGER NOT NULL REFERENCES spend_ledger(id),
                old_budget_rub REAL NOT NULL,
                new_budget_rub REAL NOT NULL,
                delta_rub REAL NOT NULL,
                reason TEXT NOT NULL CHECK(reason IN ('settle', 'no_charge', 'recover_reserved', 'manual'))
            )
            """
        )
        conn.execute(
            """
            INSERT INTO spend_adjustments_repaired (
                id, ts_utc, ledger_id, old_budget_rub, new_budget_rub, delta_rub, reason
            )
            SELECT id, ts_utc, ledger_id, old_budget_rub, new_budget_rub, delta_rub, reason
            FROM spend_adjustments
            """
        )
        conn.execute("DROP TABLE spend_adjustments")
        conn.execute("ALTER TABLE spend_adjustments_repaired RENAME TO spend_adjustments")
        max_id = conn.execute("SELECT MAX(id) FROM spend_adjustments").fetchone()[0]
        if max_id is not None:
            conn.execute(
                "INSERT OR REPLACE INTO sqlite_sequence(name, seq) VALUES ('spend_adjustments', ?)",
                (max_id,),
            )
        conn.execute("PRAGMA foreign_keys=ON")

    @staticmethod
    def _migrate_norms_call_kinds(conn: sqlite3.Connection) -> None:
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='llm_calls'"
        ).fetchone()
        if row is None or "call1" in (row[0] or ""):
            return
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("ALTER TABLE llm_calls RENAME TO llm_calls_norms")
        conn.execute(
            """
            CREATE TABLE llm_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_uuid TEXT NOT NULL,
                request_log_id INTEGER NOT NULL,
                ledger_id INTEGER,
                ts_utc TEXT NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('normalize', 'generate', 'qa_confirm', 'call1', 'call2', 'embed_retrieval', 'embed_cache', 'embed_qa', 'embed_norms')),
                attempt_no INTEGER NOT NULL,
                model TEXT NOT NULL,
                prompt_tokens INTEGER,
                completion_tokens INTEGER,
                embedding_tokens INTEGER,
                total_tokens INTEGER,
                reasoning_effort TEXT,
                reasoning_tokens INTEGER,
                cost_rub REAL,
                cost_source TEXT NOT NULL CHECK(cost_source IN ('actual', 'estimated', 'unknown')),
                budget_amount_rub REAL,
                latency_ms REAL,
                http_status INTEGER,
                error_type TEXT,
                error_message TEXT,
                finish_reason TEXT,
                FOREIGN KEY(request_log_id) REFERENCES requests(id)
            )
            """
        )
        columns = [item[1] for item in conn.execute("PRAGMA table_info(llm_calls_norms)")]
        shared = ", ".join(columns)
        conn.execute(f"INSERT INTO llm_calls ({shared}) SELECT {shared} FROM llm_calls_norms")
        ledger = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='spend_ledger'"
        ).fetchone()
        if ledger and "llm_calls_norms" in (ledger[0] or ""):
            sql = (ledger[0] or "").replace('REFERENCES "llm_calls_norms"', "REFERENCES llm_calls")
            sql = sql.replace("REFERENCES llm_calls_norms", "REFERENCES llm_calls")
            if 'CREATE TABLE "spend_ledger"' in sql:
                sql = sql.replace('CREATE TABLE "spend_ledger"', "CREATE TABLE spend_ledger_new", 1)
            else:
                sql = sql.replace("CREATE TABLE spend_ledger", "CREATE TABLE spend_ledger_new", 1)
            conn.execute(sql)
            ledger_columns = [item[1] for item in conn.execute("PRAGMA table_info(spend_ledger)")]
            ledger_shared = ", ".join(ledger_columns)
            conn.execute(f"INSERT INTO spend_ledger_new ({ledger_shared}) SELECT {ledger_shared} FROM spend_ledger")
            adjustments = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='spend_adjustments'"
            ).fetchone()
            if adjustments:
                adj_sql = (adjustments[0] or "").replace('REFERENCES "spend_ledger"', "REFERENCES spend_ledger_new")
                adj_sql = adj_sql.replace("REFERENCES spend_ledger", "REFERENCES spend_ledger_new")
                if 'CREATE TABLE "spend_adjustments"' in adj_sql:
                    adj_sql = adj_sql.replace('CREATE TABLE "spend_adjustments"', "CREATE TABLE spend_adjustments_new", 1)
                else:
                    adj_sql = adj_sql.replace("CREATE TABLE spend_adjustments", "CREATE TABLE spend_adjustments_new", 1)
                conn.execute(adj_sql)
                adj_columns = [item[1] for item in conn.execute("PRAGMA table_info(spend_adjustments)")]
                adj_shared = ", ".join(adj_columns)
                conn.execute(
                    f"INSERT INTO spend_adjustments_new ({adj_shared}) SELECT {adj_shared} FROM spend_adjustments"
                )
                conn.execute("DROP TABLE spend_adjustments")
            conn.execute("DROP TABLE spend_ledger")
            conn.execute("ALTER TABLE spend_ledger_new RENAME TO spend_ledger")
            if adjustments:
                conn.execute("ALTER TABLE spend_adjustments_new RENAME TO spend_adjustments")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ledger_day ON spend_ledger(day_local)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ledger_month ON spend_ledger(month_local)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ledger_request ON spend_ledger(request_uuid)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ledger_state ON spend_ledger(state)")
        conn.execute("DROP TABLE llm_calls_norms")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_llm_calls_ledger ON llm_calls(ledger_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_llm_calls_request ON llm_calls(request_uuid)")
        max_id = conn.execute("SELECT MAX(id) FROM llm_calls").fetchone()[0]
        if max_id is not None:
            conn.execute(
                "INSERT OR REPLACE INTO sqlite_sequence(name, seq) VALUES ('llm_calls', ?)",
                (max_id,),
            )
        conn.execute("PRAGMA foreign_keys=ON")

    @staticmethod
    def _retarget_ledger_fk(conn: sqlite3.Connection) -> None:
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='spend_ledger'"
        ).fetchone()
        if row is None or "llm_calls_v5" not in (row[0] or ""):
            return
        sql = (row[0] or "").replace('REFERENCES "llm_calls_v5"', "REFERENCES llm_calls")
        sql = sql.replace("REFERENCES llm_calls_v5", "REFERENCES llm_calls")
        sql = sql.replace("CREATE TABLE spend_ledger", "CREATE TABLE spend_ledger_new", 1)
        conn.execute(sql)
        columns = [item[1] for item in conn.execute("PRAGMA table_info(spend_ledger)")]
        shared = ", ".join(columns)
        conn.execute(f"INSERT INTO spend_ledger_new ({shared}) SELECT {shared} FROM spend_ledger")
        adjustments = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='spend_adjustments'"
        ).fetchone()
        if adjustments:
            adj_sql = (adjustments[0] or "").replace("REFERENCES spend_ledger", "REFERENCES spend_ledger_new")
            adj_sql = adj_sql.replace("CREATE TABLE spend_adjustments", "CREATE TABLE spend_adjustments_new", 1)
            conn.execute(adj_sql)
            adj_columns = [item[1] for item in conn.execute("PRAGMA table_info(spend_adjustments)")]
            adj_shared = ", ".join(adj_columns)
            conn.execute(
                f"INSERT INTO spend_adjustments_new ({adj_shared}) SELECT {adj_shared} FROM spend_adjustments"
            )
            conn.execute("DROP TABLE spend_adjustments")
        conn.execute("DROP TABLE spend_ledger")
        conn.execute("ALTER TABLE spend_ledger_new RENAME TO spend_ledger")
        if adjustments:
            conn.execute("ALTER TABLE spend_adjustments_new RENAME TO spend_adjustments")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_ledger_day ON spend_ledger(day_local)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_ledger_month ON spend_ledger(month_local)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_ledger_request ON spend_ledger(request_uuid)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_ledger_state ON spend_ledger(state)")

    @staticmethod
    def _migrate_retrieved_chunks(conn: sqlite3.Connection) -> None:
        columns = {row[1]: row for row in conn.execute("PRAGMA table_info(retrieved_chunks)")}
        if columns["rank"][3]:
            conn.execute("ALTER TABLE retrieved_chunks RENAME TO retrieved_chunks_v3")
            conn.execute(
                """
                CREATE TABLE retrieved_chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_uuid TEXT NOT NULL,
                    request_log_id INTEGER NOT NULL,
                    rank INTEGER,
                    chunk_id TEXT NOT NULL,
                    distance REAL,
                    similarity REAL,
                    used_in_prompt INTEGER NOT NULL,
                    section_id TEXT,
                    section_part_no INTEGER,
                    in_pool INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY(request_log_id) REFERENCES requests(id)
                )
                """
            )
            old_columns = {row[1] for row in conn.execute("PRAGMA table_info(retrieved_chunks_v3)")}
            new_columns = {row[1] for row in conn.execute("PRAGMA table_info(retrieved_chunks)")}
            shared = sorted(old_columns & new_columns)
            names = ", ".join(shared)
            conn.execute(
                f"INSERT INTO retrieved_chunks ({names}) SELECT {names} FROM retrieved_chunks_v3"
            )
            conn.execute("DROP TABLE retrieved_chunks_v3")
            columns = {row[1]: row for row in conn.execute("PRAGMA table_info(retrieved_chunks)")}
        for name, definition in _RETRIEVED_CHUNK_COLUMNS.items():
            if name not in columns:
                conn.execute(f"ALTER TABLE retrieved_chunks ADD COLUMN {name} {definition}")

    def create_request(self, context: RequestContext, query_raw: str) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO requests (
                    request_uuid, ts_utc, session_id, request_no, source, user_id,
                    username, query_raw, status, answer_source, created_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'in_progress', 'none', ?)
                """,
                (
                    context.request_uuid,
                    context.created_utc,
                    context.session_id,
                    context.request_no,
                    context.source,
                    context.user_id,
                    context.username,
                    query_raw,
                    context.created_utc,
                ),
            )
            context.request_log_id = int(cursor.lastrowid)
            return context.request_log_id

    def reserve(
        self,
        *,
        origin: str,
        request_uuid: str | None,
        index_version: str | None,
        kind: str,
        model: str,
        reserved_rub: float,
    ) -> int:
        if reserved_rub <= 0:
            raise AccountingUnavailableError("Консервативный резерв должен быть больше нуля")
        now = self.clock().astimezone(timezone.utc)
        local = now.astimezone(self.tz)
        day = local.date().isoformat()
        month = day[:7]
        timestamp = now.isoformat()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            block = conn.execute("SELECT * FROM paid_calls_block WHERE id=1").fetchone()
            if block and block["active"]:
                raise PaidCallsBlockedError(
                    status="payment_required" if block["reason"] == "payment_required" else "provider_unavailable",
                    error_code=block["error_code"],
                    payment_reason=(
                        {"TRAG-201": "insufficient_funds", "TRAG-202": "key_budget"}.get(block["error_code"], "unknown")
                        if block["reason"] == "payment_required" else None
                    ),
                    request_uuid=request_uuid,
                )
            if origin in {"request", "eval"}:
                request_row = conn.execute(
                    "SELECT source FROM requests WHERE request_uuid=?", (request_uuid,)
                ).fetchone() if request_uuid else None
                if request_row is None:
                    raise AccountingUnavailableError(
                        "Платный вызов без обязательной строки requests запрещён",
                        request_uuid=request_uuid,
                    )
                if (origin == "eval") != (request_row["source"] == "eval"):
                    raise AccountingUnavailableError(
                        "origin не соответствует requests.source",
                        request_uuid=request_uuid,
                    )
            self._check_limit(conn, "spend_daily", day, reserved_rub, self.settings.BUDGET_DAILY_RUB, "day", request_uuid)
            self._check_limit(conn, "spend_monthly", month, reserved_rub, self.settings.BUDGET_MONTHLY_RUB, "month", request_uuid)
            cursor = conn.execute(
                """
                INSERT INTO spend_ledger (
                    ts_utc, day_local, month_local, origin, request_uuid,
                    index_version, kind, model, reserved_rub, cost_source,
                    budget_amount_rub, state
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'unknown', ?, 'reserved')
                """,
                (timestamp, day, month, origin, request_uuid, index_version, kind, model, reserved_rub, reserved_rub),
            )
            ledger_id = int(cursor.lastrowid)
            self._change_aggregate(conn, "spend_daily", day, reserved_rub, self.settings.BUDGET_DAILY_RUB, timestamp, budget_delta=reserved_rub)
            self._change_aggregate(conn, "spend_monthly", month, reserved_rub, self.settings.BUDGET_MONTHLY_RUB, timestamp, budget_delta=reserved_rub)
            return ledger_id

    @staticmethod
    def _check_limit(conn, table, period, reserve, limit, kind, request_uuid) -> None:
        if limit <= 0:
            return
        row = conn.execute(f"SELECT budget_rub FROM {table} WHERE period=?", (period,)).fetchone()
        spent = row[0] if row else 0.0
        if spent + reserve > limit + 1e-9:
            raise BudgetLimitError(kind, request_uuid=request_uuid)

    def assert_available(
        self,
        *,
        origin: str,
        request_uuid: str | None,
        reserved_rub: float,
    ) -> None:
        """Проверка до Q-A/cache без создания строки ledger."""
        now = self.clock().astimezone(timezone.utc)
        local = now.astimezone(self.tz)
        day = local.date().isoformat()
        month = day[:7]
        with self._connect() as conn:
            block = conn.execute("SELECT * FROM paid_calls_block WHERE id=1").fetchone()
            if block and block["active"]:
                raise PaidCallsBlockedError(
                    status="payment_required" if block["reason"] == "payment_required" else "provider_unavailable",
                    error_code=block["error_code"],
                    payment_reason=(
                        {"TRAG-201": "insufficient_funds", "TRAG-202": "key_budget"}.get(block["error_code"], "unknown")
                        if block["reason"] == "payment_required" else None
                    ),
                    request_uuid=request_uuid,
                )
            self._check_limit(conn, "spend_daily", day, reserved_rub, self.settings.BUDGET_DAILY_RUB, "day", request_uuid)
            self._check_limit(conn, "spend_monthly", month, reserved_rub, self.settings.BUDGET_MONTHLY_RUB, "month", request_uuid)

    def record_request_attempt(self, attempt: LLMAttempt) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT id FROM requests WHERE request_uuid=?", (attempt.request_uuid,)).fetchone()
            if row is None:
                raise AccountingUnavailableError("Запись запроса отсутствует", request_uuid=attempt.request_uuid)
            cursor = conn.execute(
                """
                INSERT INTO llm_calls (
                    request_uuid, request_log_id, ledger_id, ts_utc, kind, attempt_no,
                    model, prompt_tokens, completion_tokens, embedding_tokens,
                    total_tokens, reasoning_effort, reasoning_tokens, cost_rub,
                    cost_source, budget_amount_rub, latency_ms, http_status,
                    error_type, error_message, finish_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attempt.request_uuid, row[0], attempt.ledger_id, attempt.ts_utc,
                    attempt.kind, attempt.attempt_no, attempt.model,
                    attempt.prompt_tokens, attempt.completion_tokens, attempt.embedding_tokens,
                    attempt.total_tokens, attempt.reasoning_effort, attempt.reasoning_tokens,
                    attempt.cost_rub, attempt.cost_source, attempt.budget_amount_rub,
                    attempt.latency_ms, attempt.http_status, attempt.error_type,
                    mask_sensitive(attempt.error_message, self._secrets) if attempt.error_message is not None else None, attempt.finish_reason,
                ),
            )
            return int(cursor.lastrowid)

    def settle(
        self,
        attempt: LLMAttempt,
        *,
        detail_id: int,
        recovery: bool = False,
    ) -> float:
        no_charge = attempt.http_status in NO_CHARGE_STATUSES and attempt.cost_rub is None
        state = "failed_no_charge" if no_charge else "settled"
        cost_source = "unknown" if no_charge else attempt.cost_source
        cost_rub = None if no_charge else attempt.cost_rub
        now = self.clock().astimezone(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            ledger = conn.execute("SELECT * FROM spend_ledger WHERE id=?", (attempt.ledger_id,)).fetchone()
            if ledger is None:
                raise AccountingUnavailableError("Строка reserved отсутствует")
            if ledger["state"] != "reserved" and not recovery:
                return ledger["budget_amount_rub"]
            budget = 0.0 if no_charge else (
                attempt.cost_rub if attempt.cost_source in {"actual", "estimated"} else ledger["reserved_rub"]
            )
            old = ledger["budget_amount_rub"]
            delta = budget - old
            link_column = "index_call_id" if ledger["origin"] == "index" else "llm_call_id"
            conn.execute(
                f"""
                UPDATE spend_ledger SET llm_call_id=?, index_call_id=?, cost_rub=?,
                    cost_source=?, budget_amount_rub=?, state=?, recovered_without_detail=0
                WHERE id=?
                """,
                (
                    detail_id if link_column == "llm_call_id" else None,
                    detail_id if link_column == "index_call_id" else None,
                    cost_rub, cost_source, budget, state, attempt.ledger_id,
                ),
            )
            if ledger["origin"] in {"request", "eval"}:
                conn.execute("UPDATE llm_calls SET budget_amount_rub=? WHERE id=?", (budget, detail_id))
            reason = "recover_reserved" if recovery else ("no_charge" if no_charge else "settle")
            conn.execute(
                "INSERT INTO spend_adjustments (ts_utc, ledger_id, old_budget_rub, new_budget_rub, delta_rub, reason) VALUES (?, ?, ?, ?, ?, ?)",
                (now, attempt.ledger_id, old, budget, delta, reason),
            )
            for table, period_column, limit in (
                ("spend_daily", "day_local", self.settings.BUDGET_DAILY_RUB),
                ("spend_monthly", "month_local", self.settings.BUDGET_MONTHLY_RUB),
            ):
                self._change_aggregate(
                    conn, table, ledger[period_column], ledger["reserved_rub"], limit, now,
                    budget_delta=delta,
                    actual_delta=cost_rub if state == "settled" and cost_source == "actual" else 0,
                    estimated_delta=cost_rub if state == "settled" and cost_source == "estimated" else 0,
                    unknown_delta=1 if state == "settled" and cost_source == "unknown" else 0,
                    calls_delta=1 if state == "settled" else 0,
                )
            if attempt.http_status == 402:
                from assistant_api.llm_client import classify_payment_reason
                reason_402 = attempt.payment_reason or classify_payment_reason(attempt.error_message)
                code = {"insufficient_funds": "TRAG-201", "key_budget": "TRAG-202"}.get(reason_402, "TRAG-203")
                conn.execute(
                    "UPDATE paid_calls_block SET active=1, reason='payment_required', error_code=?, since_utc=?, cleared_utc=NULL, cleared_by=NULL WHERE id=1",
                    (code, now),
                )
            elif attempt.http_status in {401, 403}:
                conn.execute(
                    "UPDATE paid_calls_block SET active=1, reason='provider_auth', error_code='TRAG-303', since_utc=?, cleared_utc=NULL, cleared_by=NULL WHERE id=1",
                    (now,),
                )
            return budget

    def _change_aggregate(
        self, conn, table, period, reserved, limit, timestamp, *,
        budget_delta=0, actual_delta=0, estimated_delta=0, unknown_delta=0, calls_delta=0,
    ) -> None:
        conn.execute(
            f"""
            INSERT INTO {table} (period, budget_rub, actual_rub, estimated_rub, unknown_count, calls_count, limit_rub, updated_utc)
            VALUES (?, 0, 0, 0, 0, 0, ?, ?)
            ON CONFLICT(period) DO NOTHING
            """,
            (period, limit, timestamp),
        )
        conn.execute(
            f"""
            UPDATE {table} SET budget_rub=ROUND(budget_rub+?, 4),
                actual_rub=ROUND(actual_rub+?, 4), estimated_rub=ROUND(estimated_rub+?, 4),
                unknown_count=unknown_count+?, calls_count=calls_count+?, limit_rub=?, updated_utc=?
            WHERE period=?
            """,
            (budget_delta, actual_delta or 0, estimated_delta or 0, unknown_delta, calls_delta, limit, timestamp, period),
        )

    def finalize(self, context: RequestContext, result: dict[str, Any]) -> None:
        nq = result.get("normalized")
        now = self.clock().astimezone(timezone.utc).isoformat()
        ref_notices = result.get("ref_notices") or []
        invalid_markers = result.get("ref_marker_invalid") or []
        ref_payload = (
            json.dumps(
                {"notices": ref_notices, "invalid_markers": invalid_markers},
                ensure_ascii=False,
                separators=(",", ":"),
            )
            if ref_notices or invalid_markers
            else None
        )
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            tokens = conn.execute(
                """
                SELECT SUM(prompt_tokens), SUM(completion_tokens), SUM(embedding_tokens), SUM(cost_rub)
                FROM llm_calls WHERE request_log_id=?
                """,
                (context.request_log_id,),
            ).fetchone()
            conn.execute(
                """
                UPDATE requests SET query_standalone=?, query_canonical=?, intent=?,
                    rewrite_source=?, fallback_reason=?, depends_on_history=?, topic_guard=?,
                    qa_direct_basis=?, direct_band=?, slot_unknown=?, qa_base_sha256=?, qa_reason=?, answer=?, ref_notices=?,
                    status=?, payment_reason=?, error_code=?, error_type=?, error_message=?,
                    answer_source=?, qa_id=?, cache_ref_request_uuid=?, kb_version=?, index_version=?,
                    llm_model=?, embedding_model=?, prompt_tokens=?, completion_tokens=?,
                    embedding_tokens=?, cost_rub=?, total_ms=?, finish_reason=?,
                    context_units_count=?, context_chars=?, finalized_utc=?
                WHERE id=? AND status='in_progress'
                """,
                (
                    getattr(nq, "standalone", None), getattr(nq, "canonical", None), getattr(nq, "intent", None),
                    getattr(nq, "rewrite_source", None),
                    mask_sensitive(str(getattr(nq, "fallback_reason"))[:500], self._secrets) if getattr(nq, "fallback_reason", None) is not None else None,
                    int(getattr(nq, "depends_on_history", False)) if nq is not None else None,
                    getattr(nq, "topic_guard", None) if nq is not None else None,
                    result.get("qa_direct_basis"), result.get("direct_band"), int(bool(result.get("slot_unknown"))), result.get("qa_base_sha256"), result.get("qa_reason"),
                    result.get("answer"), ref_payload, result["status"], result.get("payment_reason"), result.get("error_code"),
                    result.get("error_type"), mask_sensitive(result.get("error_message"), self._secrets) if result.get("error_message") is not None else None,
                    result.get("answer_source", "none"), result.get("qa_id"), result.get("cache_ref_request_uuid"),
                    result.get("kb_version"), result.get("index_version"),
                    self.settings.LLM_MODEL, self.settings.EMBEDDING_MODEL,
                    tokens[0], tokens[1], tokens[2], tokens[3], result.get("total_ms"), result.get("finish_reason"),
                    result.get("context_units_count"), result.get("context_chars"),
                    now, context.request_log_id,
                ),
            )
            for position, doc in enumerate(result.get("retrieved_docs", result.get("context_docs")) or [], 1):
                conn.execute(
                    """
                    INSERT INTO retrieved_chunks (
                        request_uuid, request_log_id, rank, chunk_id, distance, similarity,
                        used_in_prompt, section_id, section_part_no, in_pool
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        context.request_uuid,
                        context.request_log_id,
                        doc.get("rank", position if doc.get("in_pool", True) else None),
                        doc.get("chunk_id") or doc.get("id"),
                        doc.get("distance"),
                        doc.get("similarity"),
                        int(doc.get("used_in_prompt", True)),
                        doc.get("section_id"),
                        doc.get("section_part_no"),
                        int(doc.get("in_pool", True)),
                    ),
                )
            for unit in result.get("context_units") or []:
                conn.execute(
                    """
                    INSERT INTO context_units (
                        request_uuid, request_log_id, unit_rank, section_id, mode,
                        part_from, part_to, parts_total, chars, section_score,
                        partial, check_failed, via_ref, ref_from
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        context.request_uuid,
                        context.request_log_id,
                        unit["unit_rank"],
                        unit["section_id"],
                        unit["mode"],
                        unit["part_from"],
                        unit["part_to"],
                        unit["parts_total"],
                        unit["chars"],
                        unit["section_score"],
                        int(unit.get("partial", False)),
                        unit.get("check_failed"),
                        int(unit.get("via_ref", False)),
                        unit.get("ref_from"),
                    ),
                )
            if self.settings.LOG_QA_CANDIDATES:
                for rank, candidate in enumerate((result.get("qa_candidates") or [])[: self.settings.QA_TOP_K], 1):
                    conn.execute(
                        """
                        INSERT INTO qa_candidates (
                            request_uuid, request_log_id, rank, qa_id, distance, d_eff,
                            emb_score, lex_score, combined_score, emb_norm, lex_norm,
                            rank_vector, match_kind, decision_reason,
                            confirm_qa_id, confirm_scope, confirm_intent,
                            matched_vid, matched_kind
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            context.request_uuid,
                            context.request_log_id,
                            candidate.get("rank", rank),
                            candidate.get("qa_id"),
                            candidate.get("raw_distance", candidate.get("distance", candidate.get("d"))),
                            candidate.get("d_eff"),
                            candidate.get("emb_score"),
                            candidate.get("lex_score"),
                            candidate.get("combined_score"),
                            candidate.get("emb_norm"),
                            candidate.get("lex_norm"),
                            candidate.get("rank_vector"),
                            candidate.get("match_kind", "embedding"),
                            candidate.get("decision_reason"),
                            candidate.get("confirm_qa_id"),
                            candidate.get("confirm_scope"),
                            candidate.get("confirm_intent"),
                            candidate.get("matched_vid"),
                            candidate.get("matched_kind"),
                        ),
                    )

    def record_incident(self, kind: str, request_uuid: str | None, details: dict[str, Any]) -> int:
        payload = mask_sensitive(
            json.dumps(details, ensure_ascii=False, default=str),
            self._secrets,
            limit=None,
        )
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO incidents (ts_utc, kind, request_uuid, details_json) VALUES (?, ?, ?, ?)",
                (self.clock().astimezone(timezone.utc).isoformat(), kind, request_uuid, payload),
            )
            return int(cursor.lastrowid)

    def recover(self, index_registry) -> list[str]:
        report: list[str] = []
        with self._connect() as conn:
            now = self.clock().astimezone(timezone.utc).isoformat()
            abandoned = conn.execute(
                "UPDATE requests SET status='abandoned', finalized_utc=? WHERE status='in_progress'",
                (now,),
            ).rowcount
            if abandoned:
                report.append(f"abandoned={abandoned}")
            auth = conn.execute(
                "UPDATE paid_calls_block SET active=0, reason=NULL, error_code=NULL, cleared_utc=?, cleared_by='restart' WHERE id=1 AND active=1 AND reason='provider_auth'",
                (now,),
            ).rowcount
            if auth:
                report.append("provider_auth_block_cleared=1")
        reserved = self.reserved_rows()
        for ledger in reserved:
            detail = None
            if ledger["origin"] in {"request", "eval"}:
                with self._connect() as conn:
                    row = conn.execute("SELECT * FROM llm_calls WHERE ledger_id=?", (ledger["id"],)).fetchone()
                    detail = dict(row) if row else None
            else:
                detail = index_registry.find_call_by_ledger_id(ledger["id"])
            if detail is None:
                self._recover_without_detail(ledger)
                report.append(f"ledger={ledger['id']}:settled_unknown_without_detail")
                continue
            attempt = LLMAttempt(
                kind=detail["kind"], attempt_no=detail["attempt_no"], model=detail["model"],
                latency_ms=detail["latency_ms"] or 0, ts_utc=detail["ts_utc"],
                prompt_tokens=detail["prompt_tokens"], completion_tokens=detail["completion_tokens"],
                embedding_tokens=detail["embedding_tokens"], total_tokens=detail["total_tokens"],
                cost_rub=detail["cost_rub"], cost_source=detail["cost_source"],
                http_status=detail["http_status"], error_type=detail["error_type"],
                error_message=detail["error_message"], ledger_id=ledger["id"],
            )
            self.settle(attempt, detail_id=detail["id"], recovery=True)
            report.append(f"ledger={ledger['id']}:recovered_with_detail")
        self.verify_aggregates(report)
        for event in report:
            logger.warning("Recovery: %s", event)
        return report

    def _recover_without_detail(self, ledger) -> None:
        now = self.clock().astimezone(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                UPDATE spend_ledger SET state='settled', cost_source='unknown', cost_rub=NULL,
                    budget_amount_rub=reserved_rub, recovered_without_detail=1,
                    llm_call_id=NULL, index_call_id=NULL WHERE id=?
                """,
                (ledger["id"],),
            )
            conn.execute(
                "INSERT INTO spend_adjustments (ts_utc, ledger_id, old_budget_rub, new_budget_rub, delta_rub, reason) VALUES (?, ?, ?, ?, 0, 'recover_reserved')",
                (now, ledger["id"], ledger["budget_amount_rub"], ledger["reserved_rub"]),
            )
            for table, column, limit in (("spend_daily", "day_local", self.settings.BUDGET_DAILY_RUB), ("spend_monthly", "month_local", self.settings.BUDGET_MONTHLY_RUB)):
                self._change_aggregate(conn, table, ledger[column], ledger["reserved_rub"], limit, now, unknown_delta=1, calls_delta=1)

    def reserved_rows(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM spend_ledger WHERE state='reserved' ORDER BY id")]

    def verify_aggregates(self, report: list[str] | None = None) -> None:
        report = report if report is not None else []
        now = self.clock().astimezone(timezone.utc).isoformat()
        with self._connect() as conn:
            for table, column, limit in (("spend_daily", "day_local", self.settings.BUDGET_DAILY_RUB), ("spend_monthly", "month_local", self.settings.BUDGET_MONTHLY_RUB)):
                periods = {row[0] for row in conn.execute(f"SELECT period FROM {table}")}
                periods.update(row[0] for row in conn.execute(f"SELECT DISTINCT {column} FROM spend_ledger"))
                for period in sorted(periods):
                    expected = conn.execute(
                        f"""
                        SELECT COALESCE(SUM(budget_amount_rub), 0),
                            COALESCE(SUM(CASE WHEN state='settled' AND cost_source='actual' THEN cost_rub ELSE 0 END), 0),
                            COALESCE(SUM(CASE WHEN state='settled' AND cost_source='estimated' THEN cost_rub ELSE 0 END), 0),
                            SUM(CASE WHEN state='settled' AND cost_source='unknown' THEN 1 ELSE 0 END),
                            SUM(CASE WHEN state='settled' THEN 1 ELSE 0 END)
                        FROM spend_ledger WHERE {column}=?
                        """,
                        (period,),
                    ).fetchone()
                    existing = conn.execute(f"SELECT * FROM {table} WHERE period=?", (period,)).fetchone()
                    if existing and all(abs(existing[i + 1] - expected[i]) < 0.00011 for i in range(3)) and existing[4] == expected[3] and existing[5] == expected[4]:
                        continue
                    if existing:
                        report.append(f"aggregate_rebuilt:{table}:{period}")
                    conn.execute(
                        f"INSERT INTO {table} (period, budget_rub, actual_rub, estimated_rub, unknown_count, calls_count, limit_rub, updated_utc) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(period) DO UPDATE SET budget_rub=excluded.budget_rub, actual_rub=excluded.actual_rub, estimated_rub=excluded.estimated_rub, unknown_count=excluded.unknown_count, calls_count=excluded.calls_count, limit_rub=excluded.limit_rub, updated_utc=excluded.updated_utc",
                        (period, expected[0], expected[1], expected[2], expected[3] or 0, expected[4] or 0, limit, now),
                    )

    def get_logs(self, *, user_id=None, source=None, status=None, date_from=None, date_to=None, index_version=None, limit=5000) -> list[dict[str, Any]]:
        clauses, params = [], []
        for column, value in (("user_id", user_id), ("source", source), ("status", status), ("index_version", index_version)):
            if value is not None:
                clauses.append(f"{column}=?")
                params.append(value)
        if date_from:
            clauses.append("ts_utc>=?")
            params.append(date_from)
        if date_to:
            clauses.append("ts_utc<?")
            params.append(date_to)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        limit_sql = ""
        if limit is not None:
            limit_sql = " LIMIT ?"
            params.append(min(int(limit), 5000))
        with self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM requests{where} ORDER BY ts_utc DESC{limit_sql}", tuple(params)).fetchall()
            return [dict(row) for row in rows]

    @staticmethod
    def csv_safe(value) -> Any:
        if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + value
        return value

    def export_to_csv(self, path: str | Path, **filters) -> Path:
        rows = self.get_logs(**filters)
        output = Path(path)
        output.parent.mkdir(parents=True, exist_ok=True)
        fields = list(rows[0]) if rows else ["request_uuid", "ts_utc", "query_raw", "answer", "status"]
        with self._connect() as conn, output.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=fields + ["chunk_ids"])
            writer.writeheader()
            for row in rows:
                chunks = conn.execute("SELECT chunk_id FROM retrieved_chunks WHERE request_uuid=? ORDER BY rank", (row["request_uuid"],)).fetchall()
                displayed = dict(row)
                for key in ("ts_utc", "created_utc", "finalized_utc"):
                    if displayed.get(key):
                        displayed[key] = datetime.fromisoformat(displayed[key]).astimezone(self.tz).isoformat()
                writer.writerow({**{key: self.csv_safe(value) for key, value in displayed.items()}, "chunk_ids": ";".join(item[0] for item in chunks)})
        return output

    def count_user_minute(self, user_id: str, now: datetime | None = None) -> int:
        current = (now or self.clock()).astimezone(timezone.utc)
        since = current.timestamp() - 60
        with self._connect() as conn:
            return conn.execute(
                """
                SELECT COUNT(*) FROM requests
                WHERE user_id=? AND status<>'user_minute_limit'
                AND ts_utc>=? AND ts_utc<=?
                """,
                (
                    str(user_id),
                    datetime.fromtimestamp(since, timezone.utc).isoformat(),
                    current.isoformat(),
                ),
            ).fetchone()[0]

    def count_user_daily(self, user_id: str, now: datetime | None = None) -> int:
        current = (now or self.clock()).astimezone(timezone.utc)
        local = current.astimezone(self.tz)
        start = datetime.combine(local.date(), datetime.min.time(), self.tz)
        end = start + timedelta(days=1)
        with self._connect() as conn:
            return conn.execute(
                """
                SELECT COUNT(*) FROM requests
                WHERE user_id=? AND ts_utc>=? AND ts_utc<?
                AND status IN ('ok', 'no_context', 'clarification')
                """,
                (str(user_id), start.astimezone(timezone.utc).isoformat(), end.astimezone(timezone.utc).isoformat()),
            ).fetchone()[0]

    def budget_summary(self) -> dict[str, Any]:
        now = self.clock().astimezone(self.tz)
        day = now.date().isoformat()
        month = day[:7]
        with self._connect() as conn:
            daily = conn.execute("SELECT * FROM spend_daily WHERE period=?", (day,)).fetchone()
            monthly = conn.execute("SELECT * FROM spend_monthly WHERE period=?", (month,)).fetchone()
            block = conn.execute("SELECT * FROM paid_calls_block WHERE id=1").fetchone()
            balance = conn.execute("SELECT * FROM balance_checks ORDER BY id DESC LIMIT 1").fetchone()
        return {
            "day": {"period": day, "spent": daily["budget_rub"] if daily else 0.0, "limit": self.settings.BUDGET_DAILY_RUB},
            "month": {"period": month, "spent": monthly["budget_rub"] if monthly else 0.0, "limit": self.settings.BUDGET_MONTHLY_RUB},
            "paid_calls_block": dict(block) if block else None,
            "last_balance": dict(balance) if balance else None,
        }

    def restore_matched(self, request_uuid: str) -> list[dict[str, Any]]:
        """Восстанавливает текст найденной формулировки по matched_vid, если база не менялась."""
        import hashlib

        from assistant_api.qa_layer.loader import load_qa_base
        from assistant_api.qa_layer.store import parse_matched_vid

        with self._connect() as conn:
            request = conn.execute(
                "SELECT qa_base_sha256 FROM requests WHERE request_uuid=?",
                (request_uuid,),
            ).fetchone()
            rows = conn.execute(
                "SELECT qa_id, matched_vid, matched_kind FROM qa_candidates WHERE request_uuid=? ORDER BY rank",
                (request_uuid,),
            ).fetchall()
        stored = None if request is None else request["qa_base_sha256"]
        path = self.settings.resolve_path("QA_BASE_FILE")
        current = hashlib.sha256(path.read_bytes()).hexdigest() if path and path.exists() else None
        records = {}
        if stored and current and stored == current:
            records = {item["id"]: item for item in (load_qa_base(path).get("records") or [])}
        from assistant_api.qa_layer.items import configured_rows

        # Строки по пунктам восстанавливаются по действующим QA_ITEM_ROWS и QA_ITEM_TEXT.
        item_texts = {vid: text for vid, _qa_id, text in configured_rows(list(records.values()), self.settings)}
        restored = []
        for row in rows:
            item = {"qa_id": row["qa_id"], "matched_vid": row["matched_vid"], "matched_kind": row["matched_kind"]}
            if not stored or stored != current:
                item["matched_text"] = None
                item["note"] = "текст базы изменился"
            elif row["matched_vid"]:
                qa_id, kind, index = parse_matched_vid(row["matched_vid"])
                record = records.get(qa_id) or {}
                forms = [record.get("question") or "", *(record.get("paraphrases") or [])]
                if kind == "item":
                    item["matched_text"] = item_texts.get(row["matched_vid"])
                else:
                    item["matched_text"] = forms[index] if 0 <= index < len(forms) else None
                item["note"] = None
            restored.append(item)
        return restored

    def latest_chat_request(self, chat_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM requests
                WHERE source='telegram' AND session_id LIKE ?
                ORDER BY ts_utc DESC, id DESC LIMIT 1
                """,
                (f"tg:{chat_id}:%",),
            ).fetchone()
            return dict(row) if row else None

    def spend_last_days(self, days: int = 7, now: datetime | None = None) -> list[dict[str, Any]]:
        current = (now or self.clock()).astimezone(self.tz)
        today = current.date()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT period, budget_rub FROM spend_daily WHERE period>=? AND period<=?",
                ((today - timedelta(days=days - 1)).isoformat(), today.isoformat()),
            ).fetchall()
        by_day = {row[0]: row[1] for row in rows}
        return [
            {
                "period": (today - timedelta(days=offset)).isoformat(),
                "budget_rub": by_day.get((today - timedelta(days=offset)).isoformat(), 0.0),
            }
            for offset in range(days - 1, -1, -1)
        ]

    def count_budget_rejections(self, period_kind: str, period: str) -> int:
        if period_kind == "day":
            start_local = datetime.combine(datetime.fromisoformat(period).date(), datetime.min.time(), self.tz)
            end_local = start_local + timedelta(days=1)
            code = "TRAG-101"
        else:
            start_local = datetime.fromisoformat(period + "-01").replace(tzinfo=self.tz)
            year = start_local.year + (1 if start_local.month == 12 else 0)
            month = 1 if start_local.month == 12 else start_local.month + 1
            end_local = start_local.replace(year=year, month=month)
            code = "TRAG-102"
        with self._connect() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM requests WHERE error_code=? AND ts_utc>=? AND ts_utc<?",
                (code, start_local.astimezone(timezone.utc).isoformat(), end_local.astimezone(timezone.utc).isoformat()),
            ).fetchone()[0]

    def mark_budget_alert(self, period_kind: str, period: str, level: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO budget_alerts (period_kind, period, level, sent_utc) VALUES (?, ?, ?, ?)",
                (period_kind, period, level, self.clock().astimezone(timezone.utc).isoformat()),
            )
            return cursor.rowcount == 1

    def has_budget_alert(self, period_kind: str, period: str, level: str) -> bool:
        with self._connect() as conn:
            return conn.execute(
                "SELECT 1 FROM budget_alerts WHERE period_kind=? AND period=? AND level=?",
                (period_kind, period, level),
            ).fetchone() is not None

    def current_balance_alert(self) -> dict[str, Any]:
        now = self.clock().astimezone(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO balance_alerts (id, state, state_since_utc) VALUES (1, 'normal', ?)",
                (now,),
            )
            return dict(conn.execute("SELECT * FROM balance_alerts WHERE id=1").fetchone())

    def record_balance_check(
        self,
        *,
        balance_rub: float | None,
        key_budget_limit_rub: float | None,
        key_budget_used_rub: float | None,
        http_status: int | None,
        error_type: str | None,
        state_after: str,
        state_since_utc: str,
        last_alert_utc: str | None,
    ) -> None:
        now = self.clock().astimezone(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO balance_checks (
                    ts_utc, balance_rub, key_budget_limit_rub, key_budget_used_rub,
                    http_status, error_type, state_after
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (now, balance_rub, key_budget_limit_rub, key_budget_used_rub, http_status, error_type, state_after),
            )
            conn.execute(
                """
                UPDATE balance_alerts SET state=?, state_since_utc=?, last_alert_utc=?, last_balance_rub=?
                WHERE id=1
                """,
                (state_after, state_since_utc, last_alert_utc, balance_rub),
            )

    def clear_payment_block_by_balance(self) -> bool:
        now = self.clock().astimezone(timezone.utc).isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE paid_calls_block SET active=0, reason=NULL, error_code=NULL,
                    cleared_utc=?, cleared_by='balance_check'
                WHERE id=1 AND active=1 AND reason='payment_required'
                """,
                (now,),
            )
            return cursor.rowcount == 1

    def get_stats(self, user_id=None) -> dict[str, Any]:
        where, params = ("WHERE user_id=?", (user_id,)) if user_id is not None else ("", ())
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT COUNT(*), AVG(total_ms), SUM(prompt_tokens), SUM(completion_tokens), SUM(embedding_tokens), SUM(cost_rub), COUNT(DISTINCT user_id) FROM requests {where}", params
            ).fetchone()
            statuses = dict(conn.execute(f"SELECT status, COUNT(*) FROM requests {where} GROUP BY status", params).fetchall())
            sources = dict(conn.execute(f"SELECT source, COUNT(*) FROM requests {where} GROUP BY source", params).fetchall())
            values = [item[0] for item in conn.execute(f"SELECT total_ms FROM requests {where} AND total_ms IS NOT NULL ORDER BY total_ms" if where else "SELECT total_ms FROM requests WHERE total_ms IS NOT NULL ORDER BY total_ms", params)]
            p95 = values[max(0, min(len(values) - 1, math.ceil(0.95 * len(values)) - 1))] if values else None
            return {"requests": row[0], "avg_total_ms": row[1], "p95_total_ms": p95, "prompt_tokens": row[2], "completion_tokens": row[3], "embedding_tokens": row[4], "cost_rub": row[5], "users": row[6], "statuses": statuses, "sources": sources}
