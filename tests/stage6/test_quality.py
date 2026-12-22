from __future__ import annotations

from types import SimpleNamespace

from assistant_api.quality import run_quality
from assistant_api.request_log import RequestLog
from assistant_api.settings import PROJECT_ROOT, load_settings


def run_synthetic_quality(tmp_path, passed_count, failed_type="match"):
    settings = load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path)})
    log = RequestLog(settings)
    client = SimpleNamespace(request_log=log, _accounting=None)
    vector = SimpleNamespace(index_version="idx-quality")

    def fake_run():
        rows = []
        for index in range(93):
            passed = index < passed_count
            rows.append(
                {
                    "id": f"t{index:03d}",
                    "type": "match" if passed else failed_type,
                    "status": "pass" if passed else "fail",
                    "pass": passed,
                    "decision": "direct" if passed else "none",
                    "got_id": f"qa{index}" if passed else None,
                    "reason": "ok" if passed else "not_found",
                    "quality_run_id": f"run-{passed_count}",
                }
            )
        rows.append(
            {
                "id": "dg4",
                "type": "dialog",
                "status": "pass",
                "pass": True,
                "decision": "none",
                "got_id": None,
                "reason": None,
                "clarification": True,
                "quality_run_id": f"run-{passed_count}",
            }
        )
        return rows

    code = run_quality(
        settings,
        run_tests_fn=fake_run,
        pipeline_parts_fn=lambda _settings: (vector, "kb", client),
    )
    report = (tmp_path / "reports" / "quality_gpt-6-luna.md").read_text(encoding="utf-8")
    return code, report


def test_quality_report_accepts_94_of_94(tmp_path):
    code, report = run_synthetic_quality(tmp_path, 93)
    assert code == 0
    assert "Итог по худшему прогону: 94 / 94" in report
    assert "Порог 87/94 в каждом прогоне: пройден" in report
    assert "Общий итог приёмки: пройден" in report
    assert "Три прогона" in report
    assert "Устойчивость" in report


def test_quality_report_rejects_86_of_94(tmp_path):
    code, report = run_synthetic_quality(tmp_path, 85)
    assert code == 2
    assert "Итог по худшему прогону: 86 / 94" in report
    assert "Порог 87/94 в каждом прогоне: не пройден" in report
    assert "Общий итог приёмки: не пройден (пройдено меньше 87)" in report
    assert "Непройденные тесты" in report


def test_227_report_separates_threshold_and_overall_result(tmp_path):
    code, report = run_synthetic_quality(tmp_path, 92, failed_type="contrast")
    assert code == 2
    assert "Итог по худшему прогону: 93 / 94" in report
    assert "Порог 87/94 в каждом прогоне: пройден" in report
    assert "Общий итог приёмки: не пройден (ошибки contrast)" in report


def test_227_hash_checked_files_use_lf():
    rules = (PROJECT_ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "assistant_api/data/qa/*.yaml text eol=lf" in rules
    assert "assistant_api/prompts/*.txt text eol=lf" in rules
    files = [*(PROJECT_ROOT / "assistant_api/data/qa").glob("*.yaml"), *(PROJECT_ROOT / "assistant_api/prompts").glob("*.txt")]
    assert files
    assert [path.name for path in files if b"\r\n" in path.read_bytes()] == []
