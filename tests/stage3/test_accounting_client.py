from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pytest

from assistant_api.accounting import SpendAccounting
from assistant_api.context import RequestContext
from assistant_api.errors import AccountingUnavailableError, BudgetLimitError, PaidCallsBlockedError
from assistant_api.index_registry import IndexRegistry
from assistant_api.indexing import index_components
from assistant_api.llm_client import LLMError, ProxyAPIClient
from assistant_api.request_log import RequestLog


class FakeRaw:
    def __init__(self, response, headers=None):
        self.response = response
        self.status_code = 200
        self.headers = headers or {}

    def parse(self):
        return self.response


class FakeEndpoint:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []
        self.with_raw_response = self

    def create(self, **payload):
        self.calls.append(payload)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return FakeRaw(outcome)


class FakeStatusError(RuntimeError):
    def __init__(self, message, status_code):
        super().__init__(message)
        self.status_code = status_code


class FakePrices:
    def __init__(self, reserved=0.3, estimated=0.12):
        self.reserved = reserved
        self.estimated = estimated

    def reserve(self, **kwargs):
        return self.reserved

    def estimate_usage(self, **kwargs):
        return self.estimated


def response(cost=None, usage_present=True):
    if usage_present:
        usage = SimpleNamespace(
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
            cost_rub=cost,
            completion_tokens_details=SimpleNamespace(reasoning_tokens=0),
        )
    else:
        usage = None
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Ответ"), finish_reason="stop")],
        usage=usage,
    )


def embedding_response():
    return SimpleNamespace(
        data=[SimpleNamespace(index=0, embedding=[0.1] * 1536)],
        usage=SimpleNamespace(prompt_tokens=2, total_tokens=2),
    )


def make_client(log, endpoint, prices=None, registry=None, **kwargs):
    settings = kwargs.pop("settings", log.settings)
    accounting = SpendAccounting(
        settings,
        log,
        registry,
        price_book=prices or FakePrices(),
        on_overrun=kwargs.pop("on_overrun", None),
    )
    sdk = SimpleNamespace(
        chat=SimpleNamespace(completions=endpoint),
        embeddings=kwargs.pop("embeddings", FakeEndpoint()),
    )
    return ProxyAPIClient(
        settings,
        sdk_client=sdk,
        accounting=accounting,
        sleep=lambda _: None,
        **kwargs,
    )


def test_each_retry_has_own_reservation_detail_and_settlement(request_log, context):
    request_log.create_request(context, "Вопрос")
    endpoint = FakeEndpoint(FakeStatusError("temporary", 500), response())
    client = make_client(request_log, endpoint)
    result = client.chat(
        [{"role": "user", "content": "Вопрос"}],
        request_uuid=context.request_uuid,
    )
    assert result.content == "Ответ"
    assert len(endpoint.calls) == 2
    with sqlite3.connect(request_log.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0] == 2
        rows = conn.execute("SELECT state, cost_source, budget_amount_rub FROM spend_ledger ORDER BY id").fetchall()
        assert rows == [("settled", "unknown", 0.3), ("settled", "estimated", 0.12)]
        assert conn.execute("SELECT budget_rub FROM spend_daily").fetchone()[0] == 0.42
        assert conn.execute("SELECT COUNT(*) FROM spend_adjustments").fetchone()[0] == 2


