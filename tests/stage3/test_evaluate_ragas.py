from __future__ import annotations

import asyncio
import json
from copy import deepcopy
from dataclasses import asdict
from types import SimpleNamespace

import pytest
from langchain_core.outputs import Generation, LLMResult
from ragas.llms import BaseRagasLLM

from assistant_api.errors import EvaluationIncompleteError
from assistant_api.evaluate_ragas import (
    JudgeUsageCollector,
    PartialResults,
    _acceptance,
    _matches_any,
    _matches_expected_section,
    build_openai_judge,
    load_ragas_cases,
    run_evaluation,
    validate_ragas_cases,
    validated_metrics,
)
from assistant_api.indexing import kb_source_path
from assistant_api.kb import load_kb_text
from assistant_api.section_chunking import parse_canonical_sections
from assistant_api.settings import load_settings

_SETTINGS = load_settings()
KB_TEXT, KB_PATH, KB_VERSION = load_kb_text(_SETTINGS)
DATASET = load_ragas_cases(_SETTINGS.resolve_path("RAGAS_CASES_FILE"))
CASES = DATASET["cases"]
SECTIONS = [
    asdict(section)
    for section in parse_canonical_sections(
        KB_TEXT,
        source_path=kb_source_path(KB_PATH),
        heading_max_chars=_SETTINGS.HEADING_MAX_CHARS,
        section_context_prefix=_SETTINGS.SECTION_CONTEXT_PREFIX.strip(),
    )
]


def path_of(expected):
    return next(row["section_path"] for row in SECTIONS if _matches_expected_section(row, expected))


class FakePipeline:
    index_version = "idx-eval"
    kb_version = KB_VERSION
    kb_text = KB_TEXT
    index_registry = SimpleNamespace(sections=lambda index_version: SECTIONS)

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
        case = next(case for case in CASES if case["question"] == question)
        section = "9.9" if self.missing_section else path_of(case["expected_sections"][0])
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
            faithfulness=[faithfulness] * 50,
            context_precision=[precision] * 50,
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
    # До 17 фрагментов на вопрос по очереди, около 50 с на вызов: 180 с по умолчанию мало.
    assert captured["run_config"].timeout >= 17 * 50 * 2
    assert len(pipeline.calls) == 50
    assert all(call[1]["source"] == "eval" for call in pipeline.calls)
    assert all(call[1]["use_cache"] is False for call in pipeline.calls)
    assert all(call[1]["session_id"].startswith("eval:") for call in pipeline.calls)
    report = (tmp_path / "reports" / "ragas_gpt-6-luna.md").read_text(encoding="utf-8")
    assert "0.8500" in report
    assert "spec_version: `1.4.24`" in report
    assert "index_version: `idx-eval`" in report
    assert "Expected-section hits: 50/50" in report
    assert "Все факты эталона: 50/50" in report
    assert f"SHA-256 `{DATASET['sha256']}`" in report
    assert "| r01–r05 |" in report and "| r06–r50 |" in report
    assert "| Context | Section | Rank | Verdict | Reason |" in report
    assert "Контекст полезен" in report
    assert "rank=1" in report
    assert "openai-test-key" not in report
    assert "ограниченная выборка" in report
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
        validated_metrics({"faithfulness": [float("nan")] * 50, "context_precision": [0.8] * 50})
    with pytest.raises(EvaluationIncompleteError):
        validated_metrics({"faithfulness": [float("inf")] * 50, "context_precision": [0.8] * 50})
    with pytest.raises(EvaluationIncompleteError):
        validated_metrics({"faithfulness": [0.8] * 49, "context_precision": [0.8] * 50})

    code = run_fake(
        tmp_path,
        evaluate_fn=lambda **kwargs: {
            "faithfulness": [float("nan")] * 50,
            "context_precision": [0.8] * 50,
        },
    )
    assert code == 1
    assert not (tmp_path / "reports" / "ragas_gpt-6-luna.md").exists()


def test_judge_error_is_incomplete_not_a_pass(tmp_path):
    def failing_evaluate(**kwargs):
        raise RuntimeError("judge failed")

    assert run_fake(tmp_path, evaluate_fn=failing_evaluate) == 1
    assert run_fake(tmp_path) == 0
    report = tmp_path / "reports" / "ragas_gpt-6-luna.md"
    assert "judge failed" in report.read_text(encoding="utf-8")
    report.unlink()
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
        ({"missing_section": True}, "Expected-section hits: 0/50"),
        ({"missing_facts": True}, "Все факты эталона: 0/50"),
        ({"no_context": True}, "no_context: 50 (требуется 0)"),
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


