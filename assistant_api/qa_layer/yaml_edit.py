"""Точечное изменение записи qa_base.yaml без потери остального текста."""

from __future__ import annotations

import json
import re
from datetime import date, datetime


def _block_bounds(text: str, qa_id: str) -> tuple[int, int]:
    lines = text.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if re.match(rf"^- id: {re.escape(qa_id)}\s*$", line.rstrip("\n"))]
    if len(starts) != 1:
        raise ValueError(f"блок {qa_id} не найден однозначно")
    start = starts[0]
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if re.match(r"^- id: qa\d{3}\s*$", lines[i].rstrip("\n")):
            end = i
            break
    return start, end


def _field_span(lines: list[str], start: int, end: int, name: str) -> tuple[int, int] | None:
    pattern = re.compile(rf"^  {re.escape(name)}:")
    for i in range(start + 1, end):
        if pattern.match(lines[i]):
            finish = i + 1
            while finish < end and re.match(r"^(?:    |\s*$)", lines[finish]):
                if re.match(r"^  \S", lines[finish]):
                    break
                finish += 1
            return i, finish
    return None


def _yaml_value(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        if value in {"active", "disabled", "invalid", "draft-ai"}:
            return value
        return json.dumps(value, ensure_ascii=False)
    return json.dumps(value, ensure_ascii=False)


def _render_field(name: str, value) -> list[str]:
    if isinstance(value, dict):
        lines = [f"  {name}:\n"]
        for key, item in value.items():
            lines.append(f"    {json.dumps(str(key), ensure_ascii=False)}: {_yaml_value(item)}\n")
        return lines
    return [f"  {name}: {_yaml_value(value)}\n"]


def update_record(text: str, qa_id: str, updates: dict, remove: tuple[str, ...] = ()) -> str:
    """Изменяет только строки полей одной записи."""
    lines = text.splitlines(keepends=True)
    start, end = _block_bounds(text, qa_id)
    for name in remove:
        span = _field_span(lines, start, end, name)
        if span:
            del lines[span[0] : span[1]]
            end -= span[1] - span[0]
    for name, value in updates.items():
        span = _field_span(lines, start, end, name)
        rendered = _render_field(name, value)
        if span:
            lines[span[0] : span[1]] = rendered
            end += len(rendered) - (span[1] - span[0])
            continue
        # Новые служебные поля ставим после verified_at, если оно есть.
        anchor = _field_span(lines, start, end, "verified_at")
        if anchor:
            insert_at = anchor[1]
        else:
            insert_at = end
            while insert_at > start + 1 and lines[insert_at - 1].strip() == "":
                insert_at -= 1
        lines[insert_at:insert_at] = rendered
        end += len(rendered)
    return "".join(lines)
