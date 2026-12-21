from __future__ import annotations

import yaml

from assistant_api.qa_layer.holdout import evaluate_holdout, load_holdout


def cases():
    return [
        {
            "id": f"h{index:02d}",
            "question": f"Вопрос {index}",
            "expected_decision": "none",
            "expected_qa_id": None,
            "facts": ["факт"],
        }
        for index in range(50)
    ]


def results(decision_correct=50, factual_correct=50, false_direct_at=None):
    rows = []
    for index in range(50):
        wrong_decision = index >= decision_correct
        direct = index == false_direct_at
        rows.append({
            "id": f"h{index:02d}",
            "status": "ok",
            "qa_decision": "direct" if direct else ("hybrid" if wrong_decision else "none"),
            "qa_id": "qa001" if direct else None,
            "answer": "есть факт" if index < factual_correct else "нет сведений",
        })
    return rows


def test_holdout_rejects_49_or_51_questions(tmp_path):
    path = tmp_path / "holdout.yaml"
    path.write_text(yaml.safe_dump({"tests": cases()[:49]}), encoding="utf-8")
    try:
        load_holdout(path)
    except ValueError as exc:
        assert "ровно 50" in str(exc)
    else:
        raise AssertionError("49 вопросов должны отклоняться")


def test_gate_passes_at_43_of_50():
    report = evaluate_holdout(cases(), results(decision_correct=42, factual_correct=43))
    assert report["decision_correct"] == 42
    assert report["factual_correct"] == 43
    assert report["false_direct"] == 0
    assert report["decision_is_gate"] is False
    assert report["passed"]


def test_gate_fails_at_42_or_one_false_direct():
    assert evaluate_holdout(cases(), results(decision_correct=42))["passed"]
    assert not evaluate_holdout(cases(), results(factual_correct=42))["passed"]
    report = evaluate_holdout(cases(), results(false_direct_at=0))
    assert report["false_direct"] == 1
    assert not report["passed"]


def test_execution_error_is_wrong_for_both_metrics():
    rows = results()
    rows[0].update({"status": "error", "error_code": "TRAG-901"})
    report = evaluate_holdout(cases(), rows)
    assert report["decision_correct"] == 49
    assert report["factual_correct"] == 49
    assert not report["details"][0]["completed"]