def test_budget_denial_means_zero_api_calls(stage3_settings, fixed_clock, context):
    log = RequestLog(stage3_settings(BUDGET_DAILY_RUB=0.2), clock=fixed_clock)
    log.create_request(context, "Вопрос")
    endpoint = FakeEndpoint(response())
    client = make_client(log, endpoint)
    with pytest.raises(BudgetLimitError) as caught:
        client.chat([{"role": "user", "content": "Вопрос"}], request_uuid=context.request_uuid)
    assert caught.value.error_code == "TRAG-101"
    assert endpoint.calls == []
    with sqlite3.connect(log.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM spend_ledger").fetchone()[0] == 0


def test_paid_call_without_request_row_is_rejected(request_log):
    endpoint = FakeEndpoint(response())
    client = make_client(request_log, endpoint)
    with pytest.raises(AccountingUnavailableError):
        client.chat([{"role": "user", "content": "Вопрос"}], request_uuid="missing")
    assert endpoint.calls == []


def test_402_blocks_next_request_without_api_call(request_log, context):
    request_log.create_request(context, "one")
    endpoint = FakeEndpoint(FakeStatusError("Insufficient funds", 402))
    client = make_client(request_log, endpoint)
    with pytest.raises(LLMError) as caught:
        client.chat([{"role": "user", "content": "one"}], request_uuid=context.request_uuid)
    assert caught.value.error_code == "TRAG-201"

    other = RequestContext(request_no=2, session_id="console:test")
    request_log.create_request(other, "two")
    with pytest.raises(PaidCallsBlockedError) as blocked:
        client.chat([{"role": "user", "content": "two"}], request_uuid=other.request_uuid)
    assert blocked.value.error_code == "TRAG-201"
    assert len(endpoint.calls) == 1


def test_eval_origin_uses_llm_call_foreign_key(request_log):
    context = RequestContext(request_no=1, session_id="eval:test", source="eval")
    request_log.create_request(context, "Эталонный вопрос")
    endpoint = FakeEndpoint(response())
    client = make_client(request_log, endpoint)
    client.chat(
        [{"role": "user", "content": "Эталонный вопрос"}],
        request_uuid=context.request_uuid,
        origin="eval",
    )
    with sqlite3.connect(request_log.db_path) as conn:
        row = conn.execute("SELECT origin, request_uuid, llm_call_id FROM spend_ledger").fetchone()
        assert row[0] == "eval"
        assert row[1] == context.request_uuid
        assert row[2] is not None


def test_index_origin_records_cross_database_detail(request_log, stage3_settings):
    settings = request_log.settings
    registry = IndexRegistry(settings.resolve_path("INDEX_REGISTRY_DB"))
    components = index_components(settings, "kb")
    index_version = registry.start_build(components)
    embeddings = FakeEndpoint(embedding_response())
    client = make_client(request_log, FakeEndpoint(), registry=registry, embeddings=embeddings)
    client.embed("text", kind="embed_index", origin="index", index_version=index_version)
    with sqlite3.connect(request_log.db_path) as conn:
        row = conn.execute("SELECT origin, index_version, index_call_id, request_uuid FROM spend_ledger").fetchone()
        assert row[0] == "index"
        assert row[1] == index_version
        assert row[2] is not None
        assert row[3] is None
    calls = registry.calls(index_version)
    assert len(calls) == 1
    assert calls[0]["ledger_id"] is not None


def test_actual_over_reserve_is_accounted_and_stops_next_call(stage3_settings, fixed_clock, context):
    log = RequestLog(stage3_settings(BUDGET_DAILY_RUB=0.1), clock=fixed_clock)
    log.create_request(context, "one")
    overruns = []
    endpoint = FakeEndpoint(response(cost=0.2))
    client = make_client(
        log,
        endpoint,
        prices=FakePrices(reserved=0.05),
        on_overrun=lambda attempt, reserved: overruns.append((attempt.cost_rub, reserved)),
    )
    client.chat([{"role": "user", "content": "one"}], request_uuid=context.request_uuid)
    assert overruns == [(0.2, 0.05)]
    with sqlite3.connect(log.db_path) as conn:
        assert conn.execute("SELECT budget_rub FROM spend_daily").fetchone()[0] == 0.2
    other = RequestContext(request_no=2, session_id="console:test")
    log.create_request(other, "two")
    with pytest.raises(BudgetLimitError):
        client.chat([{"role": "user", "content": "two"}], request_uuid=other.request_uuid)
    assert len(endpoint.calls) == 1


def test_detail_failure_stops_retries_and_future_calls(request_log, context):
    request_log.create_request(context, "one")

    class BrokenLog:
        settings = request_log.settings
        prices = FakePrices()
        failed = False

        def before_call(self, **kwargs):
            from assistant_api.accounting import Reservation
            return Reservation(1, 0.3, "request", kwargs["request_uuid"], None)

        def after_call(self, attempt, reservation):
            self.failed = True
            raise AccountingUnavailableError("detail unavailable")

    accounting = BrokenLog()
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=FakeEndpoint(response(), response())), embeddings=FakeEndpoint())
    client = ProxyAPIClient(request_log.settings, sdk_client=sdk, accounting=accounting, sleep=lambda _: None)
    with pytest.raises(AccountingUnavailableError):
        client.chat([{"role": "user", "content": "one"}], request_uuid=context.request_uuid)
    assert len(sdk.chat.completions.calls) == 1


def test_429_is_no_charge_but_not_global_block(request_log, context):
    request_log.create_request(context, "one")
    endpoint = FakeEndpoint(FakeStatusError("rate", 429), response())
    client = make_client(
        request_log,
        endpoint,
        settings=request_log.settings.with_overrides({"LLM_RETRIES": 0}),
    )
    with pytest.raises(LLMError) as caught:
        client.chat([{"role": "user", "content": "one"}], request_uuid=context.request_uuid)
    assert caught.value.error_code == "TRAG-301"
    other = RequestContext(request_no=2, session_id="console:test")
    request_log.create_request(other, "two")
    client.chat([{"role": "user", "content": "two"}], request_uuid=other.request_uuid)
    assert len(endpoint.calls) == 2
    with sqlite3.connect(request_log.db_path) as conn:
        assert conn.execute("SELECT state, budget_amount_rub FROM spend_ledger ORDER BY id").fetchall()[0] == ("failed_no_charge", 0.0)
