"""Тесты 253–255: критерий H3 по ТЗ 1.4.26 (5.10.6 п. 5, 7, 8). Ответы искусственные."""

import hashlib
import json
from pathlib import Path

import pytest

from assistant_api.cache import RAGCache
from assistant_api.qa_layer.holdout import evaluate_h2, evaluate_holdout, write_h2_report
from assistant_api.settings import load_settings
from scripts import evaluate_holdout as program

QA = Path(__file__).resolve().parents[2] / "assistant_api/data/qa"
RECORDS = {"qa001": {"id": "qa001"}, "qa002": {"id": "qa002"}}
NOTE = (
    "Порог точности решений 85% снят решением владельца от 26.12.2026 после результатов H2 (28 из 44); "
    "этот прогон не подтверждает качество выбора записи"
)


def _cases():
    labels = [("direct", "qa001")] * 30 + [("hybrid", "qa002")] * 10 + [("none", None)] * 10
    return [
        {
            "id": f"x-{index:02d}", "question": f"Вопрос {index}", "facts": ["5 мм"],
            "expected_decision": decision, "expected_qa_id": qa_id,
        }
        for index, (decision, qa_id) in enumerate(labels)
    ]


def _results(cases, *, wrong_decisions=0, wrong_facts=0, distance=0.1):
    """Неверное решение — none, поэтому неверные факты сами по себе не дают ложный direct."""
    rows = []
    for index, case in enumerate(cases):
        wrong = index < wrong_decisions
        rows.append({
            "id": case["id"],
            "status": "ok",
            "qa_decision": "none" if wrong else case["expected_decision"],
            "qa_id": None if wrong else case["expected_qa_id"],
            "answer": "нет сведений" if index < wrong_facts else "Зазор 5 мм.",
            "expected_d": None if case["expected_decision"] == "none" else distance,
        })
    return rows


# --- 253: условия H3 ----------------------------------------------------------------------


def test_253_facts_threshold_decides():
    cases = _cases()
    ok = evaluate_h2(cases, _results(cases, wrong_decisions=30, wrong_facts=7), RECORDS)
    assert (ok["factual_correct"], ok["false_direct"], ok["eligible_correct"]) == (43, 0, 20)
    assert ok["passed"] is True and ok["former_decision_threshold"]["reached"] is False
    bad = evaluate_h2(cases, _results(cases, wrong_decisions=8, wrong_facts=8), RECORDS)
    assert (bad["factual_correct"], bad["false_direct"]) == (42, 0)
    assert bad["passed"] is False


def test_253_small_band_does_not_block():
    cases = _cases()
    report = evaluate_h2(cases, _results(cases, distance=0.9), RECORDS)
    assert report["eligible"] == 10 and report["decision_gate"] == "не определён"
    assert report["passed"] is True


def test_253_one_false_direct_fails_with_all_facts():
    cases = _cases()
    results = _results(cases)
    results[-1].update(qa_decision="direct", qa_id="qa001")
    report = evaluate_h2(cases, results, RECORDS)
    assert (report["factual_correct"], report["false_direct"]) == (50, 1)
    assert report["former_decision_threshold"]["reached"] is True and report["passed"] is False


@pytest.mark.parametrize("failure", [{"status": "error"}, {"status": "abandoned"}, {"error_code": "TRAG-901"}])
def test_253_failed_question_has_no_facts(failure):
    cases = _cases()
    results = _results(cases, wrong_decisions=8, wrong_facts=7)
    results[7].update(failure)
    report = evaluate_h2(cases, results, RECORDS)
    assert report["factual_correct"] == 42 and report["passed"] is False


# --- 254: отчёт H3 ------------------------------------------------------------------------


