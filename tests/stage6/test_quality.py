from __future__ import annotations

from types import SimpleNamespace

import pytest
import yaml

from assistant_api.qa_layer.matcher import QADecision
from assistant_api.quality import run_quality
from assistant_api.request_log import RequestLog
from assistant_api.settings import load_settings


def run_synthetic_quality(monkeypatch, tmp_path, passed_count):
    tests = [
        {"id": f"t{index:03d}", "type": "match", "question": f"Q{index}", "expected_id": f"qa{index}"}
        for index in range(94)
    ]
    test_file = tmp_path / "qa_tests.yaml"
    test_file.write_text(yaml.safe_dump({"tests": tests}, allow_unicode=True), encoding="utf-8")
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "QA_TESTS_FILE": str(test_file),
        }
    )
    log = RequestLog(settings)
    client = SimpleNamespace(request_log=log, _accounting=None)
    vector = SimpleNamespace(index_version="idx-quality")
    monkeypatch.setattr(
        "assistant_api.qa_layer.cli._pipeline_parts",
        lambda settings: (vector, "kb", client),
    )
    mapping = {f"Q{index}": f"qa{index}" for index in range(94)}

    class FakeRuntime:
        kb_version = "kb"

        def lookup(self, nq, **kwargs):
            number = int(nq.standalone[1:])
            if number < passed_count:
                return QADecision(decision="direct", qa_id=mapping[nq.standalone], reason="ok")
            return QADecision(decision="none", reason="not_found")

    monkeypatch.setattr("assistant_api.qa_layer.runtime.QARuntime", lambda *args: FakeRuntime())
    code = run_quality(settings)
    report = (tmp_path / "reports" / "quality_gpt-6-luna.md").read_text(encoding="utf-8")
    return code, report


def test_quality_report_accepts_94_of_94(monkeypatch, tmp_path):
    code, report = run_synthetic_quality(monkeypatch, tmp_path, 94)
    assert code == 0
    assert "Пройдено: 94 / 94" in report
    assert "Порог 87/94: пройден" in report
    assert "Среднее время запроса" in report
    assert "Средняя фактическая/расчётная стоимость" in report


def test_quality_report_rejects_86_of_94(monkeypatch, tmp_path):
    code, report = run_synthetic_quality(monkeypatch, tmp_path, 86)
    assert code == 2
    assert "Пройдено: 86 / 94" in report
    assert "Порог 87/94: не пройден" in report
    assert "Непройденные тесты" in report