class OfflineJudge(BaseRagasLLM):
    """Судья для настоящего RAGAS без сети; на вопросе ``slow`` зависает на втором фрагменте."""

    slow = None

    def generate_text(self, *args, **kwargs):
        raise AssertionError("ожидается только асинхронный вызов")

    def is_finished(self, response):
        return True

    async def agenerate_text(self, prompt, *args, **kwargs):
        text = prompt.to_string()
        if "useful in arriving" in text:
            # Входные данные стоят в конце промпта, после примеров RAGAS.
            tail = text[-3000:]
            if self.slow and self.slow in tail and "Дополнительный фрагмент" in tail:
                await asyncio.sleep(60)
            data = {"verdict": 1, "reason": "полезен, openai-test-key"}
        elif "directly inferred" in text:
            data = {"statements": [{"statement": "s", "reason": "есть в контексте", "verdict": 1}]}
        else:
            data = {"statements": ["s"]}
        return LLMResult(generations=[[Generation(text=json.dumps(data, ensure_ascii=False))]])


def partial_rows(tmp_path):
    (path,) = (tmp_path / "logs").glob("ragas_partial_*.jsonl")
    text = path.read_text(encoding="utf-8")
    return path, text, [json.loads(line) for line in text.splitlines()]


def run_offline_ragas(tmp_path, monkeypatch, slow=None):
    from ragas import evaluate

    monkeypatch.setenv("OPENAI_API_KEY", "openai-test-key")
    monkeypatch.setattr("ragas._analytics.do_not_track", lambda: True)
    judge = OfflineJudge()
    judge.slow = slow
    code = run_evaluation(
        settings_for(tmp_path),
        FakePipeline(),
        evaluate_fn=evaluate,
        judge=judge,
        judge_embeddings=object(),
        collector=JudgeUsageCollector(),
    )
    return code, *partial_rows(tmp_path)


def test_partial_scores_survive_judge_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr("assistant_api.evaluate_ragas.JUDGE_TIMEOUT_S", 5)
    code, path, text, rows = run_offline_ragas(tmp_path, monkeypatch, slow=CASES[6]["question"])
    assert code == 1
    assert not (tmp_path / "reports" / "ragas_gpt-6-luna.md").exists()
    assert [row["id"] for row in rows if row["kind"] == "answer"] == [case["id"] for case in CASES]

    scores = {(row["metric"], row["id"]): row["value"] for row in rows if row["kind"] == "score"}
    assert len(scores) == 99
    assert ("context_precision", "r07") not in scores
    assert scores["faithfulness", "r07"] == 1.0
    assert scores["context_precision", "r01"] == pytest.approx(1.0)
    (error,) = [row for row in rows if row["kind"] == "score_error"]
    assert (error["id"], error["metric"], error["steps"]) == ("r07", "context_precision", 2)
    assert "TimeoutError" in error["error"]
    # Первый вердикт прерванного вопроса тоже оплачен и сохранён.
    steps = [row for row in rows if row["kind"] == "judge_step" and row["metric"] == "context_precision"]
    assert [row["step"] for row in steps if row["id"] == "r07"] == [1]
    assert [row["step"] for row in steps if row["id"] == "r08"] == [1, 2]
    assert steps[0]["output"][0]["verdict"] == 1

    assert rows[-1]["kind"] == "finish" and rows[-1]["status"] == "incomplete"
    assert rows[-1]["scores"] == {"faithfulness": 50, "context_precision": 49}
    assert "openai-test-key" not in text
    record = json.loads((tmp_path / "reports" / "ragas_incomplete.jsonl").read_text(encoding="utf-8"))
    assert record["scores"] == rows[-1]["scores"]
    assert record["partial_file"] == f"logs/{path.name}"


def test_partial_results_do_not_change_complete_run(tmp_path, monkeypatch):
    code, _, _, rows = run_offline_ragas(tmp_path, monkeypatch)
    assert code == 0
    assert rows[-1]["status"] == "complete"
    assert rows[-1]["scores"] == {"faithfulness": 50, "context_precision": 50}
    assert "**Среднее: 1.0000**" in (tmp_path / "reports" / "ragas_gpt-6-luna.md").read_text(encoding="utf-8")
    assert not (tmp_path / "reports" / "ragas_incomplete.jsonl").exists()


def test_partial_answers_survive_judge_crash_and_are_not_reused(tmp_path):
    def failing_evaluate(**kwargs):
        raise RuntimeError("judge failed")

    assert run_fake(tmp_path, evaluate_fn=failing_evaluate) == 1
    _, _, rows = partial_rows(tmp_path)
    assert sum(row["kind"] == "answer" for row in rows) == 50
    assert rows[-1]["reason"] == "judge failed"
    pipeline = FakePipeline()
    assert run_fake(tmp_path, pipeline) == 0
    assert len(pipeline.calls) == 50
    assert len(list((tmp_path / "logs").glob("ragas_partial_*.jsonl"))) == 2


