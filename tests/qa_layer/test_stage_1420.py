"""Тесты ТЗ 1.4.20: отбор записи по типу ответа, отказ модели, мягкие слоты."""

from __future__ import annotations

import json

import pytest

from assistant_api.cache import QA_HYBRID_VERSION
from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.normalization.schema import Entities
from assistant_api.qa_layer.confirm import apply_confirm
from assistant_api.qa_layer.loader import load_qa_base
from assistant_api.qa_layer.matcher import decide, slot_soft_reason, slots_ok
from assistant_api.qa_layer.overlap import blocks_direct
from assistant_api.settings import PROJECT_ROOT, load_settings
from tests.qa_layer.test_stage3_1412 import nq, record, settings


def _pair():
    periodicity = record("qa015", intent="periodicity", question="Как часто проводится санобработка фургона?")
    procedure = record("qa019", intent="procedure", question="Как проводится санобработка фургона?")
    return [periodicity, procedure]


def test_223_close_distance_prefers_record_with_question_intent():
    query = nq("В каком порядке санобработка фургона?", intent="procedure")
    decision = decide(query, _pair(), {"qa015": 0.1361, "qa019": 0.1641}, settings())
    assert decision.qa_id == "qa019"
    assert decision.decision == "hybrid"
    assert decision.reason == "rerank_inversion"
    assert decision.needs_confirm is False
    assert decision.candidates[0]["qa_id"] == "qa019"


@pytest.mark.parametrize(
    "intent, d_other, d_match",
    [
        ("procedure", 0.10, 0.1301),  # разница не меньше QA_MIN_MARGIN
        ("other", 0.1361, 0.1641),  # тип вопроса не определён
        ("procedure", 0.24, 0.26),  # вторая запись дальше 0,25
        ("procedure", 0.30, 0.31),  # широкая полоса
    ],
)
def test_223_rule_does_not_apply(intent, d_other, d_match):
    query = nq("Как часто проводится санобработка фургона?", intent=intent)
    cfg = settings(QA_CONFIRM_BAND_MAX_DISTANCE=0.40)
    decision = decide(query, _pair(), {"qa015": d_other, "qa019": d_match}, cfg)
    assert decision.candidates[0]["qa_id"] == "qa015"


def test_223_c08b_on_saved_distances():
    report = json.loads((PROJECT_ROOT / "tests/fixtures/c08b_candidates.json").read_text(encoding="utf-8"))
    records = [
        record(item["qa_id"], intent=item["intent"], question=item["question"], paraphrases=item["paraphrases"])
        for item in report["candidates"]
    ]
    distances = {item["qa_id"]: item["distance"] for item in report["candidates"]}
    decision = decide(nq(report["question"], intent="procedure"), records, distances, settings())
    assert decision.qa_id == "qa019"
    assert decision.decision == "hybrid"


def test_226_cache_signature_version_is_raised():
    assert QA_HYBRID_VERSION == "2"


@pytest.mark.parametrize("d1", [0.05, 0.2254, 0.32])
@pytest.mark.parametrize(
    "reply",
    [
        {"qa_id": "none", "scope": "other", "intent": "other"},
        {"qa_id": "qa001", "scope": "other", "intent": "parameter_value"},
    ],
)
def test_224_model_reject_gives_none_at_any_distance(d1, reply):
    records = [record(), record("qa002", question="Другой вопрос", answer="Другой ответ")]
    query = nq()
    decision = decide(query, records, {"qa001": d1, "qa002": 0.6}, settings(QA_CONFIRM_BAND_MAX_DISTANCE=0.40))
    assert decision.needs_confirm
    result = apply_confirm(decision, reply, {r["id"]: r for r in records}, query, band_max=0.40)
    assert (result.decision, result.qa_id, result.record) == ("none", None, None)
    assert result.reason == "confirm_reject"


def test_224_unavailable_model_keeps_previous_behaviour():
    records = [record(), record("qa002", question="Другой вопрос", answer="Другой ответ")]
    query = nq()
    decision = decide(query, records, {"qa001": 0.2, "qa002": 0.6}, settings())
    result = apply_confirm(decision, None, {r["id"]: r for r in records}, query)
    assert (result.decision, result.qa_id, result.reason) == ("hybrid", "qa001", "confirm_unavailable")


WIDE = {"QA_CONFIRM_BAND_MAX_DISTANCE": 0.40}
QUESTIONS = {
    "d008": ("Какая полная норма времени указана для СО с разбивкой на собственные работы и работы ТО-1?", "qa008", "level"),
    "d013": ("Сколько минимум должен работать насос без нагрузки, чтобы прогреть гидрожидкость?", "qa013", "condition"),
    "d015": ("Какая рекомендованная частота мойки фургона и в каком случае её проводят каждый день?", "qa015", "period"),
}


