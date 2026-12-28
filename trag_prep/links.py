"""Поиск ссылок внутри документа и на внешние источники."""

from __future__ import annotations

import re
from typing import Any

from trag_prep.errors import PrepError

_INTERNAL_RE = re.compile(
    r"(?:см\.\s*)?(?:[Пп]ункт\s+|[Пп]\.\s*)([0-9]+(?:\.[0-9]+)*|[А-ЯA-Z])",
)
_SECTION_RE = re.compile(r"раздел\s+([0-9]+(?:\.[0-9]+)*)", re.IGNORECASE)
_GOST_RE = re.compile(r"ГОСТ\s+[0-9]+(?:-[0-9]+)?")
_URL_RE = re.compile(r"https?://\S+")
_APP_RE = re.compile(r"Приложение\s+[0-9]+", re.IGNORECASE)


def find_links(
    sections: list[dict[str, Any]],
    chunks: list[dict[str, Any]],
    document: dict[str, Any],
    settings: dict[str, Any],
) -> list[dict[str, Any]]:
    known = {section["number"] for section in sections if section.get("number")}
    link_settings = settings.get("links") or {}
    found: list[dict[str, Any]] = []
    for chunk in chunks:
        text = chunk["text"]
        if link_settings.get("explicit", True):
            for match in list(_INTERNAL_RE.finditer(text)) + list(_SECTION_RE.finditer(text)):
                target = match.group(1)
                kind = "internal" if target in known or _step_target(target, sections) else "broken"
                if target.isalpha():
                    kind = "internal" if _step_target(target, sections) else "broken"
                found.append(_link(chunk, kind, target, match.group(0)))
        if link_settings.get("by_term", True):
            for section in sections:
                title = str(section.get("title") or "")
                if len(title) < 8 or section.get("temporary_title"):
                    continue
                body_lines = [
                    line for line in text.splitlines()
                    if not line.startswith("Контекст:") and line != section.get("heading")
                ]
                quote = next((line for line in body_lines if title.lower() in line.lower()), "")
                if quote and not _inside_section(chunk, str(section.get("number") or "")):
                    found.append(
                        _link(chunk, "by_term", section["number"], title, confirmed=False, quote=quote)
                    )
        external_kinds = set(link_settings.get("external") or [])
        if "standard" in external_kinds:
            for match in _GOST_RE.finditer(text):
                found.append(_link(chunk, "external", match.group(0), match.group(0), missing=True))
        if "url" in external_kinds:
            for match in _URL_RE.finditer(text):
                found.append(_link(chunk, "external", match.group(0), match.group(0), missing=False))
        if "document" in external_kinds:
            for name in document.get("missing_docs") or []:
                if name and name.lower() in text.lower():
                    found.append(_link(chunk, "external", name, name, missing=True))
            for match in _APP_RE.finditer(text):
                found.append(_link(chunk, "external", match.group(0), match.group(0), missing=True))
    broken = [row for row in found if row["kind"] == "broken"]
    if broken and link_settings.get("on_broken", "stop") == "stop":
        first = broken[0]
        target = str(first["target"])
        place = "шаг" if target.isalpha() else "раздел"
        raise PrepError(
            f"Ссылка ведёт на {place}, которого нет.",
            target,
            "исправить ссылку или открыть вопрос на экране «Решения»",
        )
    return found


def _inside_section(chunk: dict[str, Any], number: str) -> bool:
    if not number:
        return False
    for item in chunk.get("sections") or []:
        current = str(item)
        if current == number or current.startswith(number + "."):
            return True
    return False


def _step_target(target: str, sections: list[dict[str, Any]]) -> bool:
    if not target.isalpha():
        return False
    letter = target.upper()
    return any(
        item.get("kind") == "step" and item.get("step_letter") == letter
        for section in sections
        for item in section["blocks"]
    )


def _link(
    chunk: dict[str, Any],
    kind: str,
    target: str,
    label: str,
    *,
    confirmed: bool = True,
    missing: bool = False,
    quote: str = "",
) -> dict[str, Any]:
    row = {
        "chunk_id": chunk["chunk_id"],
        "position": chunk["position"],
        "kind": kind,
        "target": target,
        "label": label,
        "confirmed": confirmed,
        "missing": missing,
    }
    if quote:
        row["quote"] = quote
    return row
