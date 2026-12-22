"""Локальная оценка TRAG через RAGAS; единственный прямой контур OpenAI."""

from __future__ import annotations

import logging
import math
import os
import re
import sqlite3
import sys
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

import ragas
from datasets import Dataset
from langchain_core.callbacks import BaseCallbackHandler
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from ragas import evaluate
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import LangchainLLMWrapper
from ragas.metrics import context_precision, faithfulness

from assistant_api.errors import EvaluationIncompleteError
from assistant_api.llm_client import mask_sensitive
from assistant_api.logging_setup import configure_logging
from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
from assistant_api.qa_layer.facts import fact_found
from assistant_api.qa_layer.loader import fact_norm
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import load_settings

logger = logging.getLogger(__name__)

SPEC_VERSION = "1.4.11"
METRIC_NAMES = ("faithfulness", "context_precision")


def _output(*args, **kwargs):
    message = " ".join(str(arg) for arg in args)
    if kwargs.get("file") is sys.stderr:
        logger.error("%s", message)
    else:
        logger.info("%s", message)


EVALUATION_CASES = [
    {
        "question": "Какие виды технического обслуживания предусмотрены для автолифта АЛ 3У-М6?",
        "reference": "Предусмотрены ежедневное техническое обслуживание (ЕО), техническое обслуживание № 1 (ТО-1) и сезонное техническое обслуживание (СО).",
        "expected_section_prefix": "4.3.1",
        "facts": [
            "ежедневное техническое обслуживание",
            "техническое обслуживание № 1",
            "сезонное техническое обслуживание",
        ],
    },
    {
        "question": "Как часто проводится ТО-1 автолифта АЛ 3У-М6?",
        "reference": "ТО-1 проводится через 2 месяца работы или через 250 ч работы гидросистемы.",
        "expected_section_prefix": "4.3.3",
        "facts": ["2 месяца", "250 ч"],
    },
    {
        "question": "Какова трудоемкость ЕО автолифта АЛ 3У-М6 зимой?",
        "reference": "Зимой трудоемкость ЕО — 50 мин, в остальное время — 25 мин.",
        "expected_section_prefix": "4.3.2",
        "facts": ["50 мин", "25 мин"],
    },
    {
        "question": "Сколько Магос Унидем нужно на 10 л воды для мойки?",
        "reference": "Моющий раствор: 50 мл Магос Унидем на 10 л теплой воды.",
        "expected_section_prefix": "4.3.2",
        "facts": ["50 мл", "10 л"],
    },
    {
        "question": "Когда проводится сезонное техническое обслуживание (СО)?",
        "reference": "СО проводится два раза в год, весной и осенью.",
        "expected_section_prefix": "4.3.4",
        "facts": ["два раза в год", "весной и осенью"],
    },
]


class JudgeUsageCollector(BaseCallbackHandler):
    """Считает только usage судьи; вопросы, ответы и фрагменты не сохраняет."""

    def __init__(self):
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.cost_usd = None

    def on_llm_end(self, response, **kwargs):
        self.calls += 1
        llm_output = response.llm_output or {}
        usage = llm_output.get("token_usage") or {}
        self.prompt_tokens += int(usage.get("prompt_tokens") or 0)
        self.completion_tokens += int(usage.get("completion_tokens") or 0)
        cost = usage.get("total_cost", usage.get("cost", llm_output.get("cost")))
        if cost is not None:
            self.cost_usd = (self.cost_usd or 0.0) + float(cost)


def build_openai_judge(api_key: str, settings):
    """Создаёт явных судью и embeddings; рабочий пакет этот модуль не импортирует."""
    collector = JudgeUsageCollector()
    chat = ChatOpenAI(
        model=settings.RAGAS_JUDGE_MODEL,
        api_key=api_key,
        temperature=1,
        callbacks=[collector],
    )
    embeddings = OpenAIEmbeddings(
        model="text-embedding-3-small",
        api_key=api_key,
    )
    return LangchainLLMWrapper(chat, bypass_temperature=True), LangchainEmbeddingsWrapper(embeddings), collector


