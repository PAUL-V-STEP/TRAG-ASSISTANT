"""Подсчёт фактов H4. Прежний facts_found не используется и не меняется."""

from __future__ import annotations


def h4_facts_count(answer: str, facts: list[dict]) -> dict:
    """Пустой список фактов в сравнение не входит."""
    if not facts:
        return {"included": False, "found": 0, "total": 0}
    text = answer or ""
    found = 0
    for fact in facts:
        if _fact_in_answer(text, fact):
            found += 1
    return {"included": True, "found": found, "total": len(facts)}


def _fact_in_answer(answer: str, fact: dict) -> bool:
    variants = [fact.get("text") or ""] + list(fact.get("paraphrases") or [])
    haystack = answer.casefold().replace("ё", "е")
    matched = False
    for variant in variants:
        needle = str(variant).casefold().replace("ё", "е").strip()
        if needle and needle in haystack:
            matched = True
            break
    if not matched:
        return False
    required_not = "не" in (fact.get("text") or "").casefold().split()
    if required_not and " не " not in f" {haystack} ":
        return False
    ban_words = [str(item) for item in (fact.get("ban_words") or []) if str(item).strip()]
    if ban_words and not any(word.casefold() in haystack for word in ban_words):
        return False
    return True
