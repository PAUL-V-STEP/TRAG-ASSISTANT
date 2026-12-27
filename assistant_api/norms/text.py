"""Рабочий текст редакции и контрольная сумма."""

from __future__ import annotations

import hashlib

GLOSSARY_HEADING = "ГЛОССАРИЙ И СИНОНИМЫ"
CONTEXT_PREFIX = "Контекст:"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def working_text(text: str) -> str:
    """Текст до заголовка глоссария. Сам заголовок в рабочий текст не входит."""
    lines = normalize_newlines(text).split("\n")
    kept: list[str] = []
    for line in lines:
        if line.strip() == GLOSSARY_HEADING:
            break
        kept.append(line)
    return "\n".join(kept).rstrip() + ("\n" if kept else "")


def context_line_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    offset = 0
    for line in text.split("\n"):
        end = offset + len(line)
        if line.startswith(CONTEXT_PREFIX):
            spans.append((offset, end))
        offset = end + 1
    return spans


def overlaps_context(text: str, start: int, end: int) -> bool:
    for left, right in context_line_spans(text):
        if start < right and end > left:
            return True
    return False
