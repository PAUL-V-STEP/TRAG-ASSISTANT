"""Кавычки: пары разных видов приводятся к «ёлочкам»."""

from __future__ import annotations

_QUOTE_CHARS = set("\"'«»“”„‘’‚")
_OPENERS = {
    '"': _QUOTE_CHARS,
    "'": _QUOTE_CHARS,
    "«": _QUOTE_CHARS - {"«"},
    "“": _QUOTE_CHARS - {"“"},
    "„": _QUOTE_CHARS - {"„"},
    "‘": _QUOTE_CHARS - {"‘"},
    "‚": _QUOTE_CHARS - {"‚"},
}


def normalize_quotes(text: str) -> str:
    out: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        closers = _OPENERS.get(char)
        if closers:
            close_at = _find_close(text, index + 1, closers)
            if close_at is not None:
                inner = normalize_quotes(text[index + 1:close_at])
                out.append("«" + inner + "»")
                index = close_at + 1
                continue
        out.append(char)
        index += 1
    return "".join(out)


def quotes_unbalanced(text: str) -> bool:
    normalized = normalize_quotes(text)
    if normalized.count("«") != normalized.count("»"):
        return True
    return any(char in _QUOTE_CHARS and char not in "«»" for char in normalized)


def _find_close(text: str, start: int, closers: set[str]) -> int | None:
    for index in range(start, len(text)):
        if text[index] in closers:
            return index
    return None