def _matches_expected_section(document: Mapping[str, Any], prefix: str) -> bool:
    metadata = document.get("metadata") or {}
    values = (
        document.get("section_id"),
        document.get("section_path"),
        metadata.get("section_id"),
        metadata.get("section_path"),
    )
    # Заголовок в индексе имеет вид «4.3.1. Перечень…»: точка после номера
    # входит в путь. 4.3.1 не должен совпасть с 4.3.10 или 4.3.1.2.
    pattern = re.compile(rf"(?<![\d.]){re.escape(prefix)}(?!\d)(?!\.\d)")
    return any(pattern.search(str(value or "")) for value in values)


def _prepare_case(case: Mapping[str, Any], result: Mapping[str, Any]) -> dict[str, Any]:
    documents = list(result.get("context_docs") or [])
    contexts = [str(document.get("text") or "") for document in documents]
    if not documents or any(not text for text in contexts):
        raise EvaluationIncompleteError("Нет retrieval-контекста; прогон не завершён")

    answer = str(result.get("answer") or "")
    if not answer:
        raise EvaluationIncompleteError("Пустой ответ TRAG; прогон не завершён")
    fact_results = [
        {"fact": fact, "present": fact_found(str(fact), answer), "strict": fact_norm(fact) in fact_norm(answer)}
        for fact in case["facts"]
    ]
    section_hits = [
        {
            "context_index": index,
            "section_id": str(document.get("section_id") or ""),
            "rank": document.get("rank"),
        }
        for index, document in enumerate(documents, 1)
        if _matches_expected_section(document, case["expected_section_prefix"])
    ]
    return {
        **case,
        "answer": answer,
        "documents": documents,
        "contexts": contexts,
        "fact_results": fact_results,
        "expected_section_hits": section_hits,
        "no_context": bool(
            result.get("no_context") or result.get("status") == "no_context"
        ),
    }


def prepare_dataset(pipeline: RAGPipeline, run_id: str) -> tuple[Dataset, list[dict[str, Any]]]:
    prepared_cases = []
    for case in EVALUATION_CASES:
        pipeline.memory.reset()
        result = pipeline.query(
            case["question"],
            use_cache=False,
            source="eval",
            session_id=f"eval:{run_id}",
        )
        if result.get("error_code"):
            raise EvaluationIncompleteError(
                f"Прогон остановлен: {result['error_code']}",
                request_uuid=result.get("request_uuid"),
            )
        prepared_cases.append(_prepare_case(case, result))
    dataset = Dataset.from_dict(
        {
            "question": [case["question"] for case in prepared_cases],
            "answer": [case["answer"] for case in prepared_cases],
            "contexts": [case["contexts"] for case in prepared_cases],
            "ground_truth": [case["reference"] for case in prepared_cases],
        }
    )
    return dataset, prepared_cases


def validated_metrics(result: Any) -> tuple[list[float], list[float]]:
    values = []
    for name in METRIC_NAMES:
        try:
            series = [float(value) for value in result[name]]
        except (KeyError, TypeError, ValueError) as exc:
            raise EvaluationIncompleteError(f"Метрика {name} недоступна") from exc
        if len(series) != len(EVALUATION_CASES) or any(not math.isfinite(value) for value in series):
            raise EvaluationIncompleteError(
                f"Метрика {name} содержит NaN/пропуск; прогон не завершён"
            )
        values.append(series)
    return values[0], values[1]


def _trace_field(value: Any, name: str, default=None):
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _model_dict(value: Any) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    if hasattr(value, "model_dump"):
        return value.model_dump()
    raise EvaluationIncompleteError("RAGAS вернул verdict/reason в неизвестном формате")


