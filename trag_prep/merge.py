"""Склейка ответов частей в сводный ответ промпта."""

from __future__ import annotations

import json
from typing import Any

_KEYS = {
    "P1": ("titles", "subheadings"),
    "P2": ("edits", "conflicts"),
    "P3": ("entries",),
    "P4": ("groups",),
    "P5": ("conflicts",),
    "P6": ("pairs",),
    "P7": ("entries",),
}


def merge_part_answers(prompt_id: str, answers: list[dict[str, Any]]) -> dict[str, Any]:
    from trag_prep.prompts import canonical_prompt_id

    prompt_id = canonical_prompt_id(prompt_id)
    merged: dict[str, list[dict[str, Any]]] = {key: [] for key in _KEYS.get(prompt_id, ())}
    seen: set[str] = set()
    conflicts: list[dict[str, Any]] = []
    owners: dict[str, str] = {}
    for data in answers:
        for key in merged:
            for row in data.get(key) or []:
                if not isinstance(row, dict):
                    continue
                mark = json.dumps(row, ensure_ascii=False, sort_keys=True)
                if mark in seen:
                    continue
                seen.add(mark)
                target = _target(prompt_id, key, row)
                if target and target in owners and owners[target] != mark:
                    conflicts.append({"target": target, "first": owners[target], "second": mark})
                    continue
                if target:
                    owners[target] = mark
                merged[key].append(row)
    if conflicts:
        merged["conflicts_merge"] = conflicts
    return merged


def _target(prompt_id: str, key: str, row: dict[str, Any]) -> str:
    if prompt_id == "P1" and key == "titles":
        return "title:" + str(row.get("target") or "")
    if prompt_id == "P1" and key == "subheadings":
        return "sub:" + str(row.get("before_id") or "")
    if prompt_id == "P4":
        return "group:" + str(row.get("from_id") or "")
    if prompt_id in {"P3", "P7"}:
        return "term:" + str(row.get("canonical") or "").casefold()
    return ""
