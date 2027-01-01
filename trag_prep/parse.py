"""Разбор пунктов, списков, шагов и строк-продолжений."""

from __future__ import annotations

import re
from typing import Any

_NUMBER_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?(?=\s|$|[^\d.])")
_LIST_RE = re.compile(r"^(?:[-•–]\s*|-(?=\S))")
_STEP_RE = re.compile(r"^([А-ЯA-Z])\)\.?\s*")
_SENTENCE_END = (".", "!", "?", ";", ":")


def parse_paragraphs(
    paragraphs: list[dict[str, Any]],
    document: dict[str, Any],
) -> list[dict[str, Any]]:
    heading_rest_max = int(document.get("heading_rest_max", 80))
    elements: list[dict[str, Any]] = []
    for paragraph in paragraphs:
        if paragraph["empty"]:
            continue
        if paragraph.get("kind") == "table":
            elements.append(
                {
                    "id": paragraph["id"],
                    "source_ids": [paragraph["id"]],
                    "indexes": [paragraph["index"]],
                    "kind": "table",
                    "number": None,
                    "step_letter": None,
                    "text": paragraph["text"],
                    "table": paragraph.get("table") or {},
                }
            )
            continue
        text = paragraph["text"]
        kind, number = _classify(text, heading_rest_max)
        item = {
            "id": paragraph["id"],
            "source_ids": [paragraph["id"]],
            "indexes": [paragraph["index"]],
            "kind": kind,
            "number": number,
            "step_letter": _step_letter(text) if kind == "step" else None,
            "text": text,
        }
        if elements and _should_join(elements[-1], item, document.get("join_rules") or []):
            previous = elements[-1]
            previous.setdefault("parts", [previous["text"]])
            previous["parts"].append(text)
            previous["text"] = f"{previous['text']} {text}"
            previous["source_ids"].append(paragraph["id"])
            previous["indexes"].append(paragraph["index"])
            previous["joined"] = True
            continue
        elements.append(item)
    _mark_unrecognized(elements)
    _check_sequence(elements)
    return elements


def _classify(text: str, heading_rest_max: int) -> tuple[str, str | None]:
    if _STEP_RE.match(text):
        return "step", None
    if _LIST_RE.match(text):
        return "list_item", None
    match = _NUMBER_RE.match(text)
    if match:
        number = match.group(1)
        rest = text[match.end():].lstrip(" .")
        if not rest:
            return "heading", number
        if rest.endswith(":"):
            return "lead_in", number
        if len(rest) <= heading_rest_max and not rest.endswith(_SENTENCE_END):
            return "heading", number
        return "item", number
    return "body", None


def _should_join(previous: dict[str, Any], current: dict[str, Any], rules: list[dict]) -> bool:
    if current["kind"] != "body":
        return False
    text = current["text"]
    for rule in rules:
        when = rule.get("when")
        if when == "starts_with" and any(text.startswith(prefix) for prefix in rule.get("values", [])):
            return True
        if when == "previous_open":
            blocked = set(rule.get("unless_previous_kind") or [])
            if previous["kind"] in blocked:
                continue
            if previous["text"] and previous["text"][-1] not in _SENTENCE_END:
                return True
    return False


def _mark_unrecognized(elements: list[dict[str, Any]]) -> None:
    seen_section = False
    for item in elements:
        if item["kind"] in {"heading", "item", "lead_in"}:
            seen_section = True
            item["unrecognized"] = False
            continue
        item["unrecognized"] = not seen_section


def _step_letter(text: str) -> str | None:
    match = _STEP_RE.match(text)
    return match.group(1) if match else None


_STEP_LETTERS = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЭЮЯ"


def _check_sequence(elements: list[dict[str, Any]]) -> None:
    previous: tuple[int, ...] | None = None
    for item in elements:
        number = item.get("number")
        if not number:
            item["sequence_ok"] = True
            continue
        current = tuple(int(part) for part in number.split("."))
        ok = previous is None or current > previous
        item["sequence_ok"] = ok
        previous = current
    _check_step_sequence(elements)


def _check_step_sequence(elements: list[dict[str, Any]]) -> None:
    previous: str | None = None
    for item in elements:
        if item["kind"] in {"heading", "item", "lead_in", "list_item"}:
            previous = None
            item["step_sequence_ok"] = True
            continue
        if item["kind"] != "step":
            item["step_sequence_ok"] = True
            continue
        letter = item.get("step_letter")
        if previous is None:
            ok = True
        else:
            ok = (
                letter in _STEP_LETTERS
                and previous in _STEP_LETTERS
                and _STEP_LETTERS.index(letter) == _STEP_LETTERS.index(previous) + 1
            )
        item["step_sequence_ok"] = ok
        previous = letter
