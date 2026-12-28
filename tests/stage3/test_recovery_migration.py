from __future__ import annotations

import sqlite3

from assistant_api.index_registry import IndexRegistry
from assistant_api.indexing import index_components
from assistant_api.llm_client import LLMAttempt
from assistant_api.request_log import RequestLog
from assistant_api.settings import load_settings


def test_index_detail_without_settlement_is_recovered_across_databases(request_log, stage3_settings):
    registry = IndexRegistry(request_log.settings.resolve_path("INDEX_REGISTRY_DB"))
    components = index_components(request_log.settings, "kb")
    index_version = registry.start_build(components)
    ledger_id = request_log.reserve(
        origin="index",
        request_uuid=None,
        index_version=index_version,
        kind="embed_index",
        model="openai/text-embedding-3-small",
        reserved_rub=0.3,
    )
    item = LLMAttempt(
        kind="embed_index",
        attempt_no=1,
        model="openai/text-embedding-3-small",
        latency_ms=1,
        embedding_tokens=10,
        total_tokens=10,
        cost_rub=0.08,
        cost_source="estimated",
        http_status=200,
        origin="index",
        index_version=index_version,
        ledger_id=ledger_id,
    )
    detail_id = registry.record_call(index_version, item)
    request_log.recover(registry)
    with sqlite3.connect(request_log.db_path) as conn:
        row = conn.execute(
            "SELECT state, cost_source, budget_amount_rub, index_call_id FROM spend_ledger"
        ).fetchone()
        assert row == ("settled", "estimated", 0.08, detail_id)
        assert conn.execute("SELECT estimated_rub FROM spend_daily").fetchone()[0] == 0.08
    # Повторный запуск не создаёт второй settlement или корректировку.
    request_log.recover(registry)
    with sqlite3.connect(request_log.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM spend_adjustments").fetchone()[0] == 1


def test_settled_actual_survives_restart_unchanged(request_log, context, empty_index_registry):
    request_log.create_request(context, "Вопрос")
    ledger_id = request_log.reserve(
        origin="request", request_uuid=context.request_uuid, index_version=None,
        kind="generate", model="openai/gpt-6-luna", reserved_rub=0.4,
    )
    item = LLMAttempt(
        kind="generate", attempt_no=1, model="openai/gpt-6-luna", latency_ms=1,
        cost_rub=0.15, cost_source="actual", http_status=200,
        request_uuid=context.request_uuid, ledger_id=ledger_id,
    )
    detail = request_log.record_request_attempt(item)
    request_log.settle(item, detail_id=detail)
    request_log.recover(empty_index_registry)
    with sqlite3.connect(request_log.db_path) as conn:
        assert conn.execute("SELECT budget_rub, actual_rub FROM spend_daily").fetchone() == (0.15, 0.15)
        assert conn.execute("SELECT COUNT(*) FROM spend_adjustments").fetchone()[0] == 1


def test_synthetic_v1_migration_preserves_requests_ledger_and_aggregates(stage3_settings, fixed_clock, empty_index_registry):
    settings = stage3_settings()
    path = settings.resolve_path("REQUEST_LOG_DB")
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(
            """
            CREATE TABLE requests (id INTEGER PRIMARY KEY, request_uuid TEXT, ts_utc TEXT, status TEXT);
            INSERT INTO requests VALUES (1, 'old-request', '2025-01-01T00:00:00+00:00', 'in_progress');
            CREATE TABLE spend_ledger (
                id INTEGER PRIMARY KEY, ts_utc TEXT, day_local TEXT, month_local TEXT,
                origin TEXT, request_uuid TEXT, llm_call_id INTEGER, index_version TEXT,
                index_call_id INTEGER, kind TEXT, model TEXT, reserved_rub REAL,
                cost_rub REAL, cost_source TEXT, budget_amount_rub REAL,
                state TEXT, recovered_without_detail INTEGER
            );
            INSERT INTO spend_ledger VALUES (
                1, '2026-12-19T00:00:00+00:00', '2026-12-19', '2026-12',
                'index', NULL, NULL, 'idx', 10, 'embed_index',
                'openai/text-embedding-3-small', 0.3, 0.2, 'actual', 0.2, 'settled', 0
            );
            CREATE TABLE spend_daily (
                period TEXT PRIMARY KEY, budget_rub REAL, actual_rub REAL,
                estimated_rub REAL, unknown_count INTEGER, calls_count INTEGER,
                limit_rub REAL, updated_utc TEXT
            );
            INSERT INTO spend_daily VALUES ('2026-12-19', 99, 99, 0, 0, 1, 100, 'old');
            PRAGMA user_version=1;
            """
        )
    log = RequestLog(settings, clock=fixed_clock)
    log.recover(empty_index_registry)
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
        request_columns = {row[1] for row in conn.execute("PRAGMA table_info(requests)")}
        assert {
            "rewrite_source", "fallback_reason", "depends_on_history", "topic_guard",
            "qa_direct_basis", "direct_band", "slot_unknown", "qa_reason", "ref_notices",
            "context_units_count", "context_chars",
        } <= request_columns
        assert conn.execute("SELECT status FROM requests WHERE request_uuid='old-request'").fetchone()[0] == "abandoned"
        assert conn.execute("SELECT budget_amount_rub FROM spend_ledger WHERE id=1").fetchone()[0] == 0.2
        assert conn.execute("SELECT budget_rub, actual_rub FROM spend_daily").fetchone() == (0.2, 0.2)
        assert conn.execute("SELECT budget_rub FROM spend_monthly").fetchone()[0] == 0.2


def test_v3_migration_preserves_chunks_and_allows_assembly_rows(stage3_settings):
    settings = stage3_settings()
    path = settings.resolve_path("REQUEST_LOG_DB")
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(
            """
            CREATE TABLE requests (
                id INTEGER PRIMARY KEY, request_uuid TEXT UNIQUE, ts_utc TEXT,
                status TEXT, created_utc TEXT
            );
            INSERT INTO requests VALUES (1, 'old', '2026-01-01T00:00:00+00:00', 'ok', '2026-01-01T00:00:00+00:00');
            CREATE TABLE retrieved_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_uuid TEXT NOT NULL,
                request_log_id INTEGER NOT NULL,
                rank INTEGER NOT NULL,
                chunk_id TEXT NOT NULL,
                distance REAL,
                similarity REAL,
                used_in_prompt INTEGER NOT NULL
            );
            INSERT INTO retrieved_chunks VALUES (1, 'old', 1, 1, 'chunk-old', 0.2, 0.8, 1);
            CREATE TABLE qa_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_uuid TEXT NOT NULL,
                request_log_id INTEGER NOT NULL,
                rank INTEGER NOT NULL,
                qa_id TEXT,
                distance REAL,
                match_kind TEXT NOT NULL DEFAULT 'embedding'
            );
            PRAGMA user_version=3;
            """
        )
    RequestLog(settings)
    with sqlite3.connect(path) as conn:
        rank_info = next(row for row in conn.execute("PRAGMA table_info(retrieved_chunks)") if row[1] == "rank")
        assert rank_info[3] == 0
        assert conn.execute("SELECT chunk_id, in_pool FROM retrieved_chunks").fetchone() == ("chunk-old", 1)
        conn.execute(
            "INSERT INTO retrieved_chunks (request_uuid, request_log_id, rank, chunk_id, used_in_prompt, in_pool) VALUES ('old', 1, NULL, 'assembly', 1, 0)"
        )
        qa_columns = {row[1] for row in conn.execute("PRAGMA table_info(qa_candidates)")}
        assert {"d_eff", "emb_score", "lex_score", "combined_score", "emb_norm", "lex_norm", "rank_vector", "decision_reason"} <= qa_columns
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='context_units'").fetchone()


def test_188_migration_from_148_fixture(tmp_path):
    settings_obj = load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path), "PROXYAPI_API_KEY": "sk-test"})
    path = settings_obj.resolve_path("REQUEST_LOG_DB")
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(
            """
            CREATE TABLE requests (
                id INTEGER PRIMARY KEY, request_uuid TEXT, ts_utc TEXT, status TEXT, answer TEXT
            );
            INSERT INTO requests VALUES (1, 'old', '2026-12-20T00:00:00+00:00', 'ok', 'старый ответ');
            CREATE TABLE qa_candidates (
                id INTEGER PRIMARY KEY, request_uuid TEXT, request_log_id INTEGER,
                rank INTEGER, qa_id TEXT, distance REAL, match_kind TEXT
            );
            INSERT INTO qa_candidates VALUES (1, 'old', 1, 1, 'qa001', 0.2, 'embedding');
            CREATE TABLE llm_calls (
                id INTEGER PRIMARY KEY, request_uuid TEXT, request_log_id INTEGER, ledger_id INTEGER,
                ts_utc TEXT, kind TEXT CHECK(kind IN ('normalize', 'generate', 'embed_retrieval', 'embed_cache', 'embed_qa')),
                attempt_no INTEGER, model TEXT, cost_source TEXT, prompt_tokens INTEGER
            );
            INSERT INTO llm_calls VALUES (1, 'old', 1, 1, '2026-12-20T00:00:00+00:00', 'generate', 1, 'openai/gpt-6-luna', 'actual', 3);
            CREATE TABLE spend_ledger (
                id INTEGER PRIMARY KEY, ts_utc TEXT, day_local TEXT, month_local TEXT,
                origin TEXT, request_uuid TEXT, llm_call_id INTEGER REFERENCES llm_calls(id),
                kind TEXT, model TEXT, reserved_rub REAL,
                cost_rub REAL, cost_source TEXT, budget_amount_rub REAL, state TEXT
            );
            INSERT INTO spend_ledger VALUES (
                1, '2026-12-20T00:00:00+00:00', '2026-12-20', '2026-12',
                'request', 'old', 1, 'generate', 'openai/gpt-6-luna', 0.3, 0.2, 'actual', 0.2, 'settled'
            );
            CREATE TABLE spend_adjustments (
                id INTEGER PRIMARY KEY, ts_utc TEXT, ledger_id INTEGER NOT NULL REFERENCES spend_ledger(id),
                old_budget_rub REAL, new_budget_rub REAL, delta_rub REAL, reason TEXT
            );
            INSERT INTO spend_adjustments VALUES (1, '2026-12-20T00:00:00+00:00', 1, 0.3, 0.2, -0.1, 'settle');
            CREATE TABLE spend_daily (
                period TEXT PRIMARY KEY, budget_rub REAL, actual_rub REAL,
                estimated_rub REAL, unknown_count INTEGER, calls_count INTEGER,
                limit_rub REAL, updated_utc TEXT
            );
            INSERT INTO spend_daily VALUES ('2026-12-20', 0.2, 0.2, 0, 0, 1, 100, 'old');
            PRAGMA user_version=4;
            """
        )
    RequestLog(settings_obj)
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT answer FROM requests WHERE request_uuid='old'").fetchone()[0] == "старый ответ"
        assert conn.execute("SELECT cost_rub FROM spend_ledger").fetchone()[0] == 0.2
        assert conn.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0] == 1
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE name='llm_calls_v5'"
        ).fetchone() is None
        ledger_sql = conn.execute("SELECT sql FROM sqlite_master WHERE name='spend_ledger'").fetchone()[0]
        assert "llm_calls_v5" not in ledger_sql
        assert conn.execute("SELECT delta_rub FROM spend_adjustments").fetchone()[0] == -0.1
        assert conn.execute("SELECT budget_rub FROM spend_daily").fetchone()[0] == 0.2
        columns = {row[1] for row in conn.execute("PRAGMA table_info(requests)")}
        assert {"qa_direct_basis", "direct_band", "qa_reason"} <= columns
        candidate_columns = {row[1] for row in conn.execute("PRAGMA table_info(qa_candidates)")}
        assert {"confirm_qa_id", "confirm_scope", "confirm_intent"} <= candidate_columns
        conn.execute(
            """
            INSERT INTO llm_calls (
                request_uuid, request_log_id, ts_utc, kind, attempt_no, model, cost_source
            ) VALUES ('old', 1, '2026-12-21T00:00:00+00:00', 'qa_confirm', 1, 'openai/gpt-6-luna', 'actual')
            """
        )
