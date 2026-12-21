"""Тест 209: тройной прогон на заглушке."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from assistant_api.quality import run_quality
from assistant_api.settings import load_settings


def _result(test_id: str, passed: bool, decision: str = "direct", qa_id: str = "qa001") -> dict:
    return {
        "id": test_id,
        "type": "match" if test_id != "dg4" else "dialog",
        "status": "pass" if passed else "fail",
        "pass": passed,
        "decision": decision,
        "got_id": qa_id,
        "reason": None,
        "clarification": test_id == "dg4",
        "quality_run_id": test_id,
        "confirm_qa_id": qa_id,
        "confirm_scope": "exact",
    }


def _pack(passed_count: int, direct_count: int, run_id: str, flip: str | None = None) -> list[dict]:
    rows = []
    for index in range(94):
        test_id = "dg4" if index == 93 else f"t{index:03d}"
        passed = True if test_id == "dg4" else index < passed_count
        decision = "direct" if index < direct_count else "hybrid"
        if flip and test_id == flip:
            decision = "hybrid"
        row = _result(test_id, passed, decision=decision)
        row["quality_run_id"] = run_id
        if test_id == "dg4":
            row["type"] = "dialog"
            row["clarification"] = True
            row["pass"] = True
            row["decision"] = "none"
        rows.append(row)
    return rows


def test_triple_run_uses_worst_result_and_marks_unstable(tmp_path):
    settings = load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path), "QA_TEST_RUNS": 3})
    packs = [
        _pack(90, 40, "run-a"),
        _pack(85, 40, "run-b"),
        _pack(90, 20, "run-c", flip="t000"),
    ]
    calls = {"n": 0}

    def fake_run():
        pack = packs[calls["n"]]
        calls["n"] += 1
        return pack

    code = run_quality(
        settings,
        run_tests_fn=fake_run,
        pipeline_parts_fn=lambda _settings: (SimpleNamespace(index_version="idx"), "kb", None),
    )
    report = (tmp_path / "reports" / "quality_gpt-6-luna.md").read_text(encoding="utf-8")
    assert calls["n"] == 3
    assert code == 2
    assert "run-a" in report and "run-b" in report and "run-c" in report
    assert "unstable" in report
    assert "не пройден" in report


def test_one_failed_run_or_low_direct_share_fails_the_gate(tmp_path):
    settings = load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path), "QA_TEST_RUNS": 3})
    packs = [
        _pack(90, 40, "run-a"),
        _pack(85, 40, "run-b"),
        _pack(90, 54, "run-c"),
    ]
    calls = {"n": 0}

    def fake_run():
        pack = packs[calls["n"]]
        calls["n"] += 1
        return pack

    code = run_quality(
        settings,
        run_tests_fn=fake_run,
        pipeline_parts_fn=lambda _settings: (SimpleNamespace(index_version="idx"), "kb", None),
    )
    report = (tmp_path / "reports" / "quality_gpt-6-luna.md").read_text(encoding="utf-8")
    assert calls["n"] == 3
    assert code == 2
    assert "не пройден" in report


def test_execution_error_fails_the_run(tmp_path):
    settings = load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path), "QA_TEST_RUNS": 3})
    calls = {"n": 0}

    def fake_run():
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("прогон оборвался")
        return _pack(90, 40, f"run-{calls['n']}")

    code = run_quality(
        settings,
        run_tests_fn=fake_run,
        pipeline_parts_fn=lambda _settings: (SimpleNamespace(index_version="idx"), "kb", None),
    )
    assert calls["n"] == 3
    assert code == 2


def test_acceptance_refuses_fewer_than_three_runs(tmp_path):
    settings = load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path), "QA_TEST_RUNS": 2})
    with pytest.raises(SystemExit, match="QA_TEST_RUNS=3"):
        run_quality(
            settings,
            run_tests_fn=lambda: [],
            pipeline_parts_fn=lambda _settings: (SimpleNamespace(index_version="idx"), "kb", None),
        )
