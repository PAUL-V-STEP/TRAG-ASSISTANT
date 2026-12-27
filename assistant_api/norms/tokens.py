"""Объём текста для порогов ТЗ. Резерв денег этот модуль не считает."""

from __future__ import annotations

from functools import lru_cache

import tiktoken


@lru_cache(maxsize=1)
def _encoding():
    return tiktoken.get_encoding("o200k_base")


def count_tokens(text: str) -> int:
    """Одна функция для рабочего текста и норм: tiktoken, o200k_base."""
    return len(_encoding().encode(text or ""))
