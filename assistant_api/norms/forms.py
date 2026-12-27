"""Приведение формулировки вопроса по правилу Т-5."""

from __future__ import annotations

import re

_PROTECTED = re.compile(
    r"−\d+(?:[.,]\d+)?"
    r"|-\d+(?:[.,]\d+)?"
    r"|\d+(?:[.,]\d+)+"
    r"|\d+"
    r"|[0-9A-Za-zА-Яа-яЁё]+(?:-[0-9A-Za-zА-Яа-яЁё]+)+"
)
_PUNCT = re.compile(r"[^\w\s]+", re.UNICODE)


def normalize_form(text: str) -> str:
    """Регистр, пробелы, знаки и «ё». Знаки внутри чисел и обозначений сохраняются."""
    source = (text or "").replace("ё", "е").replace("Ё", "Е")
    held: list[str] = []

    def _hold(match: re.Match[str]) -> str:
        held.append(match.group(0))
        return f"zzhold{len(held) - 1}zz"

    protected = _PROTECTED.sub(_hold, source)
    stripped = _PUNCT.sub(" ", protected)
    collapsed = " ".join(stripped.split()).casefold()

    def _restore(match: re.Match[str]) -> str:
        return held[int(match.group(1))].casefold().replace("ё", "е")

    return re.sub(r"zzhold(\d+)zz", _restore, collapsed)


def forms_match(left: str, right: str) -> bool:
    return normalize_form(left) == normalize_form(right) and normalize_form(left) != ""
