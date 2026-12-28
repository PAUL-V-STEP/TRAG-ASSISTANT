"""Проверка фактов v2 (ТЗ 1.4.12, 5.10.4 п. 3); перенесена из слоя Q-A без изменений в 1.6.0."""

from __future__ import annotations

import re
import unicodedata

from assistant_api.normalization.canonicalizer import _token_pos, lemmatize_token
from assistant_api.normalization.text_clean import fold_yo, tokenize

FACT_MATCH_VERSION = "2"
_UNITS = ("м/с", "л/мин", "°c", "мин", "мл", "мес", "ч", "л", "%")
_NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")
_STOP = {
    "и", "в", "во", "на", "с", "со", "к", "по", "для", "от", "до", "из", "у", "о", "об",
    "а", "но", "или", "ли", "же", "бы", "как", "что", "не",
}


def fact_norm(s: str) -> str:
    t = unicodedata.normalize("NFKC", str(s)).replace("\u00a0", " ")
    t = t.replace("−", "-").replace("–", "-")
    t = re.sub(r"\s+", " ", t).lower()
    return t


def _norm_text(text: str) -> str:
    value = fold_yo(str(text or "")).lower()
    value = value.replace("−", "-").replace("–", "-").replace("°с", "°c")
    value = value.replace(",", ".")
    return value


def _measures(text: str) -> list[tuple[str, str | None]]:
    norm = _norm_text(text)
    found = []
    for match in _NUMBER.finditer(norm):
        tail = norm[match.end():]
        unit = None
        stripped = tail.lstrip()
        for candidate in _UNITS:
            if stripped.startswith(candidate):
                unit = candidate
                break
        number = match.group(0).replace(",", ".")
        found.append((number, unit))
    return found


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", str(text or ""))
    items = []
    for part in parts:
        items.extend(re.split(r"(?:^|\n)\s*(?:[-*]|\d+[.)])\s+", part))
    return [item for item in items if item.strip()]


def _lemmas(text: str) -> set[str]:
    found = set()
    for token in tokenize(fold_yo(text or "")):
        low = fold_yo(token).lower()
        if low in _STOP or _NUMBER.fullmatch(low) or low in _UNITS or low in {"°c", "c"}:
            continue
        if _token_pos(token) in {"PREP", "CONJ", "PRCL", "INTJ"}:
            continue
        found.add(lemmatize_token(token))
    return found


def fact_found(fact: str, answer: str) -> bool:
    answer_measures = _measures(answer)
    for number, unit in _measures(fact):
        if unit:
            if (number, unit) not in answer_measures:
                return False
        elif not any(item[0] == number for item in answer_measures):
            return False
    needed = _lemmas(fact)
    if not needed:
        return True
    return any(needed <= _lemmas(sentence) for sentence in _sentences(answer))


def facts_found(facts: list, answer: str) -> bool:
    return all(fact_found(str(fact), answer) for fact in facts)


def facts_strict(facts: list, answer: str) -> bool:
    answer_norm = fact_norm(answer)
    return all(fact_norm(str(fact)) in answer_norm for fact in facts)