def extract_context_verdicts(
    result: Any, prepared_cases: list[dict[str, Any]]
) -> list[list[dict[str, Any]]]:
    """Извлекает все prompt traces, включая одноимённые, которые теряет result.traces."""
    traces = getattr(result, "ragas_traces", None)
    if not isinstance(traces, Mapping) or not traces:
        raise EvaluationIncompleteError("RAGAS не сохранил per-context verdict/reason")

    rows = {}
    for trace in traces.values():
        metadata = _trace_field(trace, "metadata", {}) or {}
        row_index = _trace_field(metadata, "row_index")
        if row_index is not None:
            rows[int(row_index)] = trace

    all_verdicts = []
    for case_index, case in enumerate(prepared_cases):
        row = rows.get(case_index)
        if row is None:
            raise EvaluationIncompleteError(
                f"RAGAS не сохранил trace вопроса {case_index + 1}"
            )
        metric = next(
            (
                traces[child_id]
                for child_id in _trace_field(row, "children", [])
                if _trace_field(traces[child_id], "name") == "context_precision"
            ),
            None,
        )
        if metric is None:
            raise EvaluationIncompleteError(
                f"RAGAS не сохранил Context Precision trace вопроса {case_index + 1}"
            )
        prompts = [
            traces[child_id]
            for child_id in _trace_field(metric, "children", [])
            if _trace_field(traces[child_id], "name") in {"context_precision", "context_precision_prompt"}
        ]
        if len(prompts) != len(case["contexts"]):
            child_names = [
                str(_trace_field(traces[child_id], "name"))
                for child_id in _trace_field(metric, "children", [])
            ]
            raise EvaluationIncompleteError(
                "Verdict/reason сохранены не для всех контекстов вопроса "
                f"{case_index + 1}: контекстов {len(case['contexts'])}, "
                f"prompt-trace {len(prompts)}, дети {child_names}"
            )

        case_verdicts = []
        for context_index, (prompt, expected_context) in enumerate(
            zip(prompts, case["contexts"]), 1
        ):
            inputs = _trace_field(prompt, "inputs", {}) or {}
            data = _trace_field(inputs, "data", {}) or {}
            traced_context = _trace_field(data, "context")
            if traced_context is not None and str(traced_context) != expected_context:
                raise EvaluationIncompleteError(
                    f"Порядок verdict/reason не совпал с контекстами вопроса {case_index + 1}"
                )
            outputs = _trace_field(prompt, "outputs", {}) or {}
            raw_output = _trace_field(outputs, "output")
            output_items = raw_output if isinstance(raw_output, list) else [raw_output]
            if len(output_items) != 1 or output_items[0] is None:
                raise EvaluationIncompleteError(
                    f"Нет единственного verdict/reason для контекста {context_index} вопроса {case_index + 1}"
                )
            output = _model_dict(output_items[0])
            verdict = output.get("verdict")
            reason = str(output.get("reason") or "").strip()
            if verdict not in (0, 1, False, True) or not reason:
                raise EvaluationIncompleteError(
                    f"Некорректный verdict/reason для контекста {context_index} вопроса {case_index + 1}"
                )
            case_verdicts.append({"verdict": int(verdict), "reason": reason})
        all_verdicts.append(case_verdicts)
    return all_verdicts


def _acceptance(prepared_cases: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "section_cases": sum(
            bool(case["expected_section_hits"]) for case in prepared_cases
        ),
        "fact_cases": sum(
            all(fact["present"] for fact in case["fact_results"])
            for case in prepared_cases
        ),
        "no_context_cases": sum(case["no_context"] for case in prepared_cases),
    }


def _trag_eval_cost(pipeline, run_id: str) -> float | None:
    if pipeline.request_log is None:
        return None
    with sqlite3.connect(pipeline.request_log.db_path) as conn:
        return conn.execute(
            """
            SELECT SUM(c.cost_rub) FROM llm_calls c
            JOIN requests r ON r.id=c.request_log_id
            WHERE r.source='eval' AND r.session_id=?
            """,
            (f"eval:{run_id}",),
        ).fetchone()[0]


def _md(value: Any) -> str:
    secrets = [os.getenv("OPENAI_API_KEY")]
    text = mask_sensitive(str(value), secrets)
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", "<br>")