@pytest.mark.parametrize("wrong,reached", [(8, False), (7, True)])
def test_254_program_writes_both_reports(tmp_path, monkeypatch, wrong, reached):
    """Полный путь программы без моделей: конвейер и расстояния подменены."""
    cases = _cases()
    answers = {row["id"]: row for row in _results(cases, wrong_decisions=wrong)}

    class Pipeline:
        def __init__(self, **_):
            self.qa = type("Qa", (), {"records": list(RECORDS.values())})()

        def query(self, question, **_):
            return dict(answers[next(case["id"] for case in cases if case["question"] == question)])

    (tmp_path / "reports").mkdir()
    monkeypatch.setenv("TRAG_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(program, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(program, "RAGPipeline", Pipeline)
    monkeypatch.setattr(program, "assert_frozen", lambda *_: "sha-h3")
    monkeypatch.setattr(program, "load_holdout", lambda _: cases)
    monkeypatch.setattr(program, "_expected_d", lambda _, case, *__: (answers[case["id"]]["expected_d"], None))
    assert program.main(["--set", "h3"]) == 0

    data = json.loads((tmp_path / "reports/quality_h3.json").read_text(encoding="utf-8"))
    assert data["passed"] is True and data["decision_is_gate"] is False and data["decision_note"] == NOTE
    assert data["gate"] == {
        "factual_correct_min": 43, "factual_passed": True, "false_direct_max": 0, "false_direct_passed": True,
    }
    former = data["former_decision_threshold"]
    assert (former["status"], former["need"], former["correct"]) == ("информационно", 43, 50 - wrong)
    assert former["reached"] is reached

    text = (tmp_path / "reports/quality_h3.md").read_text(encoding="utf-8")
    state = "достигнут" if reached else "не достигнут"
    for part in (
        "# Приёмка H3", NOTE, f"Прежний порог решений 85%: {state} (информационно)",
        f"decision_accuracy_in_band: {50 - wrong}/50; нужно 43 (информационно)", "out_of_band_share",
        "direct_over_hybrid", "Исходы qa_confirm", "Условие 1", "Условие 2", "- Итог: пройден",
    ):
        assert part in text, part
    assert "Gate решения" not in text
    assert len(list((tmp_path / "data/logs").glob("holdout_partial_h3_*.jsonl"))) == 1
    with pytest.raises(SystemExit, match="один раз"):
        program.main(["--set", "h3"])


# --- 255: неизменность --------------------------------------------------------------------


def test_255_h3_and_base_files_are_the_same():
    for name, sha in (
        ("qa_holdout3.yaml", "fc98cde8206ebaa338031405622b4b70e9f12a69fd0b0d57590a95193de95934"),
        ("qa_base.yaml", "ca6b0fd53359e8e4458758d7998cbeedcb7b817f4595140ffb5e69f2f243443b"),
    ):
        assert hashlib.sha256((QA / name).read_bytes()).hexdigest() == sha, name


def test_255_gate_parameter_is_not_in_cache_signature(tmp_path):
    signatures = [
        RAGCache(
            tmp_path / f"{value}.db",
            settings=load_settings(cli_overrides={"QA_GATE_MIN_ELIGIBLE": value}),
            index_version="v",
        )._signature("c", "other", None, None, "none", None)
        for value in ("35", "40")
    ]
    assert signatures[0] == signatures[1]


def test_255_h1_and_h2_conditions_are_the_same(tmp_path):
    cases = _cases()
    for wrong_facts, passed in ((7, True), (8, False)):
        results = _results(cases, wrong_decisions=30, wrong_facts=wrong_facts)
        assert evaluate_holdout(cases, results)["passed"] is passed
        h2 = evaluate_h2(cases, results, RECORDS, regression=True)
        assert h2["passed"] is passed
        assert "decision_note" not in h2 and "former_decision_threshold" not in h2
    path = tmp_path / "h2.md"
    write_h2_report(h2, path, source="fixture")
    text = path.read_text(encoding="utf-8")
    assert "# Регрессия H2" in text and "Gate решения: не пройден (информационно)" in text and NOTE not in text
