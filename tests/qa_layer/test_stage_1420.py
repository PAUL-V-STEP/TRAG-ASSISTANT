"""Тесты ТЗ 1.4.20: отбор записи по типу ответа, отказ модели, мягкие слоты."""

from __future__ import annotations

import json

import pytest

from assistant_api.cache import QA_HYBRID_VERSION
from assistant_api.qa_layer.matcher import decide
from assistant_api.settings import PROJECT_ROOT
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
