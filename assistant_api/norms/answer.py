"""Предварительный ответ формы. Тот же текст позже использует путь ответа."""

from __future__ import annotations

import json


def render_norms(rows: list[dict], decision: str | None) -> str:
    if not rows:
        return ""
    if decision in (None, "", "отложено", "не рассмотрено") and len(rows) > 1:
        lines = ["В документах указаны разные значения. Расхождение не согласовано:"]
        lines.extend(_value_lines(rows))
        return "\n".join(lines)
    if decision == "совпадают":
        first = rows[0]
        sources = "; ".join(_source(row) for row in rows)
        return _body(first) + f"\nИсточники: {sources}."
    if decision in ("допустимы разные значения", "разные условия"):
        lines = ["В документах указаны разные значения:"]
        lines.extend(_value_lines(rows))
        return "\n".join(lines)
    if len(rows) == 1:
        return _body(rows[0]) + f"\nИсточник: {_source(rows[0])}."
    lines = ["В документах указаны разные значения. Расхождение не согласовано:"]
    lines.extend(_value_lines(rows))
    return "\n".join(lines)


def _body(row: dict) -> str:
    parts: list[str] = []
    if row.get("show_topic"):
        parts.append(row.get("topic_title") or "")
    leads = row.get("lead_ins") or []
    if isinstance(leads, str):
        leads = json.loads(leads)
    seen: set[str] = set()
    for lead in leads:
        if lead and lead not in seen:
            parts.append(lead)
            seen.add(lead)
    quote = row.get("quote") or ""
    if quote:
        parts.append(quote)
    return "\n".join(part for part in parts if part)


def _value_lines(rows: list[dict]) -> list[str]:
    lines = []
    for row in rows:
        value = row.get("value") or _quote_head(row.get("quote") or "")
        condition = row.get("applies_when") or ""
        suffix = f" ({condition})" if condition else ""
        lines.append(f"• {value}{suffix} — {_source(row)};")
    return lines


def _quote_head(quote: str) -> str:
    return quote if len(quote) <= 80 else quote[:77] + "…"


def _source(row: dict) -> str:
    return (
        f"{row.get('document_title') or ''}, ред. {row.get('revision_label') or ''}, "
        f"{row.get('section_title') or row.get('section_id') or ''}"
    )
