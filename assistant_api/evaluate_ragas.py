"""Локальная оценка TRAG через RAGAS; единственный прямой контур OpenAI."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import sqlite3
import sys
import threading
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml
from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

import ragas
from datasets import Dataset
from langchain_core.callbacks import BaseCallbackHandler
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from ragas import evaluate
from ragas.callbacks import ChainType
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import LangchainLLMWrapper
from ragas.metrics import context_precision, faithfulness
from ragas.run_config import RunConfig

from assistant_api.errors import EvaluationIncompleteError
from assistant_api.llm_client import mask_sensitive
from assistant_api.logging_setup import configure_logging
from assistant_api.normalization.text_clean import fold_yo
from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
from assistant_api.qa_layer.facts import fact_found
from assistant_api.qa_layer.loader import fact_norm
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import load_settings

logger = logging.getLogger(__name__)

SPEC_VERSION = "1.4.24"
METRIC_NAMES = ("faithfulness", "context_precision")

# Критерии 5.5.1 п. 5. Заданы до первого прогона; меняются только редакцией ТЗ.
CASES_REQUIRED = 50
BASE_CASE_IDS = ("r01", "r02", "r03", "r04", "r05")
MIN_AVERAGE = 0.7
MIN_SECTION_CASES = 45
MIN_FACT_CASES = 43

# Context Precision проверяет фрагменты по очереди (до 17 на вопрос, около 50 с на вызов),
# поэтому стандартных 180 с на показатель не хватает. На оценки предел не влияет.
JUDGE_TIMEOUT_S = 3600


def _output(*args, **kwargs):
    message = " ".join(str(arg) for arg in args)
    if kwargs.get("file") is sys.stderr:
        logger.error("%s", message)
    else:
        logger.info("%s", message)


def load_ragas_cases(path: Path) -> dict[str, Any]:
    """Читает набор 5.5.1; содержание проверяет ``validate_ragas_cases``."""
    try:
        raw = Path(path).read_bytes()
        data = yaml.safe_load(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise EvaluationIncompleteError(f"Набор RAGAS не прочитан: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise EvaluationIncompleteError("Набор RAGAS: ожидается список cases")
    return {**data, "path": Path(path), "sha256": hashlib.sha256(raw).hexdigest()}


def validate_ragas_cases(
    dataset: Mapping[str, Any],
    *,
    kb_version: str,
    sections: list[Mapping[str, Any]],
    kb_text: str,
) -> list[dict[str, Any]]:
    """Проверка 5.5.1 п. 4. Любая ошибка — до платных вызовов."""
    errors = []
    cases = dataset["cases"]
    if dataset.get("status") != "approved" or not dataset.get("approved_by") or not dataset.get("approved_at"):
        errors.append("набор не утверждён владельцем (status, approved_by, approved_at)")
    if str(dataset.get("kb_version")) != str(kb_version):
        errors.append(f"kb_version набора {dataset.get('kb_version')}, руководства {kb_version}")
    if len(cases) != CASES_REQUIRED:
        errors.append(f"записей {len(cases)}, требуется {CASES_REQUIRED}")
    ids = [str(case.get("id")) if isinstance(case, dict) else "?" for case in cases]
    duplicates = sorted({case_id for case_id in ids if ids.count(case_id) > 1})
    if duplicates:
        errors.append("повтор id: " + ", ".join(duplicates))
    missing_base = [case_id for case_id in BASE_CASE_IDS if case_id not in ids]
    if missing_base:
        errors.append("нет обязательных вопросов: " + ", ".join(missing_base))
    for case_id, case in zip(ids, cases):
        if not isinstance(case, dict):
            errors.append("запись набора не является словарём")
            continue
        texts_ok = all(isinstance(case.get(name), str) and case[name].strip() for name in ("question", "reference"))
        lists_ok = all(
            isinstance(case.get(name), list)
            and case[name]
            and all(isinstance(item, str) and item.strip() for item in case[name])
            for name in ("expected_sections", "facts")
        )
        if not texts_ok or not lists_ok:
            errors.append(f"{case_id}: пустое или неверное поле")
            continue
        for fact in case["facts"]:
            if not fact_found(fact, case["reference"]):
                errors.append(f"{case_id}: факта «{fact}» нет в reference")
        for expected in case["expected_sections"]:
            matched = [section for section in sections if _matches_expected_section(section, expected)]
            if not matched:
                errors.append(f"{case_id}: раздела «{expected}» нет в индексе")
                continue
            body = "\n".join(
                kb_text[int(section["char_start"]):int(section["char_end"])] for section in matched
            )
            for fact in case["facts"]:
                if not fact_found(fact, body):
                    errors.append(f"{case_id}: факта «{fact}» нет в разделе «{expected}»")
    if errors:
        raise EvaluationIncompleteError("Набор RAGAS не прошёл проверку: " + "; ".join(errors))
    return [dict(case) for case in cases]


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


class PartialResults(BaseCallbackHandler):
    """Пишет ответы, вердикты и оценки на диск по мере готовности.

    Файл ``logs/ragas_partial_<run_id>.jsonl`` нужен для разбора незавершённого прогона.
    Программа его не читает: повтор выполняется целиком (5.5.1 п. 6).
    """

    def __init__(self, path: Path, collector: JudgeUsageCollector | None = None):
        self.path = path
        self.collector = collector
        self.scores = {name: 0 for name in METRIC_NAMES}
        self._case_ids: list[str] = []
        self._runs: dict[Any, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def start(self, **fields) -> None:
        """До платных вызовов: если файл недоступен для записи, прогон не начинается."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._append("start", fields)
        except OSError as exc:
            raise EvaluationIncompleteError(f"Файл частичных оценок недоступен: {exc}") from exc

    def write(self, kind: str, **fields) -> None:
        """Сбой записи посреди прогона не должен терять уже оплаченную работу."""
        try:
            self._append(kind, fields)
        except (OSError, TypeError, ValueError) as exc:
            logger.error("Частичная оценка не записана: %s", exc)

    def _append(self, kind: str, fields: Mapping[str, Any]) -> None:
        row = {"ts_utc": datetime.now(timezone.utc).isoformat(), "kind": kind, **fields}
        line = json.dumps(_masked(row), ensure_ascii=False, allow_nan=False)
        with self._lock, self.path.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")

    def add_answer(self, case: Mapping[str, Any]) -> None:
        self._case_ids.append(str(case["id"]))
        self.write(
            "answer",
            id=case["id"],
            question=case["question"],
            answer=case["answer"],
            contexts=len(case["contexts"]),
            section_hit=bool(case["expected_section_hits"]),
            missing_facts=[fact["fact"] for fact in case["fact_results"] if not fact["present"]],
            no_context=case["no_context"],
        )

    def finish(self, status: str, reason: str | None = None) -> None:
        collector = self.collector
        self.write(
            "finish",
            status=status,
            reason=reason,
            scores=self.scores,
            judge_calls=collector.calls if collector else None,
            judge_prompt_tokens=collector.prompt_tokens if collector else None,
            judge_completion_tokens=collector.completion_tokens if collector else None,
        )

    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, metadata=None, **kwargs):
        metadata = metadata or {}
        kind = metadata.get("type")
        run = {"kind": kind, "name": (serialized or {}).get("name"), "steps": 0}
        parent = self._runs.get(parent_run_id)
        if kind == ChainType.ROW:
            run["id"] = self._case_ids[int(metadata["row_index"])]
        elif parent is not None and "id" in parent:
            run["id"] = parent["id"]
            if parent["kind"] == ChainType.METRIC:
                parent["steps"] += 1
                run["metric"], run["step"] = parent["name"], parent["steps"]
        self._runs[run_id] = run

    def on_chain_end(self, outputs, *, run_id, **kwargs):
        run = self._runs.pop(run_id, None) or {}
        output = (outputs or {}).get("output")
        if run.get("kind") == ChainType.METRIC:
            value = float(output)
            finite = math.isfinite(value)
            self.scores[run["name"]] += finite
            self.write("score", id=run["id"], metric=run["name"], value=value if finite else None)
        elif "metric" in run:
            items = output if isinstance(output, list) else [output]
            # Для Context Precision step — номер фрагмента контекста.
            self.write(
                "judge_step",
                id=run["id"],
                metric=run["metric"],
                step=run["step"],
                output=[item.model_dump() if hasattr(item, "model_dump") else item for item in items],
            )

    def on_chain_error(self, error, *, run_id, **kwargs):
        run = self._runs.pop(run_id, None) or {}
        if run.get("kind") == ChainType.METRIC:
            self.write(
                "score_error",
                id=run["id"],
                metric=run["name"],
                steps=run["steps"],
                error=f"{type(error).__name__}: {error}",
            )


