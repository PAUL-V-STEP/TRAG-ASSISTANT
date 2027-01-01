"""Очистка разобранных элементов правилами трёх уровней."""

from __future__ import annotations

from typing import Any

from trag_prep.rules import apply_rules, validate_rule


def clean_elements(
    elements: list[dict[str, Any]],
    rules: list[dict[str, Any]],
    *,
    critical_words: list[str],
    protected: list[str],
) -> list[dict[str, Any]]:
    for rule in rules:
        if rule.get("enabled", True):
            validate_rule(rule, critical_words)
    cleaned: list[dict[str, Any]] = []
    for item in elements:
        text, changes = apply_rules(
            item["text"],
            rules,
            kind=item["kind"],
            critical_words=critical_words,
            protected=protected,
        )
        if item.get("kind") == "table":
            text = "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())
        else:
            text = " ".join(text.split())
        row = dict(item)
        row["text_before"] = item["text"]
        row["text"] = text
        row["changes"] = changes
        cleaned.append(row)
    return cleaned
