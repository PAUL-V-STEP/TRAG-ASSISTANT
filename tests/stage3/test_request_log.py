from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pytest

from assistant_api.context import RequestContext
from assistant_api.errors import BudgetLimitError, PaidCallsBlockedError
from assistant_api.llm_client import LLMAttempt
from assistant_api.request_log import RequestLog
from assistant_api.telegram_bot import TelegramBotService


def attempt(ledger_id, request_uuid="req", **overrides):
    values = {
        "kind": "generate",
        "attempt_no": 1,
        "model": "openai/gpt-6-luna",
        "latency_ms": 10,
        "prompt_tokens": 10,
        "completion_tokens": 5,
        "total_tokens": 15,
        "cost_rub": 0.2,
        "cost_source": "actual",
        "http_status": 200,
        "request_uuid": request_uuid,
        "ledger_id": ledger_id,
        "origin": "request",
    }
    values.update(overrides)
    return LLMAttempt(**values)


def reserve(log, context, amount=0.3, **overrides):
    values = {
        "origin": "request",
        "request_uuid": context.request_uuid,
        "index_version": None,
        "kind": "generate",
        "model": "openai/gpt-6-luna",
        "reserved_rub": amount,
    }
    values.update(overrides)
    return log.reserve(**values)


def finalize_ok(log, context, **overrides):
    result = {
        "status": "ok",
        "answer": "Ответ",
        "answer_source": "rag",
        "normalized": SimpleNamespace(
            standalone="Вопрос",
            canonical="вопрос",
            intent="procedure",
            rewrite_source="fallback",
            fallback_reason="dependent_standalone",
            depends_on_history=True,
        ),
        "context_docs": [{"id": "chunk-1", "distance": 0.2, "similarity": 0.8}],
        "index_version": "index-1",
        "kb_version": "kb-1",
        "total_ms": 25,
        **overrides,
    }
    log.finalize(context, result)
    return result