def _masked(value: Any) -> Any:
    if isinstance(value, str):
        return mask_sensitive(value, [os.getenv("OPENAI_API_KEY")], limit=None)
    if isinstance(value, Mapping):
        return {key: _masked(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_masked(item) for item in value]
    return value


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


def _heading(value: Any) -> str:
    return " ".join(fold_yo(str(value or "")).casefold().split())


def _matches_expected_section(document: Mapping[str, Any], expected: str) -> bool:
    """Номер раздела либо ``title:<заголовок>`` — последний элемент пути (5.5.1 п. 3)."""
    metadata = document.get("metadata") or {}
    if expected.startswith("title:"):
        title = _heading(expected[len("title:"):])
        paths = (document.get("section_path"), metadata.get("section_path"))
        return bool(title) and any(
            _heading(str(path).split(" › ")[-1]) == title for path in paths if path
        )
    values = (
        document.get("section_id"),
        document.get("section_path"),
        metadata.get("section_id"),
        metadata.get("section_path"),
    )
    # Заголовок в индексе имеет вид «4.3.1. Перечень…»: точка после номера
    # входит в путь. 4.3.1 не должен совпасть с 4.3.10 или 4.3.1.2.
    pattern = re.compile(rf"(?<![\d.]){re.escape(expected)}(?!\d)(?!\.\d)")
    return any(pattern.search(str(value or "")) for value in values)


def _matches_any(document: Mapping[str, Any], expected_sections: list[str]) -> bool:
    return any(_matches_expected_section(document, expected) for expected in expected_sections)


def _section_diagnostics(case: Mapping[str, Any], result: Mapping[str, Any]) -> list[str]:
    """Где потерян ожидаемый раздел: пул 6.8.1, MMR 6.8.3 или сборка 6.9 (5.5 доп. 7)."""
    parts = [
        document
        for document in result.get("retrieved_docs") or []
        if document.get("in_pool", True) and _matches_any(document, case["expected_sections"])
    ]
    if not parts:
        return ["части ожидаемого раздела не попали в пул semantic/BM25"]
    lines = [
        f"часть `{part.get('chunk_id')}`: semantic rank {part.get('semantic_rank') or '—'}, "
        f"BM25 rank {part.get('lexical_rank') or '—'}, место в пуле {part.get('pool_rank') or '—'}"
        for part in parts
    ]
    section_ids = {str(part.get("section_id")) for part in parts}
    events = [
        event
        for event in result.get("retrieval_events") or []
        if str(event.get("section_id")) in section_ids
    ]
    if events:
        lines.extend(
            f"сборка: {event.get('event')}, причина {event.get('reason') or event.get('check_failed') or '—'}"
            for event in events
        )
    else:
        lines.append("раздел есть в пуле, но не выбран MMR либо бюджет исчерпан до него")
    return lines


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
        if _matches_any(document, case["expected_sections"])
    ]
    return {
        **case,
        "answer": answer,
        "documents": documents,
        "contexts": contexts,
        "fact_results": fact_results,
        "expected_section_hits": section_hits,
        "section_diagnostics": [] if section_hits else _section_diagnostics(case, result),
        "no_context": bool(
            result.get("no_context") or result.get("status") == "no_context"
        ),
    }


