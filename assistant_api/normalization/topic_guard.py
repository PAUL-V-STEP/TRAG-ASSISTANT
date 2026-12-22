"""Инварианты темы rewrite и fallback (ТЗ 1.4.11, 5.7 п. 11–14)."""

from __future__ import annotations

import re

from assistant_api.normalization.canonicalizer import canonicalize
from assistant_api.normalization.intent_rules import detect_intent
from assistant_api.normalization.text_clean import clean_text, content_numbers, tokenize

TOPIC_GUARD_VERSION = "2"
_LEVEL_RE = re.compile(r"(?<![\w-])(ЕО|ТО-1|ТО-2|СО)(?![\w-])")
_LEVEL_NO_RE = re.compile(r"(?:техобслуживани|техническо\w*\s+обслуживани)\w*\s*(?:№|No)\s*([12])(?![\w.,]*\d)", re.I)
_NEGATION = {"не", "нельзя", "без", "кроме", "только"}
_SLOT_FIELDS = ("node", "operation", "part", "parameter", "condition", "period")


def extract_slots(text: str, settings=None) -> dict:
    text = clean_text(text or "")
    entities = canonicalize(text, settings=settings)["entities"]
    levels = set(_LEVEL_RE.findall(text))
    levels.update(f"ТО-{number}" for number in _LEVEL_NO_RE.findall(text))
    if entities.maintenance_level:
        levels.add(entities.maintenance_level)
    tokens = set(tokenize(text or ""))
    return {
        "levels": sorted(levels),
        "node": entities.node,
        "operation": entities.operation,
        "part": entities.part,
        "parameter": entities.parameter,
        "condition": entities.condition,
        "period": entities.period,
        "numbers": sorted(set(content_numbers(text))),
        "negation": bool(tokens & _NEGATION),
        "enumeration": text.count(",") + text.count(";"),
    }


def topic_changed(original: str, standalone: str, settings=None, *, fallback: bool = False) -> bool:
    """True, если standalone потерял или заменил слот исходного вопроса."""
    before = extract_slots(original, settings)
    after = extract_slots(standalone, settings)
    before_levels = set(before["levels"])
    after_levels = set(after["levels"])
    if before_levels and not before_levels.issubset(after_levels):
        return True
    if before_levels and after_levels - before_levels:
        return True
    for field in _SLOT_FIELDS:
        if before[field] and before[field] != after[field]:
            return True
    if set(before["numbers"]) != set(after["numbers"]) and (before["numbers"] or not fallback):
        if set(before["numbers"]) - set(after["numbers"]):
            return True
        if not fallback and set(after["numbers"]) - set(before["numbers"]):
            return True
    if not fallback:
        if before["negation"] != after["negation"]:
            return True
        if before["enumeration"] >= 2 and after["enumeration"] + 1 < before["enumeration"]:
            return True
    return False


def intent_changed(original: str, standalone: str) -> bool:
    """True, если правила определили intent исходного вопроса и standalone его сменил."""
    before, _ = detect_intent(original)
    if before == "other":
        return False
    after, _ = detect_intent(standalone)
    return after != before