def write_report(
    settings,
    pipeline,
    run_id: str,
    faithfulness_values,
    precision_values,
    collector: JudgeUsageCollector | None,
    prepared_cases: list[dict[str, Any]],
    context_verdicts: list[list[dict[str, Any]]],
) -> Path:
    avg_f = sum(faithfulness_values) / len(faithfulness_values)
    avg_p = sum(precision_values) / len(precision_values)
    avg = (avg_f + avg_p) / 2
    acceptance = _acceptance(prepared_cases)
    case_count = len(prepared_cases)
    accepted = (
        avg >= 0.7
        and acceptance["section_cases"] == case_count
        and acceptance["fact_cases"] == case_count
        and acceptance["no_context_cases"] == 0
    )
    lines = [
        "# Оценка RAGAS TRAG — gpt-6-luna",
        "",
        f"spec_version: `{SPEC_VERSION}`",
        f"Дата UTC: {datetime.now(timezone.utc).isoformat()}",
        "Рабочая модель: `openai/gpt-6-luna`, reasoning_effort=`none`",
        f"Модель-судья OpenAI: `{settings.RAGAS_JUDGE_MODEL}`",
        f"Версия RAGAS: `{ragas.__version__}`",
        f"index_version: `{pipeline.index_version}`",
        f"Запуск eval: `{run_id}`",
        "memory_isolation=per_item",
        "Набор: `EVALUATION_CASES` в `assistant_api/evaluate_ragas.py` (5 эталонных вопросов по исходнику ТО).",
        "",
        f"**Faithfulness: {avg_f:.4f}**  ",
        f"**Context Precision: {avg_p:.4f}**  ",
        f"**Среднее: {avg:.4f}**  ",
        f"**Порог среднего 0,7: {'пройден' if avg >= 0.7 else 'не пройден'}**  ",
        f"**Expected-section hits: {acceptance['section_cases']}/{case_count} (требуется {case_count}/{case_count})**  ",
        f"**Все факты эталона: {acceptance['fact_cases']}/{case_count} вопросов**  ",
        f"**no_context: {acceptance['no_context_cases']} (требуется 0)**  ",
        f"**Итог приёмки: {'пройден' if accepted else 'не пройден'}**",
        "",
        "| # | Вопрос | Faithfulness | Context Precision | Expected-section hits | Факты | no_context | Причина/диагностика |",
        "|---|---|---:|---:|---:|---|---|---|",
    ]
    for index, (case, faith, precision) in enumerate(
        zip(prepared_cases, faithfulness_values, precision_values), 1
    ):
        notes = []
        if faith < 0.5:
            notes.append("Faithfulness < 0,5: проверить необоснованные утверждения ответа")
        if precision < 0.5:
            notes.append("Context Precision < 0,5: см. verdict/reason по нерелевантным контекстам ниже")
        if not case["expected_section_hits"]:
            notes.append("ожидаемый раздел отсутствует в финальном контексте")
        missing_facts = [fact["fact"] for fact in case["fact_results"] if not fact["present"]]
        if missing_facts:
            notes.append("отсутствуют факты: " + ", ".join(missing_facts))
        if case["no_context"]:
            notes.append("no_context при наличии эталонного ответа")
        facts_summary = ", ".join(
            f"{fact['fact']}={'да' if fact['present'] else 'нет'}"
            for fact in case["fact_results"]
        )
        lines.append(
            f"| {index} | {_md(case['question'])} | {faith:.4f} | {precision:.4f} | "
            f"{len(case['expected_section_hits'])} | {_md(facts_summary)} | "
            f"{'да' if case['no_context'] else 'нет'} | {_md('; '.join(notes))} |"
        )

    lines.extend(["", "## Expected-section hits, факты и verdict/reason", ""])
    for index, (case, verdicts) in enumerate(zip(prepared_cases, context_verdicts), 1):
        lines.extend(
            [
                f"### Вопрос {index}",
                "",
                f"Ожидаемый префикс раздела: `{case['expected_section_prefix']}`  ",
            ]
        )
        if case["expected_section_hits"]:
            for hit in case["expected_section_hits"]:
                lines.append(
                    f"Попадание: context=#{hit['context_index']}, section=`{_md(hit['section_id'])}`, "
                    f"rank={_md(hit['rank'] if hit['rank'] is not None else 'недоступен')}  "
                )
        else:
            lines.append("Попаданий ожидаемого раздела в финальный контекст нет.  ")
        lines.extend(
            [
                "Факты: "
                + "; ".join(
                    f"`{_md(fact['fact'])}` — {'есть' if fact['present'] else 'отсутствует'}"
                    for fact in case["fact_results"]
                ),
                "",
                "| Context | Section | Rank | Verdict | Reason |",
                "|---:|---|---:|---:|---|",
            ]
        )
        for context_index, (document, verdict) in enumerate(
            zip(case["documents"], verdicts), 1
        ):
            lines.append(
                f"| {context_index} | {_md(document.get('section_id') or '')} | "
                f"{_md(document.get('rank') if document.get('rank') is not None else 'недоступен')} | "
                f"{verdict['verdict']} | {_md(verdict['reason'])} |"
            )
        lines.append("")

    cost = _trag_eval_cost(pipeline, run_id)
    judge_cost = (
        f"{collector.cost_usd:.6f} USD"
        if collector and collector.cost_usd is not None
        else "недоступна по полученному usage"
    )
    lines.extend(
        [
            "## Расходы и usage",
            "",
            f"Стоимость ответов TRAG через ProxyAPI: {cost if cost is not None else 'недоступно'} ₽",
            f"Вызовов судьи: {collector.calls if collector else 'не измерено'}",
            f"Токены судьи prompt/completion: {collector.prompt_tokens}/{collector.completion_tokens}" if collector else "Usage судьи недоступен",
            f"Стоимость судьи OpenAI: {judge_cost}.",
            "Стоимость судьи OpenAI в spend_ledger и местные лимиты не входит.",
            "",
            "## Ограничения",
            "",
            "5 вопросов — малая выборка. Порог 0,7 — учебный критерий, не доказательство production-качества.",
            "При совпадении модели-судьи и рабочей модели оценка не является независимой.",
            "Расширение набора и независимый судья требуют отдельного решения владельца.",
            "",
        ]
    )
    path = settings.data_dir() / "reports" / "ragas_gpt-6-luna.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run_evaluation(
    settings,
    pipeline: RAGPipeline,
    *,
    evaluate_fn=evaluate,
    judge=None,
    judge_embeddings=None,
    collector=None,
) -> int:
    run_id = str(uuid.uuid4())
    try:
        dataset, prepared_cases = prepare_dataset(pipeline, run_id)
        if judge is None or judge_embeddings is None:
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise EvaluationIncompleteError("OPENAI_API_KEY не установлен")
            judge, judge_embeddings, collector = build_openai_judge(api_key, settings)
        result = evaluate_fn(
            dataset=dataset,
            metrics=[faithfulness, context_precision],
            llm=judge,
            embeddings=judge_embeddings,
            raise_exceptions=False,
        )
        faithfulness_values, precision_values = validated_metrics(result)
        context_verdicts = extract_context_verdicts(result, prepared_cases)
        report = write_report(
            settings,
            pipeline,
            run_id,
            faithfulness_values,
            precision_values,
            collector,
            prepared_cases,
            context_verdicts,
        )
        average = (sum(faithfulness_values) + sum(precision_values)) / (2 * len(EVALUATION_CASES))
        acceptance = _acceptance(prepared_cases)
        accepted = (
            average >= 0.7
            and acceptance["section_cases"] == len(EVALUATION_CASES)
            and acceptance["fact_cases"] == len(EVALUATION_CASES)
            and acceptance["no_context_cases"] == 0
        )
        _output(f"Отчёт RAGAS: {report}; среднее={average:.4f}")
        return 0 if accepted else 2
    except Exception as exc:
        secrets = [os.getenv("OPENAI_API_KEY")]
        _output(mask_sensitive(f"Прогон RAGAS не завершён: {exc}", secrets), file=sys.stderr)
        return 1


def evaluate_rag_system() -> int:
    from assistant_api.normalization.canonicalizer import require_morph

    require_morph()
    if not os.getenv("OPENAI_API_KEY"):
        _output("OPENAI_API_KEY не установлен", file=sys.stderr)
        return 1
    settings = load_settings().with_overrides(
        {"QA_LAYER_ENABLED": False, "QA_MODE": "off"}
    )
    try:
        with ProcessLock(settings.data_dir(), "eval"):
            configure_logging(settings)
            pipeline = RAGPipeline(settings=settings)
            return run_evaluation(settings, pipeline)
    except DataDirectoryLocked as exc:
        _output(str(exc), file=sys.stderr)
        return 75
    except Exception as exc:
        _output(mask_sensitive(f"Инициализация оценки не удалась: {exc}", [os.getenv("OPENAI_API_KEY")]), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(evaluate_rag_system())