def prepare_dataset(
    pipeline: RAGPipeline, run_id: str, cases: list[dict[str, Any]], partial: PartialResults
) -> tuple[Dataset, list[dict[str, Any]]]:
    prepared_cases = []
    for case in cases:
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
        partial.add_answer(prepared_cases[-1])
    dataset = Dataset.from_dict(
        {
            "question": [case["question"] for case in prepared_cases],
            "answer": [case["answer"] for case in prepared_cases],
            "contexts": [case["contexts"] for case in prepared_cases],
            "ground_truth": [case["reference"] for case in prepared_cases],
        }
    )
    return dataset, prepared_cases


def validated_metrics(result: Any, expected_count: int = CASES_REQUIRED) -> tuple[list[float], list[float]]:
    values = []
    for name in METRIC_NAMES:
        try:
            series = [float(value) for value in result[name]]
        except (KeyError, TypeError, ValueError) as exc:
            raise EvaluationIncompleteError(f"Метрика {name} недоступна") from exc
        if len(series) != expected_count or any(not math.isfinite(value) for value in series):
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


def _counts(prepared_cases: list[dict[str, Any]]) -> dict[str, int]:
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


def _acceptance(average: float, prepared_cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Все условия 5.5.1 п. 5 обязательны."""
    base_cases = [case for case in prepared_cases if case["id"] in BASE_CASE_IDS]
    total, base = _counts(prepared_cases), _counts(base_cases)
    accepted = (
        len(prepared_cases) == CASES_REQUIRED
        and len(base_cases) == len(BASE_CASE_IDS)
        and average >= MIN_AVERAGE
        and total["section_cases"] >= MIN_SECTION_CASES
        and total["fact_cases"] >= MIN_FACT_CASES
        and total["no_context_cases"] == 0
        and base["section_cases"] == len(BASE_CASE_IDS)
        and base["fact_cases"] == len(BASE_CASE_IDS)
    )
    return {"total": total, "base": base, "accepted": accepted}


def _incomplete_log(settings) -> Path:
    return settings.data_dir() / "reports" / "ragas_incomplete.jsonl"


def _record_incomplete(
    settings, run_id: str, cases_sha256: str, reason: str, partial: PartialResults
) -> None:
    """Незавершённый прогон тоже попадает в отчёт (5.5.1 п. 6)."""
    path = _incomplete_log(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "ts_utc": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "cases_sha256": cases_sha256,
        "reason": reason,
        "scores": partial.scores,
        "partial_file": f"logs/{partial.path.name}",
    }
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def _incomplete_runs(settings, cases_sha256: str) -> list[dict[str, Any]]:
    path = _incomplete_log(settings)
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [row for row in rows if row.get("cases_sha256") == cases_sha256]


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
    dataset_info: Mapping[str, Any],
) -> Path:
    avg_f = sum(faithfulness_values) / len(faithfulness_values)
    avg_p = sum(precision_values) / len(precision_values)
    avg = (avg_f + avg_p) / 2
    acceptance = _acceptance(avg, prepared_cases)
    total, accepted = acceptance["total"], acceptance["accepted"]
    case_count = len(prepared_cases)
    group_rows = []
    for name, in_group in (
        ("r01–r05", lambda case: case["id"] in BASE_CASE_IDS),
        ("r06–r50", lambda case: case["id"] not in BASE_CASE_IDS),
    ):
        indexes = [index for index, case in enumerate(prepared_cases) if in_group(case)]
        if not indexes:
            continue
        counts = _counts([prepared_cases[index] for index in indexes])
        group_f = sum(faithfulness_values[index] for index in indexes) / len(indexes)
        group_p = sum(precision_values[index] for index in indexes) / len(indexes)
        group_rows.append(
            f"| {name} | {group_f:.4f} | {group_p:.4f} | {(group_f + group_p) / 2:.4f} | "
            f"{counts['section_cases']}/{len(indexes)} | {counts['fact_cases']}/{len(indexes)} | "
            f"{counts['no_context_cases']} |"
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
        f"Набор: `{dataset_info['path'].name}`, вопросов {case_count}, "
        f"утверждён {_md(dataset_info.get('approved_at'))}, SHA-256 `{dataset_info['sha256']}`",
        f"RETRIEVER_VERSION={settings.RETRIEVER_VERSION}, CONTEXT_UNITS_K={settings.CONTEXT_UNITS_K}",
        "",
        f"**Faithfulness: {avg_f:.4f}**  ",
        f"**Context Precision: {avg_p:.4f}**  ",
        f"**Среднее: {avg:.4f}**  ",
        f"**Порог среднего 0,7: {'пройден' if avg >= MIN_AVERAGE else 'не пройден'}**  ",
        f"**Expected-section hits: {total['section_cases']}/{case_count} (требуется не менее {MIN_SECTION_CASES}, для r01–r05 — все 5)**  ",
        f"**Все факты эталона: {total['fact_cases']}/{case_count} вопросов (требуется не менее {MIN_FACT_CASES}, для r01–r05 — все 5)**  ",
        f"**no_context: {total['no_context_cases']} (требуется 0)**  ",
        f"**Итог приёмки: {'пройден' if accepted else 'не пройден'}**",
        "",
        "| Группа | Faithfulness | Context Precision | Среднее | Разделы | Факты | no_context |",
        "|---|---:|---:|---:|---:|---:|---:|",
        *group_rows,
        "",
        "| # | Вопрос | Faithfulness | Context Precision | Expected-section hits | Факты | no_context | Причина/диагностика |",
        "|---|---|---:|---:|---:|---|---|---|",
    ]
    for case, faith, precision in zip(prepared_cases, faithfulness_values, precision_values):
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
            f"| {case['id']} | {_md(case['question'])} | {faith:.4f} | {precision:.4f} | "
            f"{len(case['expected_section_hits'])} | {_md(facts_summary)} | "
            f"{'да' if case['no_context'] else 'нет'} | {_md('; '.join(notes))} |"
        )

    lines.extend(["", "## Промахи раздела", ""])
    section_misses = [case for case in prepared_cases if not case["expected_section_hits"]]
    for case in section_misses:
        lines.append(f"- {case['id']}, ожидался {_md(', '.join(case['expected_sections']))}")
        lines.extend(f"  - {_md(item)}" for item in case["section_diagnostics"])
    if not section_misses:
        lines.append("Нет.")
    lines.extend(["", "## Ненайденные факты", ""])
    fact_misses = [
        f"- {case['id']}: " + _md("; ".join(fact["fact"] for fact in case["fact_results"] if not fact["present"]))
        for case in prepared_cases
        if any(not fact["present"] for fact in case["fact_results"])
    ]
    lines.extend(fact_misses or ["Нет."])
    strict_cases = sum(all(fact["strict"] for fact in case["fact_results"]) for case in prepared_cases)
    lines.extend(["", f"Строгая проверка `fact_norm` (информационно): {strict_cases}/{case_count}."])
    lines.extend(["", "## Незавершённые прогоны на этом наборе", ""])
    lines.extend(
        [
            f"- {_md(row.get('ts_utc'))}, `{_md(row.get('run_id'))}`: {_md(row.get('reason'))}"
            for row in _incomplete_runs(settings, dataset_info["sha256"])
        ]
        or ["Нет."]
    )

    lines.extend(["", "## Expected-section hits, факты и verdict/reason", ""])
    for case, verdicts in zip(prepared_cases, context_verdicts):
        lines.extend(
            [
                f"### {case['id']}. {_md(case['question'])}",
                "",
                f"Ожидаемый раздел (достаточно одного): `{_md('; '.join(case['expected_sections']))}`  ",
                f"Ответ: {_md(case['answer'])}  ",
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
            "50 вопросов по одному документу — ограниченная выборка. Порог 0,7 — учебный критерий, не доказательство production-качества.",
            "При совпадении модели-судьи и рабочей модели оценка не является независимой.",
            "Изменение набора и независимый судья требуют отдельного решения владельца.",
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
    dataset_info: dict[str, Any] = {}
    paid_started = False
    partial = PartialResults(settings.data_dir() / "logs" / f"ragas_partial_{run_id}.jsonl", collector)
    try:
        dataset_info = load_ragas_cases(settings.resolve_path("RAGAS_CASES_FILE"))
        cases = validate_ragas_cases(
            dataset_info,
            kb_version=pipeline.kb_version,
            sections=pipeline.index_registry.sections(pipeline.index_version),
            kb_text=pipeline.kb_text,
        )
        partial.start(
            run_id=run_id,
            spec_version=SPEC_VERSION,
            cases_sha256=dataset_info["sha256"],
            index_version=pipeline.index_version,
            judge_model=settings.RAGAS_JUDGE_MODEL,
        )
        paid_started = True
        dataset, prepared_cases = prepare_dataset(pipeline, run_id, cases, partial)
        if judge is None or judge_embeddings is None:
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise EvaluationIncompleteError("OPENAI_API_KEY не установлен")
            judge, judge_embeddings, collector = build_openai_judge(api_key, settings)
            partial.collector = collector
        result = evaluate_fn(
            dataset=dataset,
            metrics=[faithfulness, context_precision],
            llm=judge,
            embeddings=judge_embeddings,
            raise_exceptions=False,
            run_config=RunConfig(timeout=JUDGE_TIMEOUT_S),
            callbacks=[partial],
        )
        faithfulness_values, precision_values = validated_metrics(result, len(cases))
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
            dataset_info,
        )
        average = (sum(faithfulness_values) + sum(precision_values)) / (2 * len(cases))
        accepted = _acceptance(average, prepared_cases)["accepted"]
        partial.finish("complete")
        _output(f"Отчёт RAGAS: {report}; среднее={average:.4f}")
        return 0 if accepted else 2
    except Exception as exc:
        secrets = [os.getenv("OPENAI_API_KEY")]
        reason = mask_sensitive(str(exc), secrets)
        if paid_started:
            partial.finish("incomplete", reason)
            _record_incomplete(settings, run_id, dataset_info["sha256"], reason, partial)
            _output(f"Частичные оценки: {partial.path}; получено {partial.scores}", file=sys.stderr)
        _output(f"Прогон RAGAS не завершён: {reason}", file=sys.stderr)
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
