"""Тест 210: загрузка, заморозка и отчёт H3 (5.10.5 п. 7, 5.10.6)."""

import json
from collections import Counter
from pathlib import Path

import pytest
import yaml
from rapidfuzz import fuzz

from assistant_api.kb import load_kb_text
from assistant_api.qa_layer.facts import facts_found
from assistant_api.qa_layer.holdout import assert_frozen, evaluate_h2, load_holdout, write_h2_report
from assistant_api.qa_layer.loader import fact_norm, load_qa_base
from assistant_api.settings import load_settings
from scripts import evaluate_holdout as program

ROOT = Path(__file__).resolve().parents[2]
QA = ROOT / "assistant_api/data/qa"
H3 = QA / "qa_holdout3.yaml"
OTHER_SETS = (
    "qa_tests.yaml", "qa_holdout.yaml", "qa_holdout2.yaml", "qa_dev.yaml",
    "qa_dev_ext.yaml", "qa_dev2.yaml", "ragas_cases.yaml",
)


def _rows(name):
    data = yaml.safe_load((QA / name).read_text(encoding="utf-8"))
    rows = data.get("questions") or data.get("tests") or data.get("cases")
    assert rows, name
    return rows


def _results(cases, *, wrong_decisions=0, wrong_facts=0):
    rows = []
    for index, case in enumerate(cases):
        wrong = index < wrong_decisions
        rows.append({
            "id": case["id"],
            "status": "ok",
            "qa_decision": "none" if wrong else case["expected_decision"],
            "qa_id": None if wrong else case.get("expected_qa_id"),
            "answer": "нет сведений" if index < wrong_facts else "; ".join(case["facts"]),
            "expected_d": None if case["expected_decision"] == "none" else 0.1,
        })
    return rows


def test_210_h3_is_frozen_and_approved():
    assert_frozen(H3, ROOT / "CHANGELOG.md", program.H3_SHA256, "H3")
    data = yaml.safe_load(H3.read_text(encoding="utf-8"))
    assert data["status"] == "approved" and data["approved_by"] and data["used_for_tuning"] is False
    assert Counter(row["expected_decision"] for row in load_holdout(H3)) == {"direct": 30, "hybrid": 10, "none": 10}


def test_210_h3_does_not_overlap_other_sets_and_base():
    limit = load_settings().QA_TEST_LEAK_THRESHOLD
    forms = [row["question"] for name in OTHER_SETS for row in _rows(name)]
    for record in load_qa_base(QA / "qa_base.yaml")["records"]:
        forms += [record["question"], *(record.get("paraphrases") or [])]
    forms = [fact_norm(form) for form in forms]
    leaks = [
        row["id"]
        for row in load_holdout(H3)
        if any(fuzz.token_set_ratio(fact_norm(row["question"]), form) >= limit for form in forms)
    ]
    assert leaks == []


def test_210_h3_labels_and_facts_have_a_source():
    records = {row["id"]: row for row in load_qa_base(QA / "qa_base.yaml")["records"]}
    manual = load_kb_text(load_settings())[0]
    for row in load_holdout(H3):
        expected = row.get("expected_qa_id")
        assert (expected is None) == (row["expected_decision"] == "none"), row["id"]
        source = manual
        if expected:
            ids = [expected, *(row.get("additional_qa_ids") or [])]
            assert all(records[qa_id].get("status") in {None, "active"} for qa_id in ids), row["id"]
            source = "\n".join(records[qa_id]["answer"] for qa_id in ids)
        assert facts_found(row["facts"], source), row["id"]


@pytest.mark.parametrize("damage", ["size", "sha"])
def test_210_program_refuses_wrong_file(tmp_path, monkeypatch, damage):
    data = yaml.safe_load(H3.read_text(encoding="utf-8"))
    if damage == "size":
        data["questions"].pop()
    else:
        data["questions"][0]["question"] += " "
    path = tmp_path / "h3.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("QA_HOLDOUT3_FILE", str(path))
    monkeypatch.setattr(program, "RAGPipeline", lambda **_: pytest.fail("конвейер не должен создаваться"))
    with pytest.raises(SystemExit, match="SHA-256"):
        program.main(["--set", "h3"])
    if damage == "size":
        with pytest.raises(ValueError, match="ровно 50"):
            load_holdout(path)


def test_210_check_does_not_create_pipeline(monkeypatch, capsys):
    monkeypatch.setattr(program, "RAGPipeline", lambda **_: pytest.fail("конвейер не должен создаваться"))
    assert program.main(["--set", "h3", "--check"]) == 0
    assert program.H3_SHA256 in capsys.readouterr().out


def test_210_h3_runs_once(tmp_path, monkeypatch):
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports/quality_h3.json").write_text("{}", encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text(program.H3_SHA256, encoding="utf-8")
    monkeypatch.setattr(program, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(program, "RAGPipeline", lambda **_: pytest.fail("конвейер не должен создаваться"))
    with pytest.raises(SystemExit, match="один раз"):
        program.main(["--set", "h3"])


def test_210_partial_row_is_saved_immediately(tmp_path):
    path = tmp_path / "partial.jsonl"
    program._append(path, {"id": "h3-01", "answer": "ответ"})
    assert json.loads(path.read_text(encoding="utf-8")) == {"id": "h3-01", "answer": "ответ"}


def test_210_h3_report_and_h2_regression(tmp_path):
    cases = load_holdout(H3)
    records = {row["id"]: row for row in load_qa_base(QA / "qa_base.yaml")["records"]}
    good = evaluate_h2(cases, _results(cases, wrong_decisions=7, wrong_facts=7), records)
    assert (good["eligible_correct"], good["eligible_need"], good["factual_correct"]) == (43, 43, 43)
    assert good["passed"]
    assert not evaluate_h2(cases, _results(cases, wrong_facts=8), records)["passed"]
    results = _results(cases, wrong_decisions=8)
    accepted = evaluate_h2(cases, results, records)
    assert accepted["decision_gate"] == "не пройден" and accepted["passed"]  # 1.4.26, 5.10.6 п. 5
    regression = evaluate_h2(cases, results, records, regression=True)
    assert regression["decision_gate"] == "не пройден" and regression["passed"]

    path = tmp_path / "quality.md"
    write_h2_report(accepted, path, source="fixture", name="H3", sha256="abc")
    text = path.read_text(encoding="utf-8")
    for part in ("# Приёмка H3", "`abc`", "out_of_band_share", "decision_accuracy_in_band", "Исходы qa_confirm"):
        assert part in text
    write_h2_report(regression, path, source="fixture")
    text = path.read_text(encoding="utf-8")
    assert "# Регрессия H2" in text and "Gate решения: не пройден (информационно)" in text
