from __future__ import annotations

from types import SimpleNamespace

import pytest

from assistant_api.errors import EvaluationIncompleteError
from assistant_api.evaluate_ragas import (
    EVALUATION_CASES,
    JudgeUsageCollector,
    _matches_expected_section,
    build_openai_judge,
    run_evaluation,
    validated_metrics,
)
from assistant_api.settings import load_settings


class FakePipeline:
    index_version = "idx-eval"

    def __init__(
        self,
        error_code=None,
        *,
        missing_section=False,
        missing_facts=False,
        no_context=False,
    ):
        self.request_log = None
        self.memory = SimpleNamespace(reset=lambda: None)
        self.error_code = error_code
        self.missing_section = missing_section
        self.missing_facts = missing_facts
        self.no_context = no_context
        self.calls = []

    def query(self, question, **kwargs):
        self.calls.append((question, kwargs))
        if self.error_code:
            return {
                "error_code": self.error_code,
                "request_uuid": "12345678-abcd",
                "answer": "Сервис временно недоступен",
            }
        case = next(case for case in EVALUATION_CASES if case["question"] == question)
        section = "9.9" if self.missing_section else case["expected_section_prefix"]
        answer = "Ответ без эталонных фактов" if self.missing_facts else case["reference"]
        return {
            "answer": answer,
            "status": "no_context" if self.no_context else "ok",
            "context_docs": [
                {
                    "text": case["reference"],
                    "section_id": section,
                    "rank": 1,
                    "metadata": {"section_path": section},
                },
                {
                    "text": "Дополнительный фрагмент",
                    "section_id": "9.9",
                    "rank": 2,
                    "metadata": {"section_path": "9.9"},
                },
            ],
        }


class FakeEvaluationResult(dict):
    """Финитные метрики и сырой RAGAS trace без каких-либо обращений к API."""

    def __init__(
        self,
        contexts_by_case,
        *,
        faithfulness=0.9,
        precision=0.8,
        include_traces=True,
        reason="Контекст полезен для эталонного ответа",
    ):
        super().__init__(
            faithfulness=[faithfulness] * 5,
            context_precision=[precision] * 5,
        )
        traces = {}
        if include_traces:
            for case_index, contexts in enumerate(contexts_by_case):
                prompt_ids = []
                for context_index, context in enumerate(contexts):
                    prompt_id = f"prompt-{case_index}-{context_index}"
                    prompt_ids.append(prompt_id)
                    traces[prompt_id] = SimpleNamespace(
                        name="context_precision",
                        inputs={"data": {"context": context}},
                        outputs={
                            "output": [
                                {"verdict": 1, "reason": reason},
                            ]
                        },
                        children=[],
                        metadata={},
                    )
                metric_id = f"metric-{case_index}"
                traces[metric_id] = SimpleNamespace(
                    name="context_precision",
                    inputs={},
                    outputs={},
                    children=prompt_ids,
                    metadata={},
                )
                row_id = f"row-{case_index}"
                traces[row_id] = SimpleNamespace(
                    name=f"row {case_index}",
                    inputs={},
                    outputs={},
                    children=[metric_id],
                    metadata={"row_index": case_index},
                )
        self.ragas_traces = traces


def fake_evaluate(**kwargs):
    return FakeEvaluationResult(kwargs["dataset"]["contexts"])


def settings_for(tmp_path):
    return load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path)})


def run_fake(tmp_path, pipeline=None, evaluate_fn=fake_evaluate):
    return run_evaluation(
        settings_for(tmp_path),
        pipeline or FakePipeline(),
        evaluate_fn=evaluate_fn,
        judge=object(),
        judge_embeddings=object(),
        collector=JudgeUsageCollector(),
    )


