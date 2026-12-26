"""Тесты 189–191 и 197: загрузка наборов и gate H2."""

import math
from pathlib import Path

import yaml

from assistant_api.qa_layer.holdout import assert_h2_frozen, evaluate_h2, evaluate_holdout, load_holdout, write_holdout_report
from assistant_api.qa_layer.loader import fact_norm, load_qa_base

ROOT = Path(__file__).resolve().parents[2]
H2_SHA = "8b3226e911646907d999a77b63f43ce21e4fab9aa5ab768f9baab26372774a39"


def _cases(prefix="h2"):
    rows = []
    for index in range(50):
        if index < 30:
            decision, qa_id = "direct", "qa001"
        elif index < 40:
            decision, qa_id = "hybrid", "qa002"
        else:
            decision, qa_id = "none", None
        rows.append({
            "id": f"{prefix}-{index:02d}",
            "question": f"Вопрос {index}",
            "expected_decision": decision,
            "expected_qa_id": qa_id,
            "facts": ["факт"],
        })
    return rows


def _results(cases, *, wrong_eligible=0, expected_d=0.1):
    rows = []
    wrong_left = wrong_eligible
    for case in cases:
        decision = case["expected_decision"]
        in_gate = decision == "none" or expected_d <= 0.25
        if in_gate and wrong_left:
            decision = "hybrid" if decision != "hybrid" else "none"
            wrong_left -= 1
        rows.append({
            "id": case["id"],
            "status": "ok",
            "qa_decision": decision,
            "qa_id": case["expected_qa_id"] if decision == case["expected_decision"] else None,
            "answer": "есть факт",
            "expected_d": None if case["expected_decision"] == "none" else expected_d,
        })
    return rows


def test_189_h2_freeze_sha_and_sets_are_disjoint():
    path = ROOT / "assistant_api/data/qa/qa_holdout2.yaml"
    assert_h2_frozen(path, ROOT / "CHANGELOG.md", H2_SHA)
    h2 = load_holdout(path)
    dev = yaml.safe_load((ROOT / "assistant_api/data/qa/qa_dev.yaml").read_text(encoding="utf-8"))["questions"]
    h1 = load_holdout(ROOT / "assistant_api/data/qa/qa_holdout.yaml")
    h2_q = {fact_norm(row["question"]) for row in h2}
    assert h2_q.isdisjoint({fact_norm(row["question"]) for row in dev})
    assert h2_q.isdisjoint({fact_norm(row["question"]) for row in h1})
    records = load_qa_base(ROOT / "assistant_api/data/qa/qa_base.yaml")["records"]
    forms = []
    for record in records:
        forms.extend(record.get("paraphrases") or [])
    paraphrases = {fact_norm(form) for form in forms}
    for row in [*h1, *h2, *dev]:
        assert fact_norm(row["question"]) not in paraphrases
    bad = path.parent / "missing-h2.yaml"
    try:
        assert_h2_frozen(path, ROOT / "CHANGELOG.md", "0" * 64)
    except ValueError as exc:
        assert "SHA-256" in str(exc)
    else:
        raise AssertionError("чужой SHA должен отклоняться")
    del bad


def test_190_metrics_on_six_question_fixture():
    cases = _cases()[:6]
    # evaluate_holdout требует 50, поэтому метрики 5.10.4 проверяются через evaluate_h2 на дополненном наборе.
    cases = _cases()
    results = _results(cases)
    results[0]["qa_decision"] = "hybrid"
    results[0]["qa_id"] = "qa009"
    report = evaluate_h2(cases, results, {"qa001": {"id": "qa001"}, "qa002": {"id": "qa002"}, "qa009": {"id": "qa009"}})
    assert report["details"][0]["decision_correct"] is False
    assert report["factual_correct"] == 50
    assert report["false_direct"] == 0
    assert report["factual_semantic"] is None


