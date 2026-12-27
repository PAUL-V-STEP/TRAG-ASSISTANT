"""Разметка рабочего текста: предложения, пункты списков и вводные строки."""

from __future__ import annotations

import re
from dataclasses import dataclass

from assistant_api.norms.text import CONTEXT_PREFIX, working_text

_HEADING = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+\S|[А-ЯЁA-Z0-9 «»\"'().,—–-]{3,})$")
_SENTENCE_END = re.compile(r"[.!?]\s+")


@dataclass(frozen=True)
class Span:
    kind: str
    start: int
    end: int
    text: str
    lead_in_starts: tuple[int, ...] = ()


@dataclass(frozen=True)
class Markup:
    text: str
    spans: tuple[Span, ...]

    def lead_ins(self) -> tuple[Span, ...]:
        return tuple(span for span in self.spans if span.kind == "lead_in")

    def items(self) -> tuple[Span, ...]:
        return tuple(span for span in self.spans if span.kind == "item")


def _lines(text: str) -> list[tuple[int, int, str]]:
    rows: list[tuple[int, int, str]] = []
    offset = 0
    for line in text.split("\n"):
        rows.append((offset, offset + len(line), line))
        offset += len(line) + 1
    return rows


def _is_context(line: str) -> bool:
    return line.startswith(CONTEXT_PREFIX)


def _is_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped or _is_context(stripped):
        return False
    if stripped.endswith((";", ",", ":")):
        return False
    letters = [char for char in stripped if char.isalpha()]
    if len(letters) >= 3 and all(char.isupper() for char in letters):
        return True
    return bool(re.match(r"^\d+(?:\.\d+)*\.?\s+\S", stripped)) and len(stripped) <= 120


def _lead_in_on_line(start: int, line: str) -> tuple[int, int, str] | None:
    stripped = line.rstrip()
    if not stripped.endswith(":") or stripped.endswith(";"):
        return None
    if _is_context(stripped) or _is_heading(stripped):
        return None
    cut = 0
    for match in _SENTENCE_END.finditer(stripped):
        cut = match.end()
    piece = stripped[cut:]
    if not piece.endswith(":"):
        return None
    lead_start = start + cut
    return lead_start, lead_start + len(piece), piece


def _next_content(rows: list[tuple[int, int, str]], index: int) -> int | None:
    cursor = index + 1
    while cursor < len(rows):
        line = rows[cursor][2]
        if line.strip() and not _is_context(line):
            return cursor
        cursor += 1
    return None


def _looks_like_item(line: str) -> bool:
    stripped = line.strip()
    return bool(stripped) and (stripped.endswith(";") or stripped.endswith("."))


def markup_working_text(source: str) -> Markup:
    text = working_text(source)
    rows = _lines(text)
    spans: list[Span] = []
    lead_stack: list[int] = []
    index = 0
    while index < len(rows):
        start, end, line = rows[index]
        stripped = line.strip()
        if not stripped or _is_context(line) or _is_heading(line):
            if _is_heading(line):
                lead_stack.clear()
            index += 1
            continue
        lead = _lead_in_on_line(start, line)
        following = _next_content(rows, index)
        if lead and following is not None and _looks_like_item(rows[following][2]):
            lead_stack.append(lead[0])
            spans.append(Span("lead_in", lead[0], lead[1], lead[2], tuple(lead_stack[:-1])))
            index += 1
            item_index = following
            previous_semicolon = False
            first = True
            while item_index < len(rows):
                item_start, item_end, item_line = rows[item_index]
                item = item_line.strip()
                if not item or _is_context(item_line):
                    item_index += 1
                    continue
                if _is_heading(item_line):
                    break
                nested = _lead_in_on_line(item_start, item_line)
                next_item = _next_content(rows, item_index)
                if nested and next_item is not None and _looks_like_item(rows[next_item][2]):
                    break
                if item.endswith(";"):
                    spans.append(
                        Span("item", item_start, item_start + len(item_line.rstrip()), item_line.rstrip(), tuple(lead_stack))
                    )
                    previous_semicolon = True
                    first = False
                    item_index += 1
                    continue
                if item.endswith(".") and (previous_semicolon or first):
                    spans.append(
                        Span("item", item_start, item_start + len(item_line.rstrip()), item_line.rstrip(), tuple(lead_stack))
                    )
                    item_index += 1
                    break
                break
            if lead_stack:
                lead_stack.pop()
            index = item_index
            continue
        spans.append(Span("sentence", start, start + len(line.rstrip()), line.rstrip()))
        index += 1
    return Markup(text, tuple(spans))
