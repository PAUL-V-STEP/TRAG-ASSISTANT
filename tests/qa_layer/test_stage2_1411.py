"""Тесты этапа 2 ТЗ 1.4.11: 180–188, 192–194, 196, 198."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from assistant_api.errors import BudgetLimitError
from assistant_api.llm_client import LLMError, ProxyAPIClient
from assistant_api.normalization.intent_rules import detect_intent
from assistant_api.normalization.schema import Entities, InputFix, NormalizedQuery
from assistant_api.qa_layer.confirm import apply_confirm
from assistant_api.qa_layer.direct_review import (
    apply_direct_packet,
    direct_summary,
    export_direct_packet,
    select_for_review,
)
from assistant_api.qa_layer.matcher import decide
from assistant_api.qa_layer.responder import format_direct
from assistant_api.qa_layer.runtime import QARuntime
from assistant_api.request_log import RequestLog
from assistant_api.settings import ConfigError, load_settings

ROOT = Path(__file__).resolve().parents[2]


def settings(**overrides):
    values = {
        "QA_STOP_RULES_ENABLED": False,
        "QA_DIRECT_MAX_DISTANCE": 0.12,
        "QA_HYBRID_MAX_DISTANCE": 0.25,
        "QA_DIRECT_CONFIRM_MAX_DISTANCE": 0.25,
        "QA_MIN_MARGIN": 0.03,
        "QA_REQUIRE_VERIFIED": True,
        "QA_MODE": "full",
        "QA_DIRECT_MODE": "confirmed",
        "QA_CANDIDATE_K": 20,
        "QA_LEXICAL_WEIGHT": 0.3,
        "QA_TOP_K": 5,
        "QA_HYBRID_DRAFT_MODE": "exclude",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def nq(text="Какова трудоемкость ТО-1?", intent="parameter_value", **kwargs):
    entities = kwargs.pop("entities", Entities())
    return NormalizedQuery(
        raw=text,
        cleaned=text,
        input_fix=InputFix(text=text),
        standalone=text,
        canonical="",
        intent=intent,
        entities=entities,
        **kwargs,
    )


def record(rid="qa001", intent="parameter_value", answer="Трудоемкость 2 ч.", **kwargs):
    item = {
        "id": rid,
        "question": "Какова трудоемкость ТО-1?",
        "paraphrases": [],
        "answer": answer,
        "intent": intent,
        "source": ["1.1"],
        "_verified_state": "verified",
        "_canonical": "",
    }
    item.update(kwargs)
    return item


def ready_decision(distance=0.10, second=0.20, **kwargs):
    first = record()
    other = record("qa002", question="Другой вопрос", answer="Другой ответ")
    query = nq()
    decision = decide(
        query,
        [first, other],
        {"qa001": distance, "qa002": second},
        settings(**kwargs),
    )
    return query, decision, {"qa001": first, "qa002": other}


def test_180_confirmed_direct_keeps_record_answer():
    query, decision, records = ready_decision()
    assert decision.needs_confirm
    confirmed = apply_confirm(
        decision,
        {"qa_id": "qa001", "scope": "exact", "intent": "parameter_value"},
        records,
        query,
    )
    assert confirmed.decision == "direct"
    assert confirmed.qa_direct_basis == "confirmed"
    assert confirmed.qa_id == "qa001"
    text = format_direct(confirmed)
    assert text.startswith(records["qa001"]["answer"])


@pytest.mark.parametrize(
    "case",
    ["distance", "margin", "rerank", "unverified", "intent", "number", "slot", "fallback"],
)
def test_181_each_condition_blocks_confirm(case):
    first = record()
    other = record("qa002", question="Совсем иной текст", answer="Иное")
    query = nq()
    distances = {"qa001": 0.10, "qa002": 0.30}
    cfg = settings()
    if case == "distance":
        distances["qa001"] = 0.26
    elif case == "margin":
        distances["qa002"] = 0.12
    elif case == "rerank":
        first = record(question="Какова трудоемкость ТО-1?")
        other = record("qa002", question="Совсем иной текст")
        distances = {"qa001": 0.20, "qa002": 0.10}
        cfg = settings(QA_LEXICAL_WEIGHT=0.9)
    elif case == "unverified":
        first["_verified_state"] = "draft"
    elif case == "intent":
        query = nq(intent="procedure")
    elif case == "number":
        query = nq(entities=Entities(numbers=["99"]))
    elif case == "slot":
        query = nq(entities=Entities(operation="осмотр"))
        first = record(operation="промывка")
    elif case == "fallback":
        query = nq(rewrite_source="fallback")
    decision = decide(query, [first, other], distances, cfg)
    assert decision.decision != "direct"
    assert decision.needs_confirm is False


@pytest.mark.parametrize(
    "reply, reason, qa_id",
    [
        ({"qa_id": "qa001", "scope": "broader", "intent": "parameter_value"}, "confirm_scope", "qa001"),
        ({"qa_id": "qa001", "scope": "narrower", "intent": "parameter_value"}, "confirm_scope", "qa001"),
        ({"qa_id": "qa002", "scope": "exact", "intent": "parameter_value"}, "confirm_switch", "qa002"),
        ({"qa_id": "qa002", "scope": "broader", "intent": "parameter_value"}, "confirm_other", "qa001"),
        ({"qa_id": "qa002", "scope": "narrower", "intent": "parameter_value"}, "confirm_other", "qa001"),
        ({"qa_id": "none", "scope": "other", "intent": "other"}, "confirm_reject", "qa001"),
        ({"qa_id": "qa001", "scope": "other", "intent": "parameter_value"}, "confirm_reject", "qa001"),
        (None, "confirm_unavailable", "qa001"),
    ],
)
def test_182_confirm_outcomes_never_direct_on_other_record(reply, reason, qa_id):
    query, decision, records = ready_decision()
    result = apply_confirm(decision, reply, records, query)
    assert result.decision != "direct"
    assert result.reason == reason
    assert result.qa_id == qa_id
    if reply and reply["qa_id"] == "qa002":
        assert result.decision == "hybrid"


def test_182_invalid_json_is_unavailable():
    from assistant_api.qa_layer.confirm import parse_confirm_reply

    assert parse_confirm_reply("не json", {"qa001"}) is None


def test_183_qa_confirm_is_journaled_with_limits(tmp_path, monkeypatch):
    from assistant_api.accounting import SpendAccounting
    from assistant_api.context import RequestContext
    from tests.stage3.test_pipeline_journal import FakeEndpoint, FakePrices, chat_response

    monkeypatch.setattr(
        "assistant_api.llm_client.tiktoken.encoding_for_model",
        lambda _: SimpleNamespace(encode=lambda text: list(text.encode("utf-8"))),
    )
    settings_obj = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "PROXYAPI_API_KEY": "sk-test-secret",
            "BUDGET_DAILY_RUB": 100,
        }
    )
    log = RequestLog(settings_obj)
    context = RequestContext(request_no=1, session_id="s")
    log.create_request(context, "Вопрос")
    endpoint = FakeEndpoint(chat_response('{"qa_id":"qa001","scope":"exact","intent":"parameter_value"}'))
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=endpoint), embeddings=FakeEndpoint())
    client = ProxyAPIClient(settings_obj, sdk_client=sdk, price_book=FakePrices(), sleep=lambda _: None)
    client.configure_accounting(SpendAccounting(settings_obj, log, price_book=FakePrices()))
    client.chat(
        [{"role": "user", "content": "Вопрос"}],
        kind="qa_confirm",
        max_completion_tokens=80,
        temperature=0,
        request_uuid=context.request_uuid,
    )
    payload = endpoint.calls[0]
    assert payload["temperature"] == 0
    assert payload["max_completion_tokens"] == 80
    with sqlite3.connect(log.db_path) as conn:
        assert conn.execute("SELECT kind FROM llm_calls").fetchone()[0] == "qa_confirm"
        assert conn.execute("SELECT COUNT(*) FROM spend_ledger").fetchone()[0] == 1

    denied = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path / "deny"),
            "PROXYAPI_API_KEY": "sk-test-secret",
            "BUDGET_DAILY_RUB": 0.01,
        }
    )
    denied_log = RequestLog(denied)
    denied_ctx = RequestContext(request_no=1, session_id="s")
    denied_log.create_request(denied_ctx, "Вопрос")
    denied_client = ProxyAPIClient(
        denied,
        sdk_client=sdk,
        price_book=FakePrices(),
        sleep=lambda _: None,
    )
    denied_client.configure_accounting(SpendAccounting(denied, denied_log, price_book=FakePrices()))
    with pytest.raises(BudgetLimitError):
        denied_client.chat(
            [{"role": "user", "content": "Вопрос"}],
            kind="qa_confirm",
            request_uuid=denied_ctx.request_uuid,
        )


def test_184_distance_off_and_production(tmp_path):
    query = nq()
    records = [record(), record("qa002", question="Другой")]
    distances = {"qa001": 0.10, "qa002": 0.40}
    distance = decide(query, records, distances, settings(QA_DIRECT_MODE="distance", QA_REQUIRE_VERIFIED=False))
    assert distance.decision == "direct"
    assert distance.qa_direct_basis == "distance"
    off = decide(query, records, distances, settings(QA_DIRECT_MODE="off", QA_REQUIRE_VERIFIED=False))
    assert off.decision != "direct"
    assert off.reason == "direct_off"
    with pytest.raises(ConfigError, match="QA_DIRECT_MODE=distance"):
        load_settings(
            cli_overrides={
                "APP_PROFILE": "production",
                "TRAG_DATA_DIR": str(tmp_path),
                "QA_LAYER_ENABLED": True,
                "QA_MODE": "full",
                "QA_VALIDATE_STRICT": True,
                "REFS_REQUIRE_MAPPED": True,
                "QA_DIRECT_MODE": "distance",
            }
        )


def test_185_intent_regression_and_markers():
    data = yaml.safe_load((ROOT / "assistant_api/data/qa/qa_base.yaml").read_text(encoding="utf-8"))
    records = data["records"]
    questions_ok = 0
    matched = 0
    total = 0
    misses = []
    for item in records:
        texts = [item["question"], *(item.get("paraphrases") or [])]
        for index, text in enumerate(texts):
            total += 1
            got = detect_intent(text)[0]
            if got == item["intent"]:
                matched += 1
                if index == 0:
                    questions_ok += 1
            else:
                misses.append(f"{item['id']}: {text} -> {got}")
    assert questions_ok == 50, misses
    assert matched / total >= 0.95, misses
    markers = {
        "Какой промежуток времени между ТО?": "periodicity",
        "Какая наработка до обслуживания?": "periodicity",
        "Какой верхний предел давления?": "parameter_value",
        "Какое содержание работ ТО-1?": "procedure",
        "Что контролировать при осмотре?": "procedure",
        "Что делают при ТО-1?": "procedure",
        "Из чего состоит узел?": "other",
        "Какой уровень масла?": "parameter_value",
        "Какое давление в системе?": "parameter_value",
        "Какой момент затяжки?": "parameter_value",
    }
    for text, expected in markers.items():
        assert detect_intent(text)[0] == expected, text


def test_186_cache_signature_and_direct_not_cached(tmp_path, monkeypatch):
    from assistant_api.cache import RAGCache
    from assistant_api.indexing import compute_index_version, index_components
    from tests.stage3.test_pipeline_journal import FakeEndpoint, build_pipeline, chat_response, embed_response

    base = load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path / "a"), "QA_DIRECT_MODE": "confirmed"})
    changed = load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path / "b"), "QA_DIRECT_MODE": "off"})
    cache_a = RAGCache(str(tmp_path / "a.db"), settings=base, index_version="idx")
    cache_b = RAGCache(str(tmp_path / "b.db"), settings=changed, index_version="idx")
    assert cache_a._signature("c", "procedure", None, None) != cache_b._signature("c", "procedure", None, None)
    assert compute_index_version(index_components(base, "kb")) == compute_index_version(index_components(changed, "kb"))

    (tmp_path / "pipe").mkdir()
    pipeline, _store = build_pipeline(
        monkeypatch,
        tmp_path / "pipe",
        FakeEndpoint(chat_response(), chat_response()),
        FakeEndpoint(embed_response(), embed_response(), embed_response(), embed_response()),
        QA_LAYER_ENABLED=True,
        QA_MODE="full",
        SEMANTIC_CACHE_ENABLED=True,
    )
    calls = {"n": 0}
    winner = record()

    def fake_lookup(*_args, **_kwargs):
        calls["n"] += 1
        from assistant_api.qa_layer.matcher import QADecision

        return QADecision(
            decision="direct",
            qa_id="qa001",
            record=winner,
            reason="confirmed",
            qa_direct_basis="confirmed",
            direct_band="core",
        )

    pipeline.qa.lookup = fake_lookup
    first = pipeline.query("Какова трудоемкость ТО-1?")
    second = pipeline.query("Какова трудоемкость ТО-1?")
    assert first["answer_source"] == "qa_direct"
    assert second["from_cache"] is False
    assert calls["n"] == 2
    assert pipeline.cache.count() == 0


def test_187_direct_band_requires_confirmation():
    _query, core, _records = ready_decision(distance=0.12)
    _query, extended, _records = ready_decision(distance=0.13)
    assert core.direct_band == "core"
    assert extended.direct_band == "extended"
    assert core.decision != "direct"
    assert extended.decision != "direct"
    assert core.needs_confirm and extended.needs_confirm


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


def test_192_review_packet_sampling_and_journal(tmp_path):
    settings_obj = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "PROXYAPI_API_KEY": "sk-test",
            "QA_REVIEW_LOG": str(tmp_path / "review_log.jsonl"),
        }
    )
    log = RequestLog(settings_obj)
    path = log.db_path
    with sqlite3.connect(path) as conn:
        conn.execute(
            """
            INSERT INTO requests (
                request_uuid, ts_utc, created_utc, query_raw, query_standalone, qa_id,
                direct_band, answer_source, status
            ) VALUES ('ext-1', '2026-12-21T00:00:00+00:00', '2026-12-21T00:00:00+00:00', 'Вопрос', 'Вопрос', 'qa001', 'extended', 'qa_direct', 'ok')
            """
        )
        conn.execute(
            """
            INSERT INTO qa_candidates (
                request_uuid, request_log_id, rank, qa_id, distance, match_kind,
                confirm_qa_id, confirm_scope, confirm_intent
            ) VALUES ('ext-1', 1, 1, 'qa001', 0.2, 'embedding', 'qa001', 'exact', 'parameter_value')
            """
        )
    packet = export_direct_packet(settings_obj, "2026-12-01")
    for field in ("Вопрос", "qa001", "d1:", "extended", "qa_confirm"):
        assert field in packet
    assert "sk-test" not in packet
    marked = packet.replace("- решение:", "- решение: false_direct")
    assert apply_direct_packet(settings_obj, marked, "owner") == 1
    lines = settings_obj.resolve_path("QA_REVIEW_LOG").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[-1])["event"] == "direct_reviewed"
    rows = [
        {"request_uuid": "core-keep", "direct_band": "core"},
        {"request_uuid": "ext-keep", "direct_band": "extended"},
    ]
    chosen = select_for_review(rows, reviewed_extended=0, share=0.1, full_limit=200)
    assert any(row["request_uuid"] == "ext-keep" for row in chosen)


def test_193_false_direct_summary_and_readme(tmp_path):
    settings_obj = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "PROXYAPI_API_KEY": "sk-test",
            "QA_REVIEW_LOG": str(tmp_path / "review_log.jsonl"),
        }
    )
    RequestLog(settings_obj)
    apply_direct_packet(
        settings_obj,
        "## req-1\n- решение: false_direct\n",
        "owner",
    )
    stats = direct_summary(settings_obj)
    assert stats["false_direct"] == 1
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "QA_DIRECT_MODE" in readme and "off" in readme
    assert "без пересборки индекса" in readme


def test_194_prompt_sha_matches_changelog():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    files = sorted((ROOT / "assistant_api/prompts").glob("qa_confirm_ru_v*.txt"))
    assert files
    for path in files:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest in changelog
        assert path.name in changelog
    assert "QA_CONFIRM_PROMPT_VERSION=1" in changelog or "версии 1" in changelog


def test_196_daily_summary_contains_bands(tmp_path):
    from datetime import datetime, timezone

    from assistant_api.admin_summary import AdminSummary

    settings_obj = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "PROXYAPI_API_KEY": "sk-test",
            "TG_ADMIN_IDS": "1",
            "DISPLAY_TZ": "UTC",
            "QA_REVIEW_LOG": str(tmp_path / "review_log.jsonl"),
        }
    )
    RequestLog(settings_obj)
    service = AdminSummary(settings_obj, lambda: "index-v1", clock=lambda: datetime(2026, 12, 21, 10, tzinfo=timezone.utc))
    row = {
        "summary_date": "2026-12-21",
        "index_version": "index-v1",
        "events_count": 0,
        "first_event_utc": None,
        "last_event_utc": None,
    }
    message = service._message(row, None)
    assert "core=" in message
    assert "extended=" in message
    assert "непросмотренных=" in message


def test_198_intent_order():
    query, decision, records = ready_decision()
    assert decision.needs_confirm
    same = apply_confirm(
        decision,
        {"qa_id": "qa001", "scope": "exact", "intent": "procedure"},
        records,
        query,
    )
    assert same.decision == "direct"

    other_query = nq(intent="other")
    other_decision = decide(
        other_query,
        [record(), record("qa002", question="Другой")],
        {"qa001": 0.10, "qa002": 0.30},
        settings(),
    )
    assert other_decision.needs_confirm
    mismatch = apply_confirm(
        other_decision,
        {"qa_id": "qa001", "scope": "exact", "intent": "procedure"},
        records,
        other_query,
    )
    assert mismatch.decision == "hybrid"
    assert mismatch.reason == "confirm_intent"

    definite = decide(
        nq(intent="procedure"),
        [record(), record("qa002", question="Другой")],
        {"qa001": 0.10, "qa002": 0.30},
        settings(),
    )
    assert definite.needs_confirm is False
    assert definite.reason == "intent_mismatch"


def test_confirm_timeout_is_unavailable():
    runtime = QARuntime.__new__(QARuntime)
    runtime.settings = settings(QA_CONFIRM_TOP_K=5, QA_CONFIRM_ANSWER_MAX_CHARS=1500, QA_CONFIRM_MAX_TOKENS=80, QA_CONFIRM_TEMPERATURE=0, QA_HYBRID_MAX_DISTANCE=0.25)
    runtime.records = [record()]
    query, decision, _records = ready_decision()

    class Boom:
        def chat(self, *_args, **_kwargs):
            raise TimeoutError("timeout")

    result = runtime._confirm(query, decision, Boom(), "uuid", "request")
    assert result.reason == "confirm_unavailable"
    assert result.decision == "hybrid"