def _real(text):
    cfg = load_settings(cli_overrides={"QA_CONFIRM_BAND_MAX_DISTANCE": "0.40"})
    base = {r["id"]: dict(r, _verified_state="verified") for r in load_qa_base(cfg.resolve_path("QA_BASE_FILE"))["records"]}
    return normalize_query(text, DialogMemory(cfg), settings=cfg), base, cfg


@pytest.mark.parametrize("case", sorted(QUESTIONS))
def test_225_soft_record_reaches_model_and_never_becomes_direct(case):
    text, rid, soft = QUESTIONS[case]
    query, base, cfg = _real(text)
    assert not slots_ok(query, base[rid])[0]
    assert slot_soft_reason(query, base[rid]) == soft
    for distance in (0.10, 0.20, 0.30):
        for scope, reason in (("exact", "slot_soft"), ("narrower", "confirm_scope")):
            decision = decide(query, list(base.values()), {rid: distance, "qa035": 0.45}, cfg)
            assert decision.needs_confirm and decision.slot_soft == soft
            assert decision.candidates[0]["qa_id"] == rid
            assert decision.candidates[0]["slots_ok"] is False
            result = apply_confirm(
                decision, {"qa_id": rid, "scope": scope, "intent": base[rid]["intent"]}, base, query, band_max=0.40
            )
            assert (result.decision, result.qa_id) == ("hybrid", rid)
            assert result.reason in ({reason, "confirm_intent"})


@pytest.mark.parametrize("reply", [None, {"qa_id": "none", "scope": "other", "intent": "other"}])
@pytest.mark.parametrize("distance", [0.10, 0.30])
def test_225_soft_record_without_confirmation_is_not_used(reply, distance):
    query, base, cfg = _real(QUESTIONS["d013"][0])
    decision = decide(query, list(base.values()), {"qa013": distance}, cfg)
    assert apply_confirm(decision, reply, base, query, band_max=0.40).decision == "none"


@pytest.mark.parametrize(
    "text, rid",
    [
        ("Сколько длится ЕО без зимней поправки?", "qa006"),  # условие исключено
        ("Сколько длится ЕО зимой?", "qa005"),  # условия нет в записи
        ("Какова трудоемкость ТО-1?", "qa008"),  # назван один вид обслуживания
        ("Как часто мыть фургон каждый день?", "qa032"),  # другой узел
    ],
)
def test_225_hard_conflicts_stay_hard(text, rid):
    query, base, _cfg = _real(text)
    assert not slots_ok(query, base[rid])[0]
    assert slot_soft_reason(query, base[rid]) is None


def test_225_two_mismatches_are_a_conflict():
    query = nq(entities=Entities(period="1/день"))
    assert slot_soft_reason(query, record(period="2/год", condition="зима")) is None


@pytest.mark.parametrize(
    "d_clean, d_soft",
    [(0.05, 0.0), (0.25, 0.01), (0.30, 0.29), (0.30, 0.41)],
)
def test_225_soft_record_does_not_displace_exact_one(d_clean, d_soft):
    clean = record("qa005")
    winter = record("qa006", condition="зима")
    with_soft = decide(nq(), [clean, winter], {"qa005": d_clean, "qa006": d_soft}, settings(**WIDE))
    without = decide(nq(), [clean], {"qa005": d_clean}, settings(**WIDE))
    assert with_soft == without


@pytest.mark.parametrize("overrides", [{"QA_DIRECT_MODE": "distance"}, {"QA_DIRECT_MODE": "off"}])
def test_225_soft_records_need_confirmed_mode(overrides):
    decision = decide(nq(), [record(condition="зима")], {"qa001": 0.05}, settings(**WIDE, **overrides))
    assert (decision.decision, decision.reason) == ("none", "no_candidates")


@pytest.mark.parametrize("query", [nq(rewrite_source="fallback"), nq(intent="procedure")])
def test_225_soft_record_needs_reliable_question_and_same_intent(query):
    decision = decide(query, [record(condition="зима")], {"qa001": 0.05}, settings(**WIDE))
    assert decision.decision == "none"


def test_225_unverified_record_is_not_soft():
    decision = decide(nq(), [record(condition="зима", _verified_state="draft")], {"qa001": 0.05}, settings(**WIDE))
    assert decision.reason == "no_candidates"


def test_225_overlap_rules_do_not_use_soft_mismatch():
    cfg = load_settings()
    base = {r["id"]: r for r in load_qa_base(cfg.resolve_path("QA_BASE_FILE"))["records"]}
    assert blocks_direct(QUESTIONS["d013"][0], base["qa013"], cfg)
