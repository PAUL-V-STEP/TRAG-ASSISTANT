"""Текст вопроса для embedding Q-A (ТЗ 1.4.11, 5.12)."""

from __future__ import annotations

import re

POLITE = (
    "не могли бы вы",
    "будьте добры",
    "скажите пожалуйста",
    "подскажите пожалуйста",
    "пожалуйста",
    "подскажите",
    "скажите",
)


def embedding_text(text: str, settings=None) -> str:
    """Снимает вежливые обороты и сохраняет исходный порядок слов, регистр и пунктуацию.

    Замена синонимов и разбор на леммы на DEV увеличили расстояние до записей,
    поэтому в embedding уходит почти исходный standalone.
    """
    del settings
    cleaned = text or ""
    for phrase in sorted(POLITE, key=len, reverse=True):
        cleaned = re.sub(re.escape(phrase), " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,")
    return cleaned or (text or "").strip()