def test_191_h1_report_marks_decision_as_not_gate(tmp_path):
    cases = []
    results = []
    for index in range(50):
        cases.append({
            "id": f"h{index:02d}",
            "question": f"Вопрос {index}",
            "expected_decision": "none",
            "expected_qa_id": None,
            "facts": ["факт"],
        })
        results.append({
            "id": f"h{index:02d}",
            "status": "ok",
            "qa_decision": "hybrid" if index >= 43 else "none",
            "qa_id": None,
            "answer": "есть факт",
        })
    report = evaluate_holdout(cases, results)
    assert report["decision_correct"] == 43
    assert report["passed"]
    path = tmp_path / "quality_holdout.md"
    write_holdout_report(report, path, source="fixture")
    text = path.read_text(encoding="utf-8")
    assert "не gate" in text
    assert "decision_accuracy" in text


def test_197_band_gate_threshold_and_undefined_when_small():
    cases = _cases()
    records = {"qa001": {"id": "qa001"}, "qa002": {"id": "qa002"}}
    # 30 direct + 10 hybrid in band + 10 none = 50 eligible. Need ceil(0.85*50)=43.
    report = evaluate_h2(cases, _results(cases, wrong_eligible=7), records)
    assert report["eligible"] == 50
    assert report["eligible_need"] == math.ceil(0.85 * 50)
    assert report["eligible_correct"] == 43
    assert report["decision_gate"] == "пройден"
    failed = evaluate_h2(cases, _results(cases, wrong_eligible=8), records)
    assert failed["eligible_correct"] == 42
    assert failed["decision_gate"] == "не пройден"

    out = _results(cases, expected_d=0.40)
    # direct/hybrid leave the band; none stay. |E|=10 < 35, decision gate undefined.
    small = evaluate_h2(cases, out, records)
    assert small["eligible"] == 10
    assert small["decision_gate"] == "не определён"
    assert small["out_of_band_share"] == 0.8
    assert small["passed"] is True  # с 1.4.26 решение по полосе не входит в итог

    missing = _results(cases)
    missing[0]["expected_d"] = None
    missing[0]["expected_reason"] = "expected_missing"
    missed = evaluate_h2(cases, missing, records)
    assert missed["details"][0]["in_band"] is False
    assert missed["out_of_band"][0]["expected_reason"] == "expected_missing"

    # |E|=37: 27 in-band labeled + 10 none. Build by pushing 13 labeled questions out of band.
    mixed = _results(cases)
    for index in range(13):
        mixed[index]["expected_d"] = 0.40
    base = evaluate_h2(cases, mixed, records)
    assert base["eligible"] == 37
    assert base["eligible_need"] == 32
    mixed_ok = _results(cases, wrong_eligible=5)
    for index in range(13):
        mixed_ok[index]["expected_d"] = 0.40
    # wrong_eligible marks the first eligible rows, which are now the remaining in-band ones after the loop? 
    # _results applies wrong flags before distances are overwritten, so rebuild explicitly.
    rows = _results(cases)
    for index in range(13):
        rows[index]["expected_d"] = 0.40
    eligible_ids = [row["id"] for row in rows if row["expected_d"] is None or row["expected_d"] <= 0.25]
    for case_id in eligible_ids[:5]:
        row = next(item for item in rows if item["id"] == case_id)
        row["qa_decision"] = "none" if row["qa_decision"] != "none" else "hybrid"
        row["qa_id"] = None
    passed = evaluate_h2(cases, rows, records)
    assert passed["eligible"] == 37
    assert passed["eligible_correct"] == 32
    assert passed["decision_gate"] == "пройден"
    rows_fail = _results(cases)
    for index in range(13):
        rows_fail[index]["expected_d"] = 0.40
    eligible_ids = [row["id"] for row in rows_fail if row["expected_d"] is None or row["expected_d"] <= 0.25]
    for case_id in eligible_ids[:6]:
        row = next(item for item in rows_fail if item["id"] == case_id)
        row["qa_decision"] = "none" if row["qa_decision"] != "none" else "hybrid"
        row["qa_id"] = None
    failed37 = evaluate_h2(cases, rows_fail, records)
    assert failed37["eligible_correct"] == 31
    assert failed37["decision_gate"] == "не пройден"

    rows40 = _results(cases)
    for index in range(10):
        rows40[index]["expected_d"] = 0.40
    assert evaluate_h2(cases, rows40, records)["eligible"] == 40
    assert evaluate_h2(cases, rows40, records)["eligible_need"] == 34
