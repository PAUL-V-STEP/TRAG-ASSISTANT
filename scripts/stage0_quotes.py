"""Этап 0: цитаты по рабочему тексту против чистого RAG. ТЗ 1.5.6, раздел 13.1."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STAGE0_LIMIT_RUB = 45.0
QUOTE_MAX_TOKENS = 2000
GLOSSARY_HEADING = "ГЛОССАРИЙ И СИНОНИМЫ"
CONTEXT_PREFIX = "Контекст:"
DEV2_PATH = ROOT / "assistant_api" / "data" / "qa" / "qa_dev2.yaml"
REPORT_DIR = ROOT / "reports"
JSONL_NAME = "stage0_quotes.jsonl"
STATE_NAME = "stage0_quotes_state.json"
PARTIAL_NAME = "stage0_quotes_partial.json"
SUMMARY_NAME = "stage0_quotes.md"

QUOTE_SCHEMA = (
    '{"quotes":[{"section":"номер подраздела","quote":"дословная цитата"}],'
    '"not_found":false}'
)
QUOTE_EMPTY = '{"quotes":[],"not_found":true}'
QUOTE_SYSTEM = "Ты возвращаешь только JSON. Не добавляй пояснений и не пересказывай руководство."


class Stage0Stop(Exception):
    def __init__(self, status: str, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


@dataclass
class QuoteCallResult:
    content: str
    finish_reason: str | None
    cost_rub: float
    request_uuid: str
    elapsed_ms: float
    error_type: str | None = None


@dataclass
class RagCallResult:
    answer: str
    status: str
    error_code: str | None
    from_cache: bool
    cost_rub: float
    request_uuid: str
    elapsed_ms: float


@dataclass
class ParsedQuotes:
    valid: bool
    payload: dict[str, Any] | None
    reason: str | None = None


@dataclass
class RunState:
    status: str = "running"
    spent_rub: float = 0.0
    completed_ids: list[str] = field(default_factory=list)
    stop_reason: str | None = None
    open_request_uuids: list[str] = field(default_factory=list)


def working_text(raw: str) -> str:
    lines = raw.splitlines(keepends=True)
    kept: list[str] = []
    found = False
    for line in lines:
        if line.strip() == GLOSSARY_HEADING:
            found = True
            break
        kept.append(line)
    if not found:
        raise ValueError("В руководстве нет заголовка «ГЛОССАРИЙ И СИНОНИМЫ»")
    return "".join(kept)


def build_quote_messages(source: str, question: str) -> list[dict[str, str]]:
    user = (
        source
        + "\n\nВерни только JSON такого вида:\n"
        + QUOTE_SCHEMA
        + "\nЦитата должна быть непрерывным фрагментом руководства. "
        + "Не пересказывай и не добавляй текст.\n"
        + "Цитируй целое предложение или целый пункт списка. "
        + "Если пункт списка сам по себе меняет смысл, включи в цитату вводную строку списка.\n"
        + "Если в руководстве нет именно запрошенного сведения, верни "
        + QUOTE_EMPTY
        + ", даже если рядом есть похожий факт. Не подменяй вопрос соседней цитатой.\n"
        + "Вопрос: "
        + question
    )
    return [
        {"role": "system", "content": QUOTE_SYSTEM},
        {"role": "user", "content": user},
    ]


def _context_spans(source: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    offset = 0
    for line in source.splitlines(keepends=True):
        if line.lstrip().startswith(CONTEXT_PREFIX):
            spans.append((offset, offset + len(line)))
        offset += len(line)
    return spans


def _inside_context_line(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(span_start <= start and end <= span_end for span_start, span_end in spans)


def quote_taken_from_context(quote: str, source: str) -> bool:
    if any(line.lstrip().startswith(CONTEXT_PREFIX) for line in quote.splitlines()):
        return True
    spans = _context_spans(source)
    start = 0
    found = False
    while True:
        index = source.find(quote, start)
        if index < 0:
            break
        found = True
        if not _inside_context_line(index, index + len(quote), spans):
            return False
        start = index + 1
    return found


_SENTENCE_END = set(".!?;")
_YES_NO = re.compile(
    r"(можно ли|нужно ли|нужны ли|следует ли|допускается ли|разрешено ли|надо ли|"
    r"обязательно ли|сообщена ли|указана ли|проверяют ли|могут ли)",
    re.IGNORECASE,
)
_YES_NO_MARKERS = (
    "запрещ",
    "нельзя",
    "недопустим",
    "не нужно",
    "не указан",
    "необходимо",
    "проверить",
    "очистить",
    "разреш",
    "допуска",
    "можно",
    "должен",
    "следует",
    "нужно",
    "нужн",
    "потребу",
    "обязательн",
)
_QUANTITY = re.compile(
    r"(сколько|норма времени|трудоемк|трудоёмк|какой срок|какая доля|какой порог|"
    r"какая температура|какая скорость|наибольшая доля)",
    re.IGNORECASE,
)


def _line_bounds(source: str, index: int) -> tuple[int, int]:
    start = source.rfind("\n", 0, index) + 1
    end = source.find("\n", index)
    if end < 0:
        end = len(source)
    return start, end


def complete_quote(quote: str, source: str) -> str | None:
    start = 0
    chosen: str | None = None
    while True:
        index = source.find(quote, start)
        if index < 0:
            break
        if quote_taken_from_context(quote, source) and _inside_context_line(
            index, index + len(quote), _context_spans(source)
        ):
            start = index + 1
            continue
        end = index + len(quote)
        while end < len(source) and source[end] not in _SENTENCE_END and source[end] != "\n":
            end += 1
        if end < len(source) and source[end] in _SENTENCE_END:
            end += 1
        completed = source[index:end].strip()
        if completed and completed in source and not quote_taken_from_context(completed, source):
            chosen = completed
            break
        start = index + 1
    return chosen


def governing_line(quote: str, source: str) -> str | None:
    index = source.find(quote)
    if index < 0:
        return None
    line_start, line_end = _line_bounds(source, index)
    line = source[line_start:line_end].strip()
    if quote.strip() not in {line, line.rstrip(";.")}:
        return ""
    if not line.endswith(";"):
        if not line.endswith("."):
            return ""
        look = line_start
        previous_content = ""
        while look > 0:
            prev_end = look - 1
            prev_start = source.rfind("\n", 0, prev_end) + 1
            previous_content = source[prev_start:prev_end].strip()
            look = prev_start
            if previous_content and not previous_content.startswith(CONTEXT_PREFIX):
                break
        if not previous_content.endswith(";"):
            return ""
    cursor = line_start
    while cursor > 0:
        prev_end = cursor - 1
        prev_start = source.rfind("\n", 0, prev_end) + 1
        previous = source[prev_start:prev_end].strip()
        cursor = prev_start
        if not previous or previous.startswith(CONTEXT_PREFIX):
            continue
        if previous.endswith(":"):
            return previous
        if previous.endswith(";") or previous.isupper() or previous[:1].isdigit():
            continue
        return None
    return None


def classify_quotes(payload: dict[str, Any], source: str) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    accepted: list[dict[str, str]] = []
    rejected: list[dict[str, str]] = []
    for item in payload.get("quotes") or []:
        if not isinstance(item, dict):
            rejected.append({"section": "", "quote": str(item), "reason": "bad_item"})
            continue
        quote = item.get("quote")
        section = str(item.get("section") or "")
        if not isinstance(quote, str) or not quote:
            rejected.append({"section": section, "quote": "" if quote is None else str(quote), "reason": "empty"})
            continue
        if quote not in source:
            rejected.append({"section": section, "quote": quote, "reason": "not_in_source"})
            continue
        if quote_taken_from_context(quote, source):
            rejected.append({"section": section, "quote": quote, "reason": "context_line"})
            continue
        completed = complete_quote(quote, source)
        if not completed:
            rejected.append({"section": section, "quote": quote, "reason": "incomplete"})
            continue
        lead = governing_line(completed, source)
        if lead is None:
            rejected.append({"section": section, "quote": completed, "reason": "no_governing_line"})
            continue
        accepted.append({"section": section, "quote": completed, "lead": lead or ""})
    return accepted, rejected


def _answer_has_measure(answer: str) -> bool:
    from assistant_api.qa_layer.facts import _measures

    cleaned = re.sub(r"АЛ\s*3У-М6|3У-М6", " ", answer, flags=re.IGNORECASE)
    return any(unit for _number, unit in _measures(cleaned)) or bool(re.search(r"\d", cleaned))


def answer_covers_question(question: str, answer: str) -> bool:
    if not answer.strip():
        return False
    text = answer.lower()
    if (
        _QUANTITY.search(question)
        and not question.lower().startswith("как ")
        and not _answer_has_measure(answer)
        and "не указан" not in text
    ):
        return False
    compound = " и " in question.lower() or question.lower().startswith("как ")
    if _YES_NO.search(question) and not compound and not any(marker in text for marker in _YES_NO_MARKERS):
        return False
    return True


def parse_quote_response(content: str, finish_reason: str | None) -> ParsedQuotes:
    if finish_reason == "length":
        return ParsedQuotes(False, None, "truncated")
    try:
        payload = json.loads(content)
    except (TypeError, json.JSONDecodeError):
        return ParsedQuotes(False, None, "invalid_json")
    if not isinstance(payload, dict) or not isinstance(payload.get("quotes"), list):
        return ParsedQuotes(False, None, "invalid_structure")
    return ParsedQuotes(True, payload)


def quote_answer_text(accepted: list[dict[str, str]]) -> str:
    parts = []
    for item in accepted:
        lead = (item.get("lead") or "").strip()
        quote = item.get("quote") or ""
        if lead and lead not in quote:
            parts.append(lead + "\n" + quote)
        else:
            parts.append(quote)
    return "\n".join(parts)


def facts_ok(facts: list, answer: str) -> bool | None:
    if not facts:
        return None
    from assistant_api.qa_layer.facts import facts_found

    return bool(facts_found(facts, answer))


def can_pay(spent: float, reserve: float, limit: float = STAGE0_LIMIT_RUB) -> bool:
    return spent + reserve <= limit + 1e-9


def o200k_tokens(text: str) -> int:
    import tiktoken

    return len(tiktoken.get_encoding("o200k_base").encode(text or ""))


def quote_volume(items: list[dict[str, str]]) -> dict[str, int]:
    text = "\n".join(item.get("quote") or "" for item in items)
    return {"chars": len(text), "tokens_o200k": o200k_tokens(text) if text else 0}


def load_dev2(path: Path = DEV2_PATH) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    questions = data.get("questions") or []
    if len(questions) != 100:
        raise ValueError(f"DEV2 должен содержать 100 вопросов, сейчас {len(questions)}")
    return questions


def load_manual_working_text(path: Path) -> str:
    return working_text(path.read_text(encoding="utf-8"))


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_completed_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def inexact_quotes_in_answer(row: dict[str, Any], source: str) -> int:
    count = 0
    answer = row.get("quote_answer") or ""
    for item in row.get("accepted_quotes") or []:
        quote = item.get("quote") or ""
        if not quote or quote not in source or quote_taken_from_context(quote, source) or quote not in answer:
            count += 1
    for item in row.get("rejected_quotes") or []:
        quote = item.get("quote") or ""
        if quote and quote in answer:
            count += 1
    return count


def summarize(rows: list[dict[str, Any]], spent_rub: float, status: str, source: str = "") -> dict[str, Any]:
    scored = [row for row in rows if row.get("facts")]
    quote_facts = sum(1 for row in scored if row.get("facts_quote") is True)
    rag_facts = sum(1 for row in scored if row.get("facts_rag") is True)
    accepted_n = sum(len(row.get("accepted_quotes") or []) for row in rows)
    rejected_n = sum(len(row.get("rejected_quotes") or []) for row in rows)
    total_quotes = accepted_n + rejected_n
    inexact_in_answers = sum(inexact_quotes_in_answer(row, source) for row in rows) if source else sum(
        int(row.get("inexact_in_answer") or 0) for row in rows
    )
    none_rows = [row for row in rows if not row.get("facts")]
    none_with_quotes = [row for row in none_rows if row.get("accepted_quotes")]
    processed = len(rows)
    passed = (
        status == "complete"
        and processed == 100
        and quote_facts >= rag_facts
        and inexact_in_answers == 0
        and spent_rub <= STAGE0_LIMIT_RUB + 1e-9
    )
    return {
        "status": status,
        "processed": processed,
        "scored": len(scored),
        "quote_facts": quote_facts,
        "rag_facts": rag_facts,
        "inexact_in_answers": inexact_in_answers,
        "accepted_quotes": accepted_n,
        "rejected_quotes": rejected_n,
        "rejected_share": (rejected_n / total_quotes) if total_quotes else 0.0,
        "spent_rub": round(spent_rub, 4),
        "none_questions": len(none_rows),
        "none_with_quotes": len(none_with_quotes),
        "passed": passed,
    }


def render_summary(summary: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    lines = [
        "# Этап 0: цитаты против чистого RAG",
        "",
        f"Статус: {summary['status']}",
        f"Обработано: {summary['processed']} из 100",
        f"Факты на 70 вопросах с непустым списком: цитаты {summary['quote_facts']}, чистый RAG {summary['rag_facts']}",
        f"Неточных цитат в ответах: {summary['inexact_in_answers']}",
        f"Отклонённых цитат: {summary['rejected_quotes']} из {summary['accepted_quotes'] + summary['rejected_quotes']}"
        f" (доля {summary['rejected_share']:.3f})",
        f"Расход двух путей: {summary['spent_rub']:.4f} ₽ при пределе 45 ₽",
        f"Этап пройден: {'да' if summary['passed'] else 'нет'}",
        "",
        "## Вопросы без ответа в базе Q-A",
        "",
        f"Ответов с цитатами: {summary['none_with_quotes']} из {summary['none_questions']}",
        "",
    ]
    for row in rows:
        if row.get("facts"):
            continue
        lines.append(f"### {row['id']}")
        lines.append("")
        lines.append(row.get("question") or "")
        lines.append("")
        quotes = row.get("accepted_quotes") or []
        if not quotes:
            lines.append("Принятых цитат нет.")
        else:
            for item in quotes:
                lines.append(f"- {item.get('section')}: {item.get('quote')}")
        lines.append("")
    return "\n".join(lines) + "\n"


class Stage0Engine:
    def __init__(
        self,
        *,
        questions: list[dict[str, Any]],
        source: str,
        report_dir: Path,
        quote_call: Callable[[str, list[dict[str, str]]], QuoteCallResult],
        rag_call: Callable[[str], RagCallResult],
        quote_reserve: Callable[[list[dict[str, str]]], float],
        rag_reserve: Callable[[str], float],
        extra_spent: Callable[[list[str]], float] | None = None,
    ) -> None:
        self.questions = questions
        self.source = source
        self.report_dir = report_dir
        self.quote_call = quote_call
        self.rag_call = rag_call
        self.quote_reserve = quote_reserve
        self.rag_reserve = rag_reserve
        self.extra_spent = extra_spent or (lambda _uuids: 0.0)
        self.jsonl_path = report_dir / JSONL_NAME
        self.state_path = report_dir / STATE_NAME
        self.partial_path = report_dir / PARTIAL_NAME
        self.summary_path = report_dir / SUMMARY_NAME

    def run(self) -> dict[str, Any]:
        state = self._load_state()
        if state.status == "complete":
            raise Stage0Stop("complete", "Отчёт этапа 0 уже есть, повтор ради другого результата запрещён")
        if state.status == "budget_stop":
            raise Stage0Stop("budget_stop", "Этап 0 уже остановлен по пределу 45 ₽")
        rows = load_completed_rows(self.jsonl_path)
        done = {row["id"] for row in rows}
        spent = sum(float(row.get("quote_cost_rub") or 0) + float(row.get("rag_cost_rub") or 0) for row in rows)
        spent += self.extra_spent(state.open_request_uuids)
        partial = _read_json(self.partial_path) or {}
        state.status = "running"
        state.spent_rub = spent
        state.completed_ids = [row["id"] for row in rows]
        state.open_request_uuids = []
        self._save_state(state)

        for case in self.questions:
            qid = case["id"]
            if qid in done:
                continue
            question = case["question"]
            facts = list(case.get("facts") or [])
            saved = partial if partial.get("id") == qid else {}
            quote_part = saved.get("quote")
            if quote_part is None:
                messages = build_quote_messages(self.source, question)
                reserve = self.quote_reserve(messages)
                if not can_pay(spent, reserve):
                    state.status = "budget_stop"
                    state.spent_rub = spent
                    state.stop_reason = (
                        f"Перед вызовом цитат {qid}: потрачено {spent:.4f} + резерв {reserve:.4f} > 45"
                    )
                    self._save_state(state)
                    raise Stage0Stop("budget_stop", state.stop_reason)
                try:
                    quote_result = self.quote_call(qid, messages)
                except Exception as exc:
                    self._technical_stop(state, spent, qid, "quote", exc, getattr(exc, "request_uuid", None))
                if quote_result.error_type == "LengthLimit":
                    quote_part = self._invalid_quote_part(quote_result, "truncated")
                elif quote_result.error_type:
                    self._technical_stop(
                        state,
                        spent + quote_result.cost_rub,
                        qid,
                        "quote",
                        RuntimeError(quote_result.error_type),
                        quote_result.request_uuid,
                    )
                else:
                    quote_part = self._score_quote(quote_result, facts, question)
                spent += float(quote_part["cost_rub"])
                partial = {"id": qid, "quote": quote_part}
                _write_json(self.partial_path, partial)
                state.spent_rub = spent
                self._save_state(state)

            rag_reserve = self.rag_reserve(question)
            if not can_pay(spent, rag_reserve):
                state.status = "budget_stop"
                state.spent_rub = spent
                state.stop_reason = (
                    f"Перед чистым RAG {qid}: потрачено {spent:.4f} + резерв {rag_reserve:.4f} > 45"
                )
                self._save_state(state)
                raise Stage0Stop("budget_stop", state.stop_reason)
            try:
                rag_result = self.rag_call(qid)
            except Exception as exc:
                self._technical_stop(state, spent, qid, "rag", exc, getattr(exc, "request_uuid", None))
            if rag_result.error_code or rag_result.status in {
                "error",
                "payment_required",
                "provider_unavailable",
                "provider_429",
                "budget_limit",
            }:
                self._technical_stop(
                    state,
                    spent + rag_result.cost_rub,
                    qid,
                    "rag",
                    RuntimeError(rag_result.error_code or rag_result.status),
                    rag_result.request_uuid,
                )
            if rag_result.from_cache:
                self._technical_stop(
                    state,
                    spent + rag_result.cost_rub,
                    qid,
                    "rag",
                    RuntimeError("чистый RAG вернул ответ из кеша"),
                    rag_result.request_uuid,
                )
            spent += rag_result.cost_rub
            rag_facts = facts_ok(facts, rag_result.answer)
            row = {
                "id": qid,
                "question": question,
                "facts": facts,
                "facts_quote": quote_part["facts_quote"],
                "facts_rag": rag_facts,
                "invalid_structure": quote_part["invalid_structure"],
                "invalid_reason": quote_part.get("invalid_reason"),
                "accepted_quotes": quote_part["accepted_quotes"],
                "rejected_quotes": quote_part["rejected_quotes"],
                "accepted_volume": quote_part["accepted_volume"],
                "rejected_volume": quote_part["rejected_volume"],
                "quote_answer": quote_part["quote_answer"],
                "rag_answer": rag_result.answer,
                "quote_cost_rub": quote_part["cost_rub"],
                "rag_cost_rub": rag_result.cost_rub,
                "quote_ms": quote_part["elapsed_ms"],
                "rag_ms": rag_result.elapsed_ms,
                "quote_request_uuid": quote_part["request_uuid"],
                "rag_request_uuid": rag_result.request_uuid,
            }
            row["inexact_in_answer"] = inexact_quotes_in_answer(row, self.source)
            _append_jsonl(self.jsonl_path, row)
            rows.append(row)
            done.add(qid)
            partial = {}
            if self.partial_path.exists():
                self.partial_path.unlink()
            state.completed_ids = [item["id"] for item in rows]
            state.spent_rub = spent
            self._save_state(state)

        state.status = "complete"
        state.spent_rub = spent
        state.stop_reason = None
        self._save_state(state)
        summary = summarize(rows, spent, "complete", self.source)
        self.summary_path.write_text(render_summary(summary, rows), encoding="utf-8")
        return summary

    def _score_quote(self, result: QuoteCallResult, facts: list, question: str) -> dict[str, Any]:
        parsed = parse_quote_response(result.content, result.finish_reason)
        if not parsed.valid:
            return self._invalid_quote_part(result, parsed.reason or "invalid_structure")
        accepted, rejected = classify_quotes(parsed.payload or {}, self.source)
        answer = quote_answer_text(accepted)
        if accepted and not answer_covers_question(question, answer):
            for item in accepted:
                rejected.append(
                    {
                        "section": item.get("section") or "",
                        "quote": item.get("quote") or "",
                        "reason": "does_not_answer",
                    }
                )
            accepted = []
            answer = ""
        return {
            "facts_quote": facts_ok(facts, answer),
            "invalid_structure": False,
            "invalid_reason": None,
            "accepted_quotes": accepted,
            "rejected_quotes": rejected,
            "accepted_volume": quote_volume(accepted),
            "rejected_volume": quote_volume(rejected),
            "quote_answer": answer,
            "cost_rub": result.cost_rub,
            "elapsed_ms": result.elapsed_ms,
            "request_uuid": result.request_uuid,
        }

    def _invalid_quote_part(self, result: QuoteCallResult, reason: str) -> dict[str, Any]:
        return {
            "facts_quote": False,
            "invalid_structure": True,
            "invalid_reason": reason,
            "accepted_quotes": [],
            "rejected_quotes": [],
            "accepted_volume": {"chars": 0, "tokens_o200k": 0},
            "rejected_volume": {"chars": 0, "tokens_o200k": 0},
            "quote_answer": "",
            "cost_rub": result.cost_rub,
            "elapsed_ms": result.elapsed_ms,
            "request_uuid": result.request_uuid,
        }

    def _technical_stop(
        self,
        state: RunState,
        spent: float,
        qid: str,
        path: str,
        exc: Exception,
        request_uuid: str | None,
    ) -> None:
        state.status = "technical_stop"
        state.spent_rub = spent
        state.stop_reason = f"Технический сбой пути {path} на вопросе {qid}: {exc}"
        if request_uuid:
            state.open_request_uuids = [request_uuid]
        self._save_state(state)
        raise Stage0Stop("technical_stop", state.stop_reason) from exc

    def _load_state(self) -> RunState:
        raw = _read_json(self.state_path)
        if not raw:
            return RunState()
        return RunState(
            status=raw.get("status") or "running",
            spent_rub=float(raw.get("spent_rub") or 0),
            completed_ids=list(raw.get("completed_ids") or []),
            stop_reason=raw.get("stop_reason"),
            open_request_uuids=list(raw.get("open_request_uuids") or []),
        )

    def _save_state(self, state: RunState) -> None:
        _write_json(
            self.state_path,
            {
                "status": state.status,
                "spent_rub": round(state.spent_rub, 6),
                "completed_ids": state.completed_ids,
                "stop_reason": state.stop_reason,
                "open_request_uuids": state.open_request_uuids,
            },
        )


def run_canned_checks() -> None:
    source = (
        "4.3.2. Ежедневное обслуживание\n"
        "Контекст: Автолифт › 4.3.2\n"
        "Ежедневное обслуживание занимает 25 мин.\n"
    )
    messages = build_quote_messages(source + " текст {не поле}", "Сколько минут?")
    if QUOTE_SCHEMA not in messages[1]["content"] or "{не поле}" not in messages[1]["content"]:
        raise AssertionError("Шаблон JSON собран неверно")

    accepted, rejected = classify_quotes(
        {"quotes": [{"section": "4.3.2", "quote": "Контекст: Автолифт › 4.3.2"}]},
        source,
    )
    if accepted or not rejected or rejected[0]["reason"] != "context_line":
        raise AssertionError("Строка «Контекст:» должна быть отклонена")

    accepted, rejected = classify_quotes(
        {"quotes": [{"section": "4.3.2", "quote": "Ежедневное обслуживание занимает 25 мин."}]},
        source,
    )
    if len(accepted) != 1 or rejected:
        raise AssertionError("Точная цитата из рабочего текста должна быть принята")

    prohibition_source = (
        "При техническом обслуживании запрещается:\n\n"
        "производить смазку и очистку работающего двигателя;\n"
    )
    accepted, rejected = classify_quotes(
        {"quotes": [{"section": "4.2.2", "quote": "производить смазку и очистку работающего двигателя;"}]},
        prohibition_source,
    )
    if rejected or "запрещается" not in quote_answer_text(accepted):
        raise AssertionError("Пункт запрета должен показываться вместе со строкой «запрещается»")

    if answer_covers_question(
        "Следует ли смывать моющий раствор со стен фургона после обработки?",
        "Промыть стены моющим раствором (50 мл Магос Унидем на 10 л теплой воды).",
    ):
        raise AssertionError("Цитата без ответа на вопрос да/нет не должна считаться ответом")

    truncated = parse_quote_response('{"quotes":[]}', "length")
    if truncated.valid or truncated.reason != "truncated":
        raise AssertionError("Обрезанный ответ должен считаться нарушенной структурой")

    if facts_ok([], "любой ответ") is not None:
        raise AssertionError("Пустой список фактов не должен участвовать в сравнении")

    if can_pay(44.9, 0.2):
        raise AssertionError("Проверка предела 45 ₽ не остановила следующий вызов")

    questions = [
        {"id": "c001", "question": "Сколько минут?", "facts": ["25 мин"]},
        {"id": "c002", "question": "Когда?", "facts": ["весной"]},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        report_dir = Path(tmp)

        def boom(_qid: str, _messages: list[dict[str, str]]) -> QuoteCallResult:
            raise ConnectionError("сбой связи")

        engine = Stage0Engine(
            questions=questions,
            source=source,
            report_dir=report_dir,
            quote_call=boom,
            rag_call=lambda _qid: RagCallResult("25 мин", "ok", None, False, 0.01, "rag", 1.0),
            quote_reserve=lambda _messages: 0.1,
            rag_reserve=lambda _question: 0.1,
        )
        try:
            engine.run()
            raise AssertionError("Сбой связи должен остановить прогон")
        except Stage0Stop as exc:
            if exc.status != "technical_stop":
                raise
        if load_completed_rows(report_dir / JSONL_NAME):
            raise AssertionError("Сбой связи не должен записывать вопрос как проигранный")

        calls = {"quote": 0, "rag": 0}

        def quote_ok(qid: str, _messages: list[dict[str, str]]) -> QuoteCallResult:
            calls["quote"] += 1
            if qid == "c001":
                content = json.dumps(
                    {"quotes": [{"section": "4.3.2", "quote": "Ежедневное обслуживание занимает 25 мин."}], "not_found": False},
                    ensure_ascii=False,
                )
                return QuoteCallResult(content, "stop", 0.02, "q1", 2.0)
            return QuoteCallResult('{"quotes": [', "length", 0.02, "q2", 2.0)

        def rag_ok(qid: str) -> RagCallResult:
            calls["rag"] += 1
            answer = "25 мин" if qid == "c001" else "весной"
            return RagCallResult(answer, "ok", None, False, 0.01, "r-" + qid, 1.0)

        engine = Stage0Engine(
            questions=questions,
            source=source,
            report_dir=report_dir,
            quote_call=quote_ok,
            rag_call=rag_ok,
            quote_reserve=lambda _messages: 0.1,
            rag_reserve=lambda _question: 0.1,
        )
        summary = engine.run()
        if calls != {"quote": 2, "rag": 2}:
            raise AssertionError("После сбоя связи готовые вопросы не должны оплачиваться повторно неверно")
        rows = load_completed_rows(report_dir / JSONL_NAME)
        if len(rows) != 2 or rows[1]["invalid_structure"] is not True or rows[1]["facts_quote"] is not False:
            raise AssertionError("Обрезанный ответ должен стать непройденным вопросом")
        if summary["processed"] != 2:
            raise AssertionError("Консервный прогон должен обработать оба вопроса")

    with tempfile.TemporaryDirectory() as tmp:
        report_dir = Path(tmp)
        called = {"n": 0}

        def quote_paid(_qid: str, _messages: list[dict[str, str]]) -> QuoteCallResult:
            called["n"] += 1
            return QuoteCallResult("{}", "stop", 0.01, "q", 1.0)

        engine = Stage0Engine(
            questions=[{"id": "b001", "question": "Сколько минут?", "facts": ["25 мин"]}],
            source=source,
            report_dir=report_dir,
            quote_call=quote_paid,
            rag_call=lambda _qid: RagCallResult("25 мин", "ok", None, False, 0.01, "r", 1.0),
            quote_reserve=lambda _messages: 0.2,
            rag_reserve=lambda _question: 0.2,
        )
        state = {
            "status": "running",
            "spent_rub": 44.9,
            "completed_ids": [],
            "stop_reason": None,
            "open_request_uuids": [],
        }
        _write_json(report_dir / STATE_NAME, state)
        # spent is recomputed from jsonl, so seed a finished dummy cost via a completed row of another id
        _append_jsonl(
            report_dir / JSONL_NAME,
            {
                "id": "seed",
                "facts": ["x"],
                "facts_quote": True,
                "facts_rag": True,
                "accepted_quotes": [],
                "rejected_quotes": [],
                "quote_answer": "",
                "quote_cost_rub": 44.9,
                "rag_cost_rub": 0.0,
            },
        )
        try:
            engine.run()
            raise AssertionError("Предел расхода должен остановить прогон до вызова")
        except Stage0Stop as exc:
            if exc.status != "budget_stop":
                raise
        if called["n"] != 0:
            raise AssertionError("При пределе расхода платный вызов не должен выполняться")


def ledger_cost(request_log, request_uuid: str) -> float:
    with request_log._connect() as conn:
        row = conn.execute(
            """
            SELECT COALESCE(SUM(COALESCE(cost_rub, budget_amount_rub, reserved_rub)), 0) AS cost
            FROM spend_ledger WHERE request_uuid=?
            """,
            (request_uuid,),
        ).fetchone()
    return float(row["cost"] or 0)


def quote_reserve_rub(settings, prices, messages: list[dict[str, str]]) -> float:
    return prices.reserve(
        kind="generate",
        model=settings.LLM_MODEL,
        payload={"messages": messages, "max_completion_tokens": QUOTE_MAX_TOKENS},
        safety_factor=settings.PRICE_SAFETY_FACTOR,
    )


def rag_reserve_rub(settings, prices, question: str) -> float:
    embed = prices.reserve(
        kind="embed_retrieval",
        model=settings.EMBEDDING_MODEL,
        payload={"input": [question]},
        safety_factor=settings.PRICE_SAFETY_FACTOR,
    )
    prompt = ("фрагмент " * 800)[: settings.CONTEXT_MAX_CHARS] + "\n" + question
    generate = prices.reserve(
        kind="generate",
        model=settings.LLM_MODEL,
        payload={
            "messages": [
                {
                    "role": "system",
                    "content": "Ты - полезный AI ассистент, который отвечает на вопросы на основе предоставленного контекста.",
                },
                {"role": "user", "content": prompt},
            ],
            "max_completion_tokens": settings.LLM_MAX_TOKENS,
        },
        safety_factor=settings.PRICE_SAFETY_FACTOR,
    )
    normalize = prices.reserve(
        kind="normalize",
        model=settings.NORMALIZER_MODEL,
        payload={
            "messages": [{"role": "user", "content": question}],
            "max_completion_tokens": settings.NORMALIZER_MAX_TOKENS,
        },
        safety_factor=settings.PRICE_SAFETY_FACTOR,
    )
    return embed + generate + normalize


def _print_summary(summary: dict[str, Any]) -> None:
    print(
        "этап 0: {processed}/100, факты цитат {quote_facts}/{scored}, "
        "факты RAG {rag_facts}/{scored}, неточных в ответах {inexact_in_answers}, "
        "отклонено {rejected_quotes}, расход {spent_rub:.4f} ₽, пройден={passed}".format(**summary)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="только консервные проверки, без платных вызовов")
    args = parser.parse_args(argv)

    run_canned_checks()
    print("консервные проверки правила 15 пройдены")
    if args.check:
        return 0

    from assistant_api.context import RequestContext
    from assistant_api.llm_client import LLMError
    from assistant_api.normalization.history import DialogMemory
    from assistant_api.pricing import PriceBook
    from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
    from assistant_api.rag_pipeline import RAGPipeline
    from assistant_api.request_log import RequestLog
    from assistant_api.settings import load_settings

    settings = load_settings(
        cli_overrides={
            "QA_LAYER_ENABLED": "false",
            "QA_MODE": "off",
            "EXACT_CACHE_ENABLED": "false",
            "SEMANTIC_CACHE_ENABLED": "false",
        }
    )
    if settings.QA_LAYER_ENABLED or settings.QA_MODE != "off":
        raise SystemExit("Этап 0 не запущен: слой Q-A должен быть выключен")
    if settings.EXACT_CACHE_ENABLED or settings.SEMANTIC_CACHE_ENABLED:
        raise SystemExit("Этап 0 не запущен: оба старых кеша должны быть выключены")

    questions = load_dev2()
    source = load_manual_working_text(settings.data_file())
    prices = PriceBook()
    report_dir = REPORT_DIR
    report_dir.mkdir(parents=True, exist_ok=True)

    try:
        with ProcessLock(settings.data_dir(), "stage0"):
            pipeline = RAGPipeline(settings=settings)
            request_log = pipeline.request_log or RequestLog(settings)
            client = pipeline.llm_client
            request_no = {"n": 0}

            def next_no() -> int:
                request_no["n"] += 1
                return request_no["n"]

            def quote_call(qid: str, messages: list[dict[str, str]]) -> QuoteCallResult:
                context = RequestContext(
                    request_no=next_no(),
                    session_id=f"stage0:{qid}:quote",
                    source="eval",
                )
                request_log.create_request(context, questions_by_id[qid]["question"])
                started = time.perf_counter()
                try:
                    result = client.chat(
                        messages,
                        kind="generate",
                        max_completion_tokens=QUOTE_MAX_TOKENS,
                        response_format={"type": "json_object"},
                        request_uuid=context.request_uuid,
                        origin=context.origin,
                    )
                except LLMError as exc:
                    elapsed = round((time.perf_counter() - started) * 1000, 3)
                    cost = ledger_cost(request_log, context.request_uuid)
                    request_log.finalize(
                        context,
                        {
                            "status": exc.status,
                            "answer": "",
                            "answer_source": "none",
                            "error_code": exc.error_code,
                            "error_type": exc.error_type,
                            "error_message": str(exc),
                            "total_ms": elapsed,
                        },
                    )
                    if exc.error_type == "LengthLimit":
                        return QuoteCallResult("", "length", cost, context.request_uuid, elapsed, "LengthLimit")
                    stop = Stage0Stop("technical_stop", str(exc))
                    stop.request_uuid = context.request_uuid  # type: ignore[attr-defined]
                    raise stop from exc
                elapsed = round((time.perf_counter() - started) * 1000, 3)
                cost = ledger_cost(request_log, context.request_uuid)
                request_log.finalize(
                    context,
                    {
                        "status": "ok",
                        "answer": result.content,
                        "answer_source": "none",
                        "finish_reason": result.finish_reason,
                        "total_ms": elapsed,
                    },
                )
                return QuoteCallResult(
                    result.content,
                    result.finish_reason,
                    cost,
                    context.request_uuid,
                    elapsed,
                )

            def rag_call(qid: str) -> RagCallResult:
                context = RequestContext(
                    request_no=next_no(),
                    session_id=f"stage0:{qid}:rag",
                    source="eval",
                    memory=DialogMemory(settings),
                )
                started = time.perf_counter()
                result = pipeline.query(
                    questions_by_id[qid]["question"],
                    use_cache=False,
                    context=context,
                )
                elapsed = float(result.get("total_ms") or round((time.perf_counter() - started) * 1000, 3))
                request_uuid = result.get("request_uuid") or context.request_uuid
                return RagCallResult(
                    answer=result.get("answer") or "",
                    status=result.get("status") or "error",
                    error_code=result.get("error_code"),
                    from_cache=bool(result.get("from_cache")),
                    cost_rub=ledger_cost(request_log, request_uuid),
                    request_uuid=request_uuid,
                    elapsed_ms=elapsed,
                )

            questions_by_id = {item["id"]: item for item in questions}
            engine = Stage0Engine(
                questions=questions,
                source=source,
                report_dir=report_dir,
                quote_call=quote_call,
                rag_call=rag_call,
                quote_reserve=lambda messages: quote_reserve_rub(settings, prices, messages),
                rag_reserve=lambda question: rag_reserve_rub(settings, prices, question),
                extra_spent=lambda uuids: sum(ledger_cost(request_log, item) for item in uuids),
            )
            try:
                summary = engine.run()
            except Stage0Stop as exc:
                print(exc.reason)
                rows = load_completed_rows(report_dir / JSONL_NAME)
                spent = sum(float(row.get("quote_cost_rub") or 0) + float(row.get("rag_cost_rub") or 0) for row in rows)
                summary = summarize(rows, spent, exc.status, source)
                (report_dir / SUMMARY_NAME).write_text(render_summary(summary, rows), encoding="utf-8")
                _print_summary(summary)
                return 3 if exc.status == "technical_stop" else 2
            _print_summary(summary)
            return 0 if summary["passed"] else 1
    except DataDirectoryLocked as exc:
        print(exc)
        return 75


if __name__ == "__main__":
    raise SystemExit(main())