def test_ragas_receives_explicit_judge_and_embeddings_and_complete_report(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test-key")
    pipeline = FakePipeline()
    captured = {}

    def capturing_evaluate(**kwargs):
        captured.update(kwargs)
        return FakeEvaluationResult(
            kwargs["dataset"]["contexts"],
            reason="Контекст полезен; openai-test-key не должно попасть в отчёт",
        )

    judge, embeddings = object(), object()
    code = run_evaluation(
        settings_for(tmp_path),
        pipeline,
        evaluate_fn=capturing_evaluate,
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
    assert all(call[1]["session_id"].startswith("eval:") for call in pipeline.calls)
    report = (tmp_path / "reports" / "ragas_gpt-6-luna.md").read_text(encoding="utf-8")
    assert "0.8500" in report
    assert "spec_version: `1.4.11`" in report
    assert "index_version: `idx-eval`" in report
    assert "Expected-section hits: 5/5" in report
    assert "Все факты эталона: 5/5" in report
    assert "Набор: `EVALUATION_CASES`" in report
    assert "| Context | Section | Rank | Verdict | Reason |" in report
    assert "Контекст полезен" in report
    assert "rank=1" in report
    assert "openai-test-key" not in report
    assert "малая выборка" in report
    assert "не является независимой" in report


REAL_SECTION_PATH = (
    "Автолифт АЛ 3У-М6 › 4. Техническое обслуживание › "
    "4.3. Виды и периодичность технического обслуживания › "
    "4.3.1. Перечень видов технического обслуживания"
)


def test_expected_section_matches_real_index_path_with_trailing_period():
    document = {
        "section_id": "fcd9c0f74368",
        "metadata": {"section_path": REAL_SECTION_PATH},
    }
    assert _matches_expected_section(document, "4.3.1")
    assert not _matches_expected_section(document, "4.3.2")
    neighbor = {
        "section_id": "aaaaaaaaaaaa",
        "metadata": {
            "section_path": "Автолифт АЛ 3У-М6 › 4. Техническое обслуживание › 4.3.10. Соседний раздел"
        },
    }
    assert not _matches_expected_section(neighbor, "4.3.1")


def test_nan_infinite_or_missing_metric_means_incomplete(tmp_path):
    with pytest.raises(EvaluationIncompleteError):
        validated_metrics({"faithfulness": [float("nan")] * 5, "context_precision": [0.8] * 5})
    with pytest.raises(EvaluationIncompleteError):
        validated_metrics({"faithfulness": [float("inf")] * 5, "context_precision": [0.8] * 5})
    with pytest.raises(EvaluationIncompleteError):
        validated_metrics({"faithfulness": [0.8] * 4, "context_precision": [0.8] * 5})

    code = run_fake(
        tmp_path,
        evaluate_fn=lambda **kwargs: {
            "faithfulness": [float("nan")] * 5,
            "context_precision": [0.8] * 5,
        },
    )
    assert code == 1
    assert not (tmp_path / "reports" / "ragas_gpt-6-luna.md").exists()


def test_judge_error_is_incomplete_not_a_pass(tmp_path):
    def failing_evaluate(**kwargs):
        raise RuntimeError("judge failed")

    assert run_fake(tmp_path, evaluate_fn=failing_evaluate) == 1
    assert not (tmp_path / "reports" / "ragas_gpt-6-luna.md").exists()


def test_missing_per_context_verdicts_are_incomplete_not_a_pass(tmp_path):
    code = run_fake(
        tmp_path,
        evaluate_fn=lambda **kwargs: FakeEvaluationResult(
            kwargs["dataset"]["contexts"], include_traces=False
        ),
    )
    assert code == 1
    assert not (tmp_path / "reports" / "ragas_gpt-6-luna.md").exists()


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
    code = run_fake(
        tmp_path,
        evaluate_fn=lambda **kwargs: FakeEvaluationResult(
            kwargs["dataset"]["contexts"], faithfulness=0.5, precision=0.4
        ),
    )
    assert code == 2
    report = (tmp_path / "reports" / "ragas_gpt-6-luna.md").read_text(encoding="utf-8")
    assert "Итог приёмки: не пройден" in report
    assert "Context Precision < 0,5" in report


@pytest.mark.parametrize(
    ("pipeline_kwargs", "expected_text"),
    [
        ({"missing_section": True}, "Expected-section hits: 0/5"),
        ({"missing_facts": True}, "Все факты эталона: 0/5"),
        ({"no_context": True}, "no_context: 5 (требуется 0)"),
    ],
)
def test_additional_criteria_are_acceptance_gates(tmp_path, pipeline_kwargs, expected_text):
    code = run_fake(tmp_path, pipeline=FakePipeline(**pipeline_kwargs))
    assert code == 2
    report = (tmp_path / "reports" / "ragas_gpt-6-luna.md").read_text(encoding="utf-8")
    assert expected_text in report
    assert "Итог приёмки: не пройден" in report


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
    assert captured["chat"]["temperature"] != 0.01
    assert captured["embeddings"]["api_key"] == "openai-test-key"
    assert judge[0] == "judge"
    assert judge[2]["bypass_temperature"] is True
    assert embeddings[0] == "embeddings"
