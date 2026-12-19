from __future__ import annotations

from types import SimpleNamespace

import pytest

from assistant_api.errors import EvaluationIncompleteError
from assistant_api.evaluate_ragas import (
    EVALUATION_CASES,
    JudgeUsageCollector,
    build_openai_judge,
    run_evaluation,
    validated_metrics,
)
from assistant_api.settings import load_settings


class FakePipeline:
    index_version = "idx-eval"

    def __init__(self, error_code=None):
        self.request_log = None
        self.memory = SimpleNamespace(reset=lambda: None)
        self.error_code = error_code
        self.calls = []

    def query(self, question, **kwargs):
        self.calls.append((question, kwargs))
        if self.error_code:
            return {
                "error_code": self.error_code,
                "request_uuid": "12345678-abcd",
                "answer": "Сервис временно недоступен",
            }
        return {
            "answer": "Ответ TRAG",
            "context_docs": [{"text": "Фрагмент руководства"}],
        }


def settings_for(tmp_path):
    return load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path)})


def test_ragas_receives_explicit_judge_and_embeddings_and_report_is_written(tmp_path):
    pipeline = FakePipeline()
    captured = {}

    def fake_evaluate(**kwargs):
        captured.update(kwargs)
        return {"faithfulness": [0.9] * 5, "context_precision": [0.8] * 5}

    judge, embeddings = object(), object()
    code = run_evaluation(
        settings_for(tmp_path),
        pipeline,
        evaluate_fn=fake_evaluate,
        judge=judge,
        judge_embeddings=embeddings,
        collector=JudgeUsageCollector(),
    )
    assert code == 0
    assert captured["llm"] is judge
    assert captured["embeddings"] is embeddings
    assert captured["raise_exceptions"] is False
    assert len(pipeline.calls) == 5
    assert all(call[1]["source"] == "eval" for call in pipeline.calls)
    assert all(call[1]["use_cache"] is False for call in pipeline.calls)
    report = (tmp_path / "reports" / "ragas_gpt-6-luna.md").read_text(encoding="utf-8")
    assert "0.8500" in report
    assert "малая выборка" in report


def test_nan_or_missing_metric_means_incomplete(tmp_path):
    with pytest.raises(EvaluationIncompleteError):
        validated_metrics({"faithfulness": [float("nan")] * 5, "context_precision": [0.8] * 5})
    with pytest.raises(EvaluationIncompleteError):
        validated_metrics({"faithfulness": [0.8] * 4, "context_precision": [0.8] * 5})

    called = []
    code = run_evaluation(
        settings_for(tmp_path),
        FakePipeline(),
        evaluate_fn=lambda **kwargs: {"faithfulness": [float("nan")] * 5, "context_precision": [0.8] * 5},
        judge=object(),
        judge_embeddings=object(),
    )
    assert code == 1


def test_budget_error_stops_eval_before_judge(tmp_path):
    pipeline = FakePipeline(error_code="TRAG-101")
    code = run_evaluation(
        settings_for(tmp_path),
        pipeline,
        evaluate_fn=lambda **kwargs: pytest.fail("judge must not be called"),
        judge=object(),
        judge_embeddings=object(),
    )
    assert code == 1
    assert len(pipeline.calls) == 1


def test_below_threshold_is_not_accepted(tmp_path):
    code = run_evaluation(
        settings_for(tmp_path),
        FakePipeline(),
        evaluate_fn=lambda **kwargs: {"faithfulness": [0.5] * 5, "context_precision": [0.4] * 5},
        judge=object(),
        judge_embeddings=object(),
    )
    assert code == 2
    report = (tmp_path / "reports" / "ragas_gpt-6-luna.md").read_text(encoding="utf-8")
    assert "не пройден" in report


def test_openai_key_and_judge_model_are_used_only_by_builder(monkeypatch):
    settings = load_settings()
    captured = {}

    class FakeChat:
        def __init__(self, **kwargs):
            captured["chat"] = kwargs

    class FakeEmbeddings:
        def __init__(self, **kwargs):
            captured["embeddings"] = kwargs

    monkeypatch.setattr("assistant_api.evaluate_ragas.ChatOpenAI", FakeChat)
    monkeypatch.setattr("assistant_api.evaluate_ragas.OpenAIEmbeddings", FakeEmbeddings)
    monkeypatch.setattr(
        "assistant_api.evaluate_ragas.LangchainLLMWrapper",
        lambda value, **kwargs: ("judge", value, kwargs),
    )
    monkeypatch.setattr("assistant_api.evaluate_ragas.LangchainEmbeddingsWrapper", lambda value: ("embeddings", value))
    judge, embeddings, _ = build_openai_judge("openai-test-key", settings)
    assert captured["chat"]["api_key"] == "openai-test-key"
    assert captured["chat"]["model"] == settings.RAGAS_JUDGE_MODEL
    assert captured["chat"]["temperature"] == 1
    assert captured["embeddings"]["api_key"] == "openai-test-key"
    assert judge[0] == "judge"
    assert judge[2]["bypass_temperature"] is True
    assert embeddings[0] == "embeddings"