def test_request_lifecycle_and_atomic_children(request_log, context):
    request_log.create_request(context, "Вопрос")
    with sqlite3.connect(request_log.db_path) as conn:
        assert conn.execute("SELECT status FROM requests").fetchone()[0] == "in_progress"
    ledger_id = reserve(request_log, context)
    item = attempt(ledger_id, context.request_uuid)
    detail_id = request_log.record_request_attempt(item)
    with sqlite3.connect(request_log.db_path) as conn:
        assert conn.execute("SELECT state FROM spend_ledger").fetchone()[0] == "reserved"
    request_log.settle(item, detail_id=detail_id)
    finalize_ok(request_log, context)

    with sqlite3.connect(request_log.db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM requests").fetchone()
        assert row["request_uuid"] == context.request_uuid
        assert row["status"] == "ok"
        assert row["ts_utc"].endswith("+00:00")
        assert row["prompt_tokens"] == 10
        assert row["embedding_tokens"] is None
        assert row["cost_rub"] == 0.2
        assert row["rewrite_source"] == "fallback"
        assert row["fallback_reason"] == "dependent_standalone"
        assert row["depends_on_history"] == 1
        assert conn.execute("SELECT COUNT(*) FROM retrieved_chunks").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM qa_candidates").fetchone()[0] == 0
        assert [row[name] for name in ("qa_id", "qa_reason", "qa_direct_basis", "direct_band", "qa_base_sha256")] == [None] * 5
        assert row["slot_unknown"] == 0  # колонка NOT NULL
        daily = conn.execute("SELECT * FROM spend_daily").fetchone()
        assert daily["budget_rub"] == 0.2
        assert daily["actual_rub"] == 0.2
        assert daily["calls_count"] == 1
        adjustment = conn.execute("SELECT * FROM spend_adjustments").fetchone()
        assert adjustment["old_budget_rub"] == 0.3
        assert adjustment["new_budget_rub"] == 0.2


def test_finalize_persists_notices_context_units_and_rerank_fields(request_log, context):
    request_log.create_request(context, "Вопрос")
    finalize_ok(
        request_log,
        context,
        ref_notices=[{"notice_identity": "doc:appendix-3", "doc_id": "appendix-3", "n": None, "source": "model"}],
        ref_marker_invalid=[2],
        context_units_count=1,
        context_chars=120,
        context_units=[{
            "unit_rank": 1, "section_id": "section-1", "mode": "whole",
            "part_from": 1, "part_to": 2, "parts_total": 2, "chars": 120,
            "section_score": 0.8, "partial": False,
        }],
        context_docs=[{
            "chunk_id": "chunk-1", "distance": 0.2, "similarity": 0.8,
            "section_id": "section-1", "section_part_no": 1,
            "in_pool": False, "rank": None,
        }],
    )
    with sqlite3.connect(request_log.db_path) as conn:
        conn.row_factory = sqlite3.Row
        request = conn.execute("SELECT * FROM requests").fetchone()
        assert '"doc:appendix-3"' in request["ref_notices"]
        assert '"invalid_markers":[2]' in request["ref_notices"]
        assert request["context_units_count"] == 1
        assert request["context_chars"] == 120
        chunk = conn.execute("SELECT * FROM retrieved_chunks").fetchone()
        assert chunk["rank"] is None and chunk["in_pool"] == 0
        unit = conn.execute("SELECT * FROM context_units").fetchone()
        assert unit["section_id"] == "section-1" and unit["part_to"] == 2


def test_daily_limit_is_checked_in_same_transaction(stage3_settings, fixed_clock, context):
    log = RequestLog(stage3_settings(BUDGET_DAILY_RUB=0.25), clock=fixed_clock)
    log.create_request(context, "one")
    ledger_id = reserve(log, context, 0.2)
    item = attempt(ledger_id, context.request_uuid, cost_rub=0.2)
    detail = log.record_request_attempt(item)
    log.settle(item, detail_id=detail)
    other = RequestContext(request_no=2, session_id="console:test")
    log.create_request(other, "two")
    with pytest.raises(BudgetLimitError) as caught:
        reserve(log, other, 0.1)
    assert caught.value.error_code == "TRAG-101"
    with sqlite3.connect(log.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM spend_ledger").fetchone()[0] == 1


def test_monthly_limit_has_separate_code(stage3_settings, fixed_clock, context):
    log = RequestLog(
        stage3_settings(BUDGET_DAILY_RUB=100, BUDGET_MONTHLY_RUB=0.1),
        clock=fixed_clock,
    )
    log.create_request(context, "one")
    with pytest.raises(BudgetLimitError) as caught:
        reserve(log, context, 0.2)
    assert caught.value.error_code == "TRAG-102"


def test_unknown_cost_keeps_full_reservation(request_log, context):
    request_log.create_request(context, "Вопрос")
    ledger_id = reserve(request_log, context, 0.4)
    item = attempt(ledger_id, context.request_uuid, cost_rub=None, cost_source="unknown")
    detail = request_log.record_request_attempt(item)
    request_log.settle(item, detail_id=detail)
    with sqlite3.connect(request_log.db_path) as conn:
        row = conn.execute("SELECT * FROM spend_ledger").fetchone()
        assert row[14] == 0.4  # budget_amount_rub
        daily = conn.execute("SELECT budget_rub, unknown_count FROM spend_daily").fetchone()
        assert daily == (0.4, 1)


def test_402_no_charge_persists_paid_call_block(request_log, context, empty_index_registry, fixed_clock):
    request_log.create_request(context, "Вопрос")
    ledger_id = reserve(request_log, context)
    item = attempt(
        ledger_id,
        context.request_uuid,
        cost_rub=None,
        cost_source="unknown",
        http_status=402,
        error_type="PaymentRequired",
        error_message="Insufficient funds",
        payment_reason="insufficient_funds",
    )
    detail = request_log.record_request_attempt(item)
    request_log.settle(item, detail_id=detail)
    other = RequestContext(request_no=2, session_id="console:test")
    request_log.create_request(other, "two")
    with pytest.raises(PaidCallsBlockedError) as caught:
        reserve(request_log, other)
    assert caught.value.error_code == "TRAG-201"
    assert caught.value.status == "payment_required"

    restarted = RequestLog(request_log.settings, clock=fixed_clock)
    restarted.recover(empty_index_registry)
    with pytest.raises(PaidCallsBlockedError):
        reserve(restarted, other)


def test_provider_auth_block_is_cleared_only_at_restart(request_log, context, empty_index_registry, fixed_clock):
    request_log.create_request(context, "Вопрос")
    ledger_id = reserve(request_log, context)
    item = attempt(
        ledger_id,
        context.request_uuid,
        cost_rub=None,
        cost_source="unknown",
        http_status=403,
        error_type="PermissionDenied",
    )
    detail = request_log.record_request_attempt(item)
    request_log.settle(item, detail_id=detail)
    restarted = RequestLog(request_log.settings, clock=fixed_clock)
    restarted.recover(empty_index_registry)
    with sqlite3.connect(request_log.db_path) as conn:
        row = conn.execute("SELECT active, reason, cleared_by FROM paid_calls_block").fetchone()
        assert row == (0, None, "restart")
    assert reserve(restarted, context) > 0


@pytest.mark.parametrize("origin", ["request", "eval", "index"])
def test_recovery_without_detail_preserves_reserve_for_every_origin(stage3_settings, fixed_clock, empty_index_registry, origin):
    log = RequestLog(stage3_settings(), clock=fixed_clock)
    context = RequestContext(request_no=1, session_id="test", source="eval" if origin == "eval" else "console")
    request_uuid = None
    if origin != "index":
        log.create_request(context, "Вопрос")
        request_uuid = context.request_uuid
    ledger_id = log.reserve(
        origin=origin,
        request_uuid=request_uuid,
        index_version="idx" if origin == "index" else None,
        kind="embed_index" if origin == "index" else "generate",
        model="openai/text-embedding-3-small" if origin == "index" else "openai/gpt-6-luna",
        reserved_rub=0.5,
    )
    report = log.recover(empty_index_registry)
    with sqlite3.connect(log.db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM spend_ledger WHERE id=?", (ledger_id,)).fetchone()
        assert row["state"] == "settled"
        assert row["cost_source"] == "unknown"
        assert row["recovered_without_detail"] == 1
        assert row["llm_call_id"] is None
        assert row["index_call_id"] is None
        assert row["budget_amount_rub"] == 0.5
        assert conn.execute("SELECT budget_rub FROM spend_daily").fetchone()[0] == 0.5
    assert any("without_detail" in event for event in report)


def test_recovery_uses_detail_written_before_settlement(request_log, context, empty_index_registry):
    request_log.create_request(context, "Вопрос")
    ledger_id = reserve(request_log, context, 0.3)
    item = attempt(ledger_id, context.request_uuid, cost_rub=0.07)
    request_log.record_request_attempt(item)
    request_log.recover(empty_index_registry)
    with sqlite3.connect(request_log.db_path) as conn:
        row = conn.execute("SELECT state, cost_rub, budget_amount_rub, llm_call_id FROM spend_ledger").fetchone()
        assert row[0] == "settled"
        assert row[1] == 0.07
        assert row[2] == 0.07
        assert row[3] is not None
        assert conn.execute("SELECT budget_rub FROM spend_daily").fetchone()[0] == 0.07


def test_in_progress_becomes_abandoned_without_losing_calls(request_log, context, empty_index_registry):
    request_log.create_request(context, "Вопрос")
    ledger_id = reserve(request_log, context)
    item = attempt(ledger_id, context.request_uuid)
    detail = request_log.record_request_attempt(item)
    request_log.settle(item, detail_id=detail)
    request_log.recover(empty_index_registry)
    with sqlite3.connect(request_log.db_path) as conn:
        assert conn.execute("SELECT status FROM requests").fetchone()[0] == "abandoned"
        assert conn.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM spend_ledger").fetchone()[0] == 1


def test_aggregate_drift_is_rebuilt_at_startup(request_log, context, empty_index_registry):
    request_log.create_request(context, "Вопрос")
    ledger_id = reserve(request_log, context)
    item = attempt(ledger_id, context.request_uuid)
    detail = request_log.record_request_attempt(item)
    request_log.settle(item, detail_id=detail)
    with sqlite3.connect(request_log.db_path) as conn:
        conn.execute("UPDATE spend_daily SET budget_rub=999")
    report = request_log.recover(empty_index_registry)
    with sqlite3.connect(request_log.db_path) as conn:
        assert conn.execute("SELECT budget_rub FROM spend_daily").fetchone()[0] == 0.2
    assert any("aggregate_rebuilt" in event for event in report)


def test_ledger_check_constraints_reject_missing_or_invalid_detail(request_log, context):
    request_log.create_request(context, "Вопрос")
    base = {
        "ts_utc": context.created_utc,
        "day_local": "2026-12-19",
        "month_local": "2026-12",
        "origin": "request",
        "request_uuid": context.request_uuid,
        "kind": "generate",
        "model": "openai/gpt-6-luna",
        "reserved_rub": 0.3,
    }
    invalid = [
        {"cost_rub": 0.2, "cost_source": "actual", "budget_amount_rub": 0.2, "state": "settled"},
        {"cost_rub": None, "cost_source": "unknown", "budget_amount_rub": 0, "state": "failed_no_charge"},
        {"cost_rub": 0.2, "cost_source": "actual", "budget_amount_rub": 0.2, "state": "settled", "recovered_without_detail": 1},
    ]
    for values in invalid:
        row = {**base, **values}
        columns = ",".join(row)
        with sqlite3.connect(request_log.db_path) as conn, pytest.raises(sqlite3.IntegrityError):
            conn.execute(f"INSERT INTO spend_ledger ({columns}) VALUES ({','.join('?' for _ in row)})", tuple(row.values()))


def test_error_secrets_are_masked_in_call_and_request(request_log, context):
    request_log.create_request(context, "Вопрос")
    ledger_id = reserve(request_log, context)
    item = attempt(
        ledger_id,
        context.request_uuid,
        http_status=500,
        cost_rub=None,
        cost_source="unknown",
        error_type="ServerError",
        error_message="key sk-test-secret",
    )
    detail = request_log.record_request_attempt(item)
    request_log.settle(item, detail_id=detail)
    result = {
        "status": "error",
        "answer": "Сервис временно недоступен",
        "answer_source": "none",
        "error_code": "TRAG-302",
        "error_type": "ServerError",
        "error_message": "Authorization: Bearer sk-test-secret",
    }
    request_log.finalize(context, result)
    with sqlite3.connect(request_log.db_path) as conn:
        messages = conn.execute("SELECT error_message FROM llm_calls UNION ALL SELECT error_message FROM requests").fetchall()
        assert all("sk-test-secret" not in (row[0] or "") for row in messages)


def test_csv_formula_injection_and_display_timezone(request_log, context, tmp_path):
    request_log.create_request(context, "=FORMULA")
    finalize_ok(request_log, context, answer="+SAFE")
    output = request_log.export_to_csv(tmp_path / "export.csv")
    text = output.read_text(encoding="utf-8-sig")
    assert "'=FORMULA" in text
    assert "'+SAFE" in text
    assert "+03:00" in text


def test_stats_split_answers_by_source(request_log):
    for number, source in enumerate(("rag", "cache_exact", "cache_semantic", "rag"), 1):
        item = RequestContext(request_no=number, session_id="tg:1")
        request_log.create_request(item, "Вопрос")
        finalize_ok(request_log, item, answer_source=source)
    with sqlite3.connect(request_log.db_path) as conn:
        conn.execute("UPDATE requests SET answer_source='qa_direct', qa_id='qa001' WHERE request_no=4")
    stats = request_log.get_stats()
    assert stats["answer_sources"] == {"rag": 1, "cache_exact": 1, "cache_semantic": 1, "qa_direct": 1}
    text = TelegramBotService._format_stats(stats, personal=False)
    assert "Ответы из кеша: 2 (67%), по руководству: 1 (33%)" in text
    assert "Прежние версии (Q-A): 1" in text
