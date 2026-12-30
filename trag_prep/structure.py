"""Сборка структуры и предварительного текста с временными названиями."""

from __future__ import annotations

import re
from typing import Any

_NUMBER_RE = re.compile(r"^(\d+(?:\.\d+)*)")


def build_sections(
    elements: list[dict[str, Any]],
    document: dict[str, Any],
    *,
    context_line: bool = True,
) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    titles: dict[str, str] = {}
    approved = document.get("approved_titles") or {}
    for element in elements:
        if element.get("number") and element["kind"] in {"heading", "item", "lead_in"}:
            current = _new_section(element, titles, approved)
            sections.append(current)
            if element["kind"] != "heading":
                current["blocks"].append(element)
            elif _heading_has_body(element):
                current["blocks"].append({**element, "text": _heading_body(element)})
            continue
        if current is None:
            current = {
                "number": "",
                "title": "ТЕКСТ БЕЗ ПАРАГРАФА",
                "temporary_title": True,
                "blocks": [],
                "source_ids": [],
            }
            sections.append(current)
        current["blocks"].append(element)
        current["source_ids"].extend(element["source_ids"])
    designation = str(document.get("designation") or document.get("title") or "")
    for section in sections:
        section["heading"] = _heading_line(section)
        section["context"] = (
            _context_line(section, titles, designation) if context_line and section["blocks"] else ""
        )
    return sections


def render_kb(sections: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for section in sections:
        block = [section["heading"]]
        if section.get("context"):
            block.append(section["context"])
        for item in section["blocks"]:
            text = item["text"].strip()
            if text:
                block.append(text)
        parts.append("\n\n".join(block))
    return "\n\n".join(parts) + ("\n" if parts else "")


def _new_section(element: dict[str, Any], titles: dict[str, str], approved: dict[str, str] | None = None) -> dict[str, Any]:
    number = str(element["number"])
    approved = approved or {}
    if number in approved:
        title = approved[number]
        temporary = False
    elif element["kind"] == "heading":
        title = _heading_title(element)
        temporary = False
    else:
        title = ""
        temporary = True
    titles[number] = title
    return {
        "number": number,
        "title": title,
        "temporary_title": temporary,
        "blocks": [],
        "source_ids": list(element["source_ids"]),
    }


def _heading_title(element: dict[str, Any]) -> str:
    text = element["text"]
    match = _NUMBER_RE.match(text)
    rest = text[match.end():].lstrip(" .") if match else text
    return rest


def _heading_has_body(element: dict[str, Any]) -> bool:
    return False


def _heading_body(element: dict[str, Any]) -> str:
    return element["text"]


def _heading_line(section: dict[str, Any]) -> str:
    title = str(section.get("title") or "").strip().upper()
    number = str(section.get("number") or "")
    if number and title:
        return f"{number} {title}"
    if number:
        return number
    return title


def _context_line(section: dict[str, Any], titles: dict[str, str], designation: str) -> str:
    parts = [designation] if designation else []
    number = str(section["number"])
    if number:
        bits = number.split(".")
        for index in range(1, len(bits) + 1):
            prefix = ".".join(bits[:index])
            label = str(titles.get(prefix) or "").strip()
            parts.append(f"{prefix} {label}".strip() if label else prefix)
    else:
        parts.append(str(section.get("title") or ""))
    return "Контекст: " + " › ".join(part for part in parts if part)
