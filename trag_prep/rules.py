"""Правила очистки: проверка, применение, защита чисел и запретов."""

from __future__ import annotations

import re
import time
from typing import Any

from trag_prep.errors import PrepError
from trag_prep.quotes import normalize_quotes

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
_NEGATIONS = ("не", "нет", "без")
_TIMEOUT_S = 2.0


def numbers_of(text: str) -> list[str]:
    return _NUMBER_RE.findall(text)


def negation_counts(text: str) -> dict[str, int]:
    words = re.findall(r"[А-Яа-яЁёA-Za-z]+", text.lower())
    return {word: words.count(word) for word in _NEGATIONS}


def critical_forms(text: str, words: list[str]) -> list[str]:
    found: list[str] = []
    for word in words:
        for match in re.finditer(re.escape(word), text, flags=re.IGNORECASE):
            found.append(match.group(0))
    return found


def validate_rule(rule: dict[str, Any], critical_words: list[str]) -> None:
    if rule.get("mode") not in {"simple", "pattern"}:
        raise PrepError("Неизвестный режим правила.", str(rule.get("id")), "указать simple или pattern")
    if not rule.get("find"):
        raise PrepError("Правило ищет пустое место.", str(rule.get("id")), "задать непустой поиск")
    started = time.perf_counter()
    try:
        _compile(rule)
    except re.error as exc:
        raise PrepError("В правиле ошибка шаблона.", str(rule.get("id")), "исправить выражение") from exc
    for before, after in rule.get("tests", {}).get("change", []):
        got = apply_rule_text(rule, before)
        if got != after:
            raise PrepError(
                "Правило не проходит тест «было — стало».",
                str(rule.get("id")),
                "исправить шаблон или ожидаемый результат",
            )
        _assert_safe_change(rule, before, got, critical_words)
    for sample in rule.get("tests", {}).get("keep", []):
        if apply_rule_text(rule, sample) != sample:
            raise PrepError(
                "Правило меняет текст, который менять нельзя.",
                str(rule.get("id")),
                "добавить условие, которое сохраняет этот случай",
            )
    if time.perf_counter() - started > _TIMEOUT_S:
        raise PrepError(
            "Правило выполняется дольше 2 секунд.",
            str(rule.get("id")),
            "упростить шаблон",
        )


def apply_rule_text(rule: dict[str, Any], text: str) -> str:
    if rule.get("id") == "R06":
        return normalize_quotes(text)
    if rule.get("mode") == "simple":
        return text.replace(str(rule["find"]), str(rule.get("replace", "")))
    compiled = _compile(rule)
    return compiled.sub(str(rule.get("replace", "")), text)


def apply_rules(
    text: str,
    rules: list[dict[str, Any]],
    *,
    kind: str,
    critical_words: list[str],
    protected: list[str],
) -> tuple[str, list[dict[str, str]]]:
    current = text
    changes: list[dict[str, str]] = []
    for rule in rules:
        if not rule.get("enabled", True):
            continue
        if not _scope_matches(rule.get("scope", "all"), kind):
            continue
        started = time.perf_counter()
        updated = apply_rule_text(rule, current)
        if time.perf_counter() - started > _TIMEOUT_S:
            raise PrepError(
                "Правило выполняется дольше 2 секунд.",
                str(rule.get("id")),
                "упростить шаблон",
            )
        if updated == current:
            continue
        _assert_safe_change(rule, current, updated, critical_words)
        _assert_protected(current, updated, protected, str(rule.get("id")))
        changes.append(
            {
                "rule": str(rule["id"]),
                "kind": str(rule.get("kind", "clean")),
                "before": current,
                "after": updated,
            }
        )
        current = updated
    if current != text:
        again, _ = apply_rules(
            current,
            rules,
            kind=kind,
            critical_words=critical_words,
            protected=protected,
        )
        if again != current:
            raise PrepError(
                "Повторное применение правил меняет результат.",
                kind,
                "исправить правило, которое не останавливается",
            )
    return current, changes


def _compile(rule: dict[str, Any]) -> re.Pattern[str]:
    flags = re.MULTILINE
    return re.compile(str(rule["find"]), flags)


def _scope_matches(scope: str, kind: str) -> bool:
    if scope == "all":
        return True
    if scope == "lists":
        return kind == "list_item"
    if scope == "headings":
        return kind == "heading"
    if scope == "items":
        return kind in {"item", "lead_in", "body"}
    return True


def _assert_safe_change(
    rule: dict[str, Any],
    before: str,
    after: str,
    critical_words: list[str],
) -> None:
    if numbers_of(before) != numbers_of(after) and rule.get("kind") != "normalization":
        raise PrepError(
            "Правило меняет число.",
            str(rule.get("id")),
            "не сохранять правило или оформить замену записи отдельно",
        )
    if negation_counts(before) != negation_counts(after):
        raise PrepError(
            "Правило меняет отрицание.",
            str(rule.get("id")),
            "сохранить слова не, нет и без",
        )
    if critical_forms(before, critical_words) != critical_forms(after, critical_words):
        raise PrepError(
            "Правило меняет критичное слово или его регистр.",
            str(rule.get("id")),
            "оставить критичное слово без изменения",
        )


def _assert_protected(before: str, after: str, protected: list[str], rule_id: str) -> None:
    for token in protected:
        if token in before and token not in after:
            raise PrepError(
                "Правило меняет защищённое обозначение.",
                rule_id,
                "добавить обозначение в список «Не изменять» и исправить правило",
            )
