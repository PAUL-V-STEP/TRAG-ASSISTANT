"""Кандидаты противоречий. Модель получает короткий список, не весь документ."""

from __future__ import annotations

import re
from typing import Any

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
_WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z0-9-]+")
_TITLE_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?\s*(.*)$")
_MARK_RE = re.compile(r"\b(?:[A-ZА-Я]{1,}\d+[A-ZА-Я0-9-]*|[A-ZА-Я]+-\d+)\b")


def conflict_candidates(cleaned: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    found.extend(_number_candidates(cleaned))
    found.extend(_title_candidates(cleaned))
    found.extend(_mark_candidates(cleaned))
    return found


def _number_candidates(cleaned: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, str]]] = {}
    for row in cleaned:
        text = str(row.get("text") or "")
        words = list(_WORD_RE.finditer(text))
        for match in _NUMBER_RE.finditer(text):
            before = [item.group() for item in words if item.end() <= match.start()][-3:]
            after = [item.group() for item in words if item.start() >= match.end()][:3]
            key = " ".join(before + after).casefold()
            if len(key) < 3:
                continue
            groups.setdefault(key, []).append(
                {"id": str(row.get("id")), "quote": _window(text, match.start(), match.end()), "number": match.group()}
            )
    rows = []
    for key, hits in groups.items():
        numbers = {item["number"] for item in hits}
        ids = {item["id"] for item in hits}
        if len(numbers) < 2 or len(ids) < 2:
            continue
        rows.append({"kind": "number", "key": key, "items": hits[:4]})
    return rows


def _title_candidates(cleaned: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, str]]] = {}
    for row in cleaned:
        if row.get("kind") != "heading":
            continue
        text = str(row.get("text") or "").strip()
        match = _TITLE_RE.match(text)
        title = (match.group(2) if match else text).strip().casefold()
        number = match.group(1) if match else ""
        if not title:
            continue
        groups.setdefault(title, []).append({"id": str(row.get("id")), "quote": text, "number": number})
    rows = []
    for title, hits in groups.items():
        numbers = {item["number"] for item in hits if item["number"]}
        if len(hits) < 2 or len(numbers) < 2:
            continue
        rows.append({"kind": "title", "key": title, "items": hits[:4]})
    return rows


def _mark_candidates(cleaned: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, str]]] = {}
    for row in cleaned:
        text = str(row.get("text") or "")
        for match in _MARK_RE.finditer(text):
            window = text[max(0, match.start() - 40): match.start()] + " " + text[match.end(): match.end() + 40]
            nearby = _NUMBER_RE.search(window)
            groups.setdefault(match.group(), []).append(
                {
                    "id": str(row.get("id")),
                    "quote": _window(text, match.start(), match.end()),
                    "number": nearby.group() if nearby else "",
                }
            )
    rows = []
    for mark, hits in groups.items():
        numbers = {item["number"] for item in hits if item["number"]}
        ids = {item["id"] for item in hits}
        if len(ids) < 2 or len(numbers) < 2:
            continue
        rows.append({"kind": "mark", "key": mark, "items": hits[:4]})
    return rows


def _window(text: str, start: int, end: int) -> str:
    left = max(0, start - 40)
    right = min(len(text), end + 40)
    while left > 0 and not text[left - 1].isspace():
        left -= 1
    while right < len(text) and not text[right:right + 1].isspace():
        right += 1
    return " ".join(text[left:right].split())
