"""DEV2: состав, перенос прежних вопросов без изменений, факты и утечки V-18."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import yaml
from rapidfuzz import fuzz

from assistant_api.qa_layer.facts import facts_found
from assistant_api.qa_layer.loader import fact_norm, load_qa_base

DATA = Path(__file__).resolve().parents[2] / "assistant_api/data/qa"


def _questions(name: str) -> list[dict]:
    data = yaml.safe_load((DATA / name).read_text(encoding="utf-8")) or {}
    return data.get("questions") or data.get("tests") or []


def _score(left: str, right: str) -> float:
    left, right = fact_norm(left), fact_norm(right)
    return 100.0 if left == right else fuzz.token_set_ratio(left, right)


def test_dev2_shape_and_unchanged_old_questions():
    data = yaml.safe_load((DATA / "qa_dev2.yaml").read_text(encoding="utf-8"))
    assert data["status"] == "approved"
    assert data["used_for_tuning"] is True
    items = data["questions"]
    assert len({item["id"] for item in items}) == len(items) == 100
    assert Counter(item["expected_decision"] for item in items) == {"direct": 49, "hybrid": 21, "none": 30}
    assert items[:70] == _questions("qa_dev.yaml") + _questions("qa_dev_ext.yaml")


def test_dev2_new_questions_facts_and_leaks():
    items = _questions("qa_dev2.yaml")
    records = {item["id"]: item for item in load_qa_base(DATA / "qa_base.yaml")["records"]}
    forms = [
        (rid, form)
        for rid, record in records.items()
        for form in [record["question"], *(record.get("paraphrases") or [])]
    ]
    for name in ("qa_tests.yaml", "qa_holdout.yaml", "qa_holdout2.yaml"):
        forms.extend((item["id"], item["question"]) for item in _questions(name))
    for index, item in enumerate(items):
        if index < 70:
            continue
        if item["expected_decision"] == "hybrid":
            assert item["facts"]
            assert facts_found(item["facts"], records[item["expected_qa_id"]]["answer"]), item["id"]
        else:
            assert item["expected_qa_id"] is None and item["facts"] == []
        for other_id, text in forms + [(other["id"], other["question"]) for other in items[:index]]:
            assert _score(item["question"], text) < 90, (item["id"], other_id, text)