def test_unwritable_partial_file_stops_before_paid_calls(tmp_path):
    (tmp_path / "logs").write_text("не папка", encoding="utf-8")
    pipeline = FakePipeline()
    assert run_fake(tmp_path, pipeline) == 1
    assert pipeline.calls == []


def test_partial_write_failure_does_not_stop_paid_run(tmp_path, monkeypatch):
    original = PartialResults._append

    def broken(self, kind, fields):
        if kind != "start":
            raise OSError("диск заполнен")
        original(self, kind, fields)

    monkeypatch.setattr(PartialResults, "_append", broken)
    assert run_fake(tmp_path) == 0


def _drop_last(data):
    data["cases"].pop()


def _duplicate_id(data):
    data["cases"][1]["id"] = "r01"


def _draft(data):
    data["status"] = "draft"


def _other_kb(data):
    data["kb_version"] = "000000000000"


def _unknown_section(data):
    data["cases"][5]["expected_sections"] = ["9.9"]


def _fact_not_in_reference(data):
    data["cases"][5]["facts"] = ["987 мин"]


def _fact_not_in_section(data):
    data["cases"][5]["facts"] = ["987 мин"]
    data["cases"][5]["reference"] += " 987 мин."


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_drop_last, "записей 49"),
        (_duplicate_id, "повтор id"),
        (_draft, "не утверждён"),
        (_other_kb, "kb_version"),
        (_unknown_section, "нет в индексе"),
        (_fact_not_in_reference, "нет в reference"),
        (_fact_not_in_section, "нет в разделе"),
    ],
)
def test_243_invalid_dataset_stops_before_paid_calls(tmp_path, monkeypatch, change, message):
    data = deepcopy(DATASET)
    change(data)
    with pytest.raises(EvaluationIncompleteError, match=message):
        validate_ragas_cases(data, kb_version=KB_VERSION, sections=SECTIONS, kb_text=KB_TEXT)
    monkeypatch.setattr("assistant_api.evaluate_ragas.load_ragas_cases", lambda path: data)
    pipeline = FakePipeline()
    code = run_fake(
        tmp_path, pipeline, evaluate_fn=lambda **kwargs: pytest.fail("judge must not be called")
    )
    assert code == 1
    assert pipeline.calls == []


def test_243_approved_dataset_is_valid():
    cases = validate_ragas_cases(DATASET, kb_version=KB_VERSION, sections=SECTIONS, kb_text=KB_TEXT)
    assert len(cases) == 50


def test_244_title_matches_only_last_path_element():
    parent = "АЛ › 4.3.2. Ежедневное техническое обслуживание (ЕО)"
    expected = "title:4.3.2. ежедневное техническое обслуживание (ео)"
    assert _matches_expected_section({"section_path": parent}, expected)
    assert not _matches_expected_section({"section_path": parent + " › Подготовка к выезду"}, expected)
    assert _matches_expected_section({"metadata": {"section_path": "АЛ › Учёт"}}, "title:Учет")
    assert not _matches_expected_section({"section_path": parent}, "title:")
    assert _matches_any({"section_path": parent}, ["4.1.1", "4.3.2"])
    assert not _matches_any({"section_path": parent}, ["4.1.1", "4.3.3"])


def _prepared(*, sections=50, facts=50, no_context=0, base_section=5, base_fact=5):
    """Промахи сначала у r01–r05 (по base_*), остальные — с конца набора."""
    rows = [
        {
            "id": f"r{number:02d}",
            "expected_section_hits": [{}],
            "fact_results": [{"fact": "x", "present": True, "strict": True}],
            "status": "ok",
            "no_context": False,
        }
        for number in range(1, 51)
    ]

    def missed(total, base):
        in_base = 5 - base
        return list(range(in_base)) + list(range(50 - (50 - total - in_base), 50))

    for index in missed(sections, base_section):
        rows[index]["expected_section_hits"] = []
    for index in missed(facts, base_fact):
        rows[index]["fact_results"][0]["present"] = False
    for row in rows[10:10 + no_context]:
        row["status"] = "no_context"
        row["no_context"] = True
    return rows


@pytest.mark.parametrize(
    ("average", "kwargs", "accepted"),
    [
        (0.7, {"sections": 45, "facts": 43}, True),
        (0.6999, {}, False),
        (0.9, {"sections": 44}, False),
        (0.9, {"facts": 42}, False),
        (0.9, {"sections": 49, "base_section": 4}, False),
        (0.9, {"facts": 49, "base_fact": 4}, False),
        (0.9, {"no_context": 1}, False),
    ],
)
def test_245_acceptance_boundaries(average, kwargs, accepted):
    assert _acceptance(average, _prepared(**kwargs))["accepted"] is accepted


def test_245_single_nan_is_incomplete():
    values = [0.9] * 49 + [float("nan")]
    with pytest.raises(EvaluationIncompleteError):
        validated_metrics({"faithfulness": values, "context_precision": [0.9] * 50})
