from __future__ import annotations

import sqlite3

from assistant_api.index_registry import IndexRegistry
from assistant_api.indexing import index_components
from assistant_api.llm_client import LLMAttempt
from assistant_api.request_log import RequestLog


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
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
        assert conn.execute("SELECT status FROM requests WHERE request_uuid='old-request'").fetchone()[0] == "abandoned"
        assert conn.execute("SELECT budget_amount_rub FROM spend_ledger WHERE id=1").fetchone()[0] == 0.2
        assert conn.execute("SELECT budget_rub, actual_rub FROM spend_daily").fetchone() == (0.2, 0.2)
        assert conn.execute("SELECT budget_rub FROM spend_monthly").fetchone()[0] == 0.2
