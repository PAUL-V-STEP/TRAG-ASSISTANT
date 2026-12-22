"""Тесты 203, 206–208: slot_extra v2, факты v2, ложный direct, intent_changed."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.intent_rules import detect_intent
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.normalization.schema import Entities, InputFix, NormalizedQuery
from assistant_api.normalization.topic_guard import TOPIC_GUARD_VERSION, intent_changed
from assistant_api.qa_layer.confirm import apply_confirm
from assistant_api.qa_layer.facts import fact_found, facts_strict
from assistant_api.qa_layer.holdout import classify_direct
from assistant_api.qa_layer.loader import load_qa_base, load_qa_tests
from assistant_api.qa_layer.matcher import _slot_extra, decide, slots_ok
from assistant_api.qa_layer.review import verified_state
from assistant_api.qa_layer.document import DocumentParts
from assistant_api.kb import load_kb_text
from assistant_api.normalization.canonicalizer import canonicalize
from assistant_api.settings import PROJECT_ROOT, load_settings

ROOT = Path(__file__).resolve().parents[2]


def _nq(question: str, settings) -> NormalizedQuery:
    can = canonicalize(question, settings=settings)
    return NormalizedQuery(
        raw=question,
        cleaned=question,
        input_fix=InputFix(text=question),
        standalone=question,
        canonical=can["canonical"],
        intent=can["intent"],
        entities=can["entities"],
    )


def test_203_empty_record_part_is_unknown_and_filled_mismatch_blocks():
    settings = load_settings()
    query = NormalizedQuery(
        raw="вопрос",
        cleaned="вопрос",
        input_fix=InputFix(text="вопрос"),
        standalone="вопрос",
        canonical="",
        intent="procedure",
        entities=Entities(part="гидрожидкость"),
    )
    empty = {"part": None, "condition": None}
    filled = {"part": "мерное стекло", "condition": None}
    assert _slot_extra(query, empty) == (False, True)
    assert _slot_extra(query, filled) == (True, False)
    conditioned = NormalizedQuery(
        raw="вопрос",
        cleaned="вопрос",
        input_fix=InputFix(text="вопрос"),
        standalone="вопрос",
        canonical="",
        intent="procedure",
        entities=Entities(condition="при морозе"),
    )
    assert slots_ok(conditioned, {"condition": None}) == (False, "condition")
    assert settings.FACT_MATCH_VERSION == "2"


def test_203_offline_replay_restores_direct_when_confirm_is_exact():
    settings = load_settings()
    text, _, _ = load_kb_text(settings)
    document = DocumentParts.parse(text)
    records = load_qa_base(settings.resolve_path("QA_BASE_FILE")).get("records") or []
    for record in records:
        can = canonicalize(record["question"], settings=settings)
        record["_canonical"] = can["canonical"]
        record["_verified_state"] = verified_state(record, document)
    by_id = {record["id"]: record for record in records}
    tests = {item["id"]: item for item in load_qa_tests(settings.resolve_path("QA_TESTS_FILE")).get("tests") or []}
    report = json.loads((PROJECT_ROOT / "reports" / "quality_gpt-6-luna.json").read_text(encoding="utf-8"))
    recorded = {}
    for item in report["runs"][0]["results"]:
        recorded[item["id"]] = item
    for qid, expected in (("t022", "qa022"), ("t026", "qa026"), ("t041", "qa041"), ("c10b", "qa028")):
        question = tests[qid]["question"]
        query = _nq(question, settings)
        distances = {
            candidate["qa_id"]: candidate["raw_distance"]
            for candidate in recorded[qid]["candidates"]
            if candidate.get("raw_distance") is not None
        }
        decision = decide(query, records, distances, settings)
        assert decision.needs_confirm, (qid, decision.reason, decision.qa_id)
        assert decision.slot_unknown is True
        confirmed = apply_confirm(
            decision,
            {"qa_id": decision.qa_id, "scope": "exact", "intent": by_id[decision.qa_id]["intent"]},
            by_id,
            query,
        )
        assert confirmed.decision == "direct", (qid, confirmed.reason, confirmed.qa_id)
        assert confirmed.qa_id == expected


def test_206_fact_match_v2():
    assert fact_found("гидрожидкость", "Уровень гидрожидкости проверяют.")
    assert fact_found("ёлка", "елка")
    assert fact_found("−40 °C", "Допускается -40°С.")
    assert fact_found("5,2 ч", "Норма 5.2 ч.")
    assert not fact_found("2 ч", "Норма 3 ч.")
    assert not fact_found("5,2 ч", "Норма 5,2.")
    assert not fact_found("гидрожидкость бак", "Гидрожидкость в норме. Бак пуст.")
    assert facts_strict(["гидрожидкость"], "гидрожидкости") is False
    assert fact_found("гидрожидкость", "гидрожидкости")


class _PeriodicityClient:
    def chat(self, **kwargs):
        return SimpleNamespace(
            content=json.dumps(
                {
                    "standalone": "Как часто делают санитарную обработку фургона?",
                    "depends_on_history": True,
                    "topic_switch": False,
                    "needs_clarification": False,
                    "clarification_question": None,
                },
                ensure_ascii=False,
            )
        )


def test_207_false_direct_definition():
    assert classify_direct("direct", "qa002", "direct", "qa001", True) == (True, False)
    assert classify_direct("direct", "qa001", "none", None, True) == (True, False)
    assert classify_direct("direct", "qa001", "direct", "qa001", False) == (True, False)
    assert classify_direct("direct", "qa039", "hybrid", "qa039", True) == (False, True)
    h039_answer = "Жидкость должна соответствовать 12-му классу по ГОСТ 17216-71."
    assert fact_found("12-му классу", h039_answer)
    assert fact_found("ГОСТ 17216-71", h039_answer)
    assert classify_direct("direct", "qa039", "hybrid", "qa039", True)[0] is False


def test_208_intent_changed_rejects_periodicity_rewrite():
    assert TOPIC_GUARD_VERSION == "2"
    assert detect_intent("А в каком порядке её делать?")[0] == "procedure"
    assert intent_changed("А в каком порядке её делать?", "Как часто делают санитарную обработку фургона?")
    settings = load_settings()
    memory = DialogMemory(settings)
    memory.add_user("Как часто проводится санитарная обработка фургона?")
    memory.add_assistant("Рекомендуется два-три раза в неделю, при сильном загрязнении — ежедневно (п. 4.3.2).")
    nq = normalize_query("А в каком порядке её делать?", memory, _PeriodicityClient(), settings=settings)
    assert nq.fallback_reason == "intent_changed"
    assert nq.topic_guard == "intent_changed"
    assert detect_intent(nq.standalone)[0] != "periodicity"

    class OtherClient:
        def chat(self, **kwargs):
            return SimpleNamespace(
                content=json.dumps(
                    {
                        "standalone": "Как часто проводится ТО-1?",
                        "depends_on_history": True,
                        "topic_switch": False,
                        "needs_clarification": False,
                        "clarification_question": None,
                    },
                    ensure_ascii=False,
                )
            )

    assert detect_intent("Сколько всего видов ТО у автолифта?")[0] == "other"
    memory = DialogMemory(settings)
    memory.add_user("Как часто проводится ТО-1?")
    memory.add_assistant("ТО-1 проводится через 2 месяца.")
    other = normalize_query("Сколько всего видов ТО у автолифта?", memory, OtherClient(), settings=settings)
    assert other.fallback_reason != "intent_changed"
