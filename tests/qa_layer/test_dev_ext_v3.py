"""Дополнение DEV для проверки промпта v3: состав, факты и утечки V-18."""

from __future__ import annotations

from pathlib import Path

import yaml
from rapidfuzz import fuzz

from assistant_api.qa_layer.facts import facts_found
from assistant_api.qa_layer.loader import fact_norm, load_qa_base

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "assistant_api/data/qa/qa_dev_ext.yaml"


def _questions(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rows = data.get("questions") or data.get("tests") or []
    return rows if isinstance(rows, list) else []


def test_dev_ext_approved_shape_facts_and_leaks():
    data = yaml.safe_load(EXT.read_text(encoding="utf-8"))
    assert data["status"] == "approved"
    questions = data["questions"]
    ids = [item["id"] for item in questions]
    assert len(ids) == 20
    assert len(set(ids)) == 20
    assert sum(1 for item in questions if item["expected_decision"] == "none") == 10
    assert sum(1 for item in questions if item["expected_decision"] == "hybrid") == 10

    records = {item["id"]: item for item in load_qa_base(ROOT / "assistant_api/data/qa/qa_base.yaml").get("records") or []}
    for item in questions:
        if item["expected_decision"] != "hybrid":
            assert item.get("expected_qa_id") in (None, "")
            continue
        record = records[item["expected_qa_id"]]
        assert facts_found(item.get("facts") or [], record.get("answer") or "")

    others = []
    for path in (
        ROOT / "assistant_api/data/qa/qa_dev.yaml",
        ROOT / "assistant_api/data/qa/qa_tests.yaml",
        ROOT / "assistant_api/data/qa/qa_holdout.yaml",
        ROOT / "assistant_api/data/qa/qa_holdout2.yaml",
    ):
        others.extend(_questions(path))
    forms = []
    for record in records.values():
        forms.append(record.get("question") or "")
        forms.extend(record.get("paraphrases") or [])
    for item in questions:
        qn = fact_norm(item["question"])
        for form in forms:
            score = 100.0 if qn == fact_norm(form) else fuzz.token_set_ratio(qn, fact_norm(form))
            assert score < 90, (item["id"], form, score)
        for other in others:
            text = other.get("question") or ""
            score = 100.0 if qn == fact_norm(text) else fuzz.token_set_ratio(qn, fact_norm(text))
            assert score < 90, (item["id"], other.get("id"), score)
