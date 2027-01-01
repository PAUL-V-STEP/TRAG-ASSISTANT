"""Окна фрагментов внутри одного параграфа."""

from __future__ import annotations

import re
from typing import Any

_WORD_RE = re.compile(r"\S+")
_SENTENCE_RE = re.compile(r".+?(?:[.!?…](?:\s+|$)|$)", re.S)


def paragraph_groups(cleaned: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    for row in cleaned:
        kind = str(row.get("kind") or "")
        if not groups or kind in {"heading", "item", "lead_in", "table"}:
            groups.append({"ids": [str(row.get("id"))], "text": str(row.get("text") or "")})
            continue
        groups[-1]["ids"].append(str(row.get("id")))
        groups[-1]["text"] = f"{groups[-1]['text']} {row.get('text') or ''}".strip()
    return groups


def term_fragments(term: str, cleaned: list[dict[str, Any]], context_bytes: int = 400) -> list[dict[str, str]]:
    needle = " ".join(str(term or "").split())
    if not needle:
        return []
    found: list[dict[str, str]] = []
    for group in paragraph_groups(cleaned):
        hits = _hits(group["text"], needle)
        if not hits:
            continue
        windows = _windows(group["text"], hits, context_bytes)
        for window in windows:
            found.append({"id": group["ids"][0], "text": window})
            if len(found) >= 2:
                return found
    return found


def _hits(text: str, term: str) -> list[tuple[int, int]]:
    pattern = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.IGNORECASE)
    return [(match.start(), match.end()) for match in pattern.finditer(text)]


def _windows(text: str, hits: list[tuple[int, int]], limit: int) -> list[str]:
    if _size(text) <= limit:
        return [text]
    windows: list[str] = []
    covered_until = -1
    for start, end in hits:
        if start < covered_until:
            continue
        sentence = _sentence_around(text, start, end)
        if sentence and _size(sentence) <= limit:
            windows.append(sentence)
            covered_until = text.find(sentence) + len(sentence)
        else:
            window, right = _expand(text, start, end, limit)
            windows.append(window)
            covered_until = right
        if len(windows) >= 2:
            break
    return windows


def _sentence_around(text: str, start: int, end: int) -> str:
    for match in _SENTENCE_RE.finditer(text):
        if match.start() <= start and end <= match.end():
            return match.group().strip()
    return ""


def _expand(text: str, start: int, end: int, limit: int) -> tuple[str, int]:
    left = start
    right = end
    grow_left = True
    while True:
        progressed = False
        if grow_left and left > 0:
            next_left = _word_left(text, left)
            if next_left < left and _size(text[next_left:right]) <= limit:
                left = next_left
                progressed = True
            elif left == 0:
                grow_left = False
        if (not grow_left or not progressed) and right < len(text):
            next_right = _word_right(text, right)
            if next_right > right and _size(text[left:next_right]) <= limit:
                right = next_right
                progressed = True
        if left == 0:
            grow_left = False
        if right == len(text) and left > 0 and _size(text[_word_left(text, left):right]) <= limit:
            left = _word_left(text, left)
            progressed = True
        if not progressed:
            break
        grow_left = not grow_left if left > 0 and right < len(text) else grow_left
    return text[left:right].strip(), right


def _word_left(text: str, index: int) -> int:
    cursor = index
    while cursor > 0 and text[cursor - 1].isspace():
        cursor -= 1
    while cursor > 0 and not text[cursor - 1].isspace():
        cursor -= 1
    return cursor


def _word_right(text: str, index: int) -> int:
    cursor = index
    while cursor < len(text) and text[cursor].isspace():
        cursor += 1
    while cursor < len(text) and not text[cursor].isspace():
        cursor += 1
    return cursor


def _size(text: str) -> int:
    return len(text.encode("utf-8"))
