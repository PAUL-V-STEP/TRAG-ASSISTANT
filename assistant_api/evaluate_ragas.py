"""Локальная оценка TRAG через RAGAS; единственный прямой контур OpenAI."""

from __future__ import annotations

import math
import logging
import os
import sqlite3
import sys
import uuid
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
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import load_settings

logger = logging.getLogger(__name__)


def _output(*args, **kwargs):
    message = " ".join(str(arg) for arg in args)
    if kwargs.get("file") is sys.stderr:
        logger.error("%s", message)
    else:
        logger.info("%s", message)


EVALUATION_CASES = [
    (
        "Какие виды технического обслуживания предусмотрены для автолифта АЛ 3У-М6?",
        "Предусмотрены ежедневное техническое обслуживание (ЕО), техническое обслуживание № 1 (ТО-1) и сезонное техническое обслуживание (СО).",
    ),
    (
        "Как часто проводится ТО-1 автолифта АЛ 3У-М6?",
        "ТО-1 проводится через 2 месяца работы или через 250 ч работы гидросистемы.",
    ),
    (
        "Какова трудоемкость ЕО автолифта АЛ 3У-М6 зимой?",
        "Зимой трудоемкость ЕО — 50 мин, в остальное время — 25 мин.",
    ),
    (
        "Сколько Магос Унидем нужно на 10 л воды для мойки?",
        "Моющий раствор: 50 мл Магос Унидем на 10 л теплой воды.",
    ),
    (
        "Когда проводится сезонное техническое обслуживание (СО)?",
        "СО проводится два раза в год, весной и осенью.",
    ),
]


class JudgeUsageCollector(BaseCallbackHandler):
    """Считает только usage судьи; вопросы, ответы и фрагменты не сохраняет."""

    def __init__(self):
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def on_llm_end(self, response, **kwargs):
        self.calls += 1
        usage = (response.llm_output or {}).get("token_usage") or {}
        self.prompt_tokens += int(usage.get("prompt_tokens") or 0)
        self.completion_tokens += int(usage.get("completion_tokens") or 0)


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


def prepare_dataset(pipeline: RAGPipeline, run_id: str) -> Dataset:
    questions, answers, contexts, references = [], [], [], []
    for question, reference in EVALUATION_CASES:
        pipeline.memory.reset()
        result = pipeline.query(
            question,
            use_cache=False,
            source="eval",
            session_id=f"eval:{run_id}",
        )
        if result.get("error_code"):
            raise EvaluationIncompleteError(
                f"Прогон остановлен: {result['error_code']}",
                request_uuid=result.get("request_uuid"),
            )
        docs = result.get("context_docs") or []
        texts = [doc.get("text", "") for doc in docs if doc.get("text")]
        if not texts:
            raise EvaluationIncompleteError("Нет retrieval-контекста; прогон не завершён")
        questions.append(question)
        answers.append(result["answer"])
        contexts.append(texts)
        references.append(reference)
    return Dataset.from_dict(
        {
            "question": questions,
            "answer": answers,
            "contexts": contexts,
            "ground_truth": references,
        }
    )


def validated_metrics(result: Any) -> tuple[list[float], list[float]]:
    values = []
    for name in ("faithfulness", "context_precision"):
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


def write_report(
    settings,
    pipeline,
    run_id: str,
    faithfulness_values,
    precision_values,
    collector: JudgeUsageCollector | None,
) -> Path:
    avg_f = sum(faithfulness_values) / len(faithfulness_values)
    avg_p = sum(precision_values) / len(precision_values)
    avg = (avg_f + avg_p) / 2
    lines = [
        "# Оценка RAGAS TRAG — gpt-6-luna",
        "",
        f"Дата UTC: {datetime.now(timezone.utc).isoformat()}",
        f"Рабочая модель: `openai/gpt-6-luna`, reasoning_effort=`none`",
        f"Модель-судья OpenAI: `{settings.RAGAS_JUDGE_MODEL}`",
        f"Версия RAGAS: `{ragas.__version__}`",
        f"index_version: `{pipeline.index_version}`",
        f"Запуск eval: `{run_id}`",
        "",
        f"**Faithfulness: {avg_f:.4f}**  ",
        f"**Context Precision: {avg_p:.4f}**  ",
        f"**Среднее: {avg:.4f}**  ",
        f"**Порог 0,7: {'пройден' if avg >= 0.7 else 'не пройден'}**",
        "",
        "| # | Faithfulness | Context Precision | Примечание |",
        "|---|---:|---:|---|",
    ]
    for index, (faith, precision) in enumerate(zip(faithfulness_values, precision_values), 1):
        note = "Требуется ручной анализ причины: значение ниже 0,5" if min(faith, precision) < 0.5 else ""
        lines.append(f"| {index} | {faith:.4f} | {precision:.4f} | {note} |")
    cost = _trag_eval_cost(pipeline, run_id)
    lines.extend(
        [
            "",
            "## Расходы и usage",
            "",
            f"Стоимость ответов TRAG через ProxyAPI: {cost if cost is not None else 'недоступно'} ₽",
            f"Вызовов судьи: {collector.calls if collector else 'не измерено'}",
            f"Токены судьи prompt/completion: {collector.prompt_tokens}/{collector.completion_tokens}" if collector else "Usage судьи недоступен",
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
        dataset = prepare_dataset(pipeline, run_id)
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
        report = write_report(
            settings,
            pipeline,
            run_id,
            faithfulness_values,
            precision_values,
            collector,
        )
        average = (sum(faithfulness_values) + sum(precision_values)) / (2 * len(EVALUATION_CASES))
        _output(f"Отчёт RAGAS: {report}; среднее={average:.4f}")
        return 0 if average >= 0.7 else 2
    except Exception as exc:
        secrets = [os.getenv("OPENAI_API_KEY")]
        _output(mask_sensitive(f"Прогон RAGAS не завершён: {exc}", secrets), file=sys.stderr)
        return 1


def evaluate_rag_system() -> int:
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
