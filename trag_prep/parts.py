"""План частей документа. Модель не вызывается."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml

from trag_prep.io_text import write_text
from trag_prep.profiles import load_yaml
from trag_prep.propose import estimate_request, load_prep_settings

_START_KINDS = {"heading", "item", "lead_in", "table"}


def part_chars(document_dir: Path | None = None) -> int:
    settings = load_prep_settings()
    value = int(settings.get("part_chars") or 6000)
    if document_dir is not None:
        local = load_yaml(document_dir / "chunking.yaml") or {}
        if isinstance(local, dict) and local.get("part_chars"):
            value = int(local["part_chars"])
    return max(1, value)


def plan_p4(cleaned: list[dict[str, Any]], *, source_id: str = "s01", limit: int = 6000) -> list[dict[str, Any]]:
    orphans = [row for row in cleaned if row.get("unrecognized") or (row.get("kind") == "body" and not row.get("number"))]
    if not orphans:
        return []
    return plan_parts(orphans, prompt="P4", source_id=source_id, limit=limit)


def plan_parts(
    cleaned: list[dict[str, Any]],
    *,
    prompt: str,
    source_id: str = "s01",
    limit: int = 6000,
) -> list[dict[str, Any]]:
    units = _units(cleaned)
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    size = 0
    for unit in units:
        unit_size = sum(len(str(row.get("text") or "")) for row in unit)
        if current and size + unit_size > limit:
            groups.append(current)
            current = []
            size = 0
        current.extend(unit)
        size += unit_size
    if current:
        groups.append(current)
    width = max(3, len(str(len(groups) or 1)))
    parts = []
    for index, group in enumerate(groups, start=1):
        own_ids = [str(row.get("id")) for row in group]
        text = "\n".join(str(row.get("text") or "") for row in group)
        before, after = _overlap(cleaned, group)
        parts.append(
            {
                "part_id": f"{prompt}-{index:0{width}d}",
                "prompt": prompt,
                "source_id": source_id,
                "from_id": own_ids[0],
                "to_id": own_ids[-1],
                "overlap_before": before,
                "overlap_after": after,
                "chars": len(text),
                "status": "planned",
                "finish_reason": "",
                "sha256_in": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "ids": own_ids,
            }
        )
    return parts


def write_plan(document_dir: Path, cleaned: list[dict[str, Any]], source_id: str = "s01") -> dict[str, Any]:
    limit = part_chars(document_dir)
    plan = {
        prompt: plan_parts(cleaned, prompt=prompt, source_id=source_id, limit=limit)
        for prompt in ("P1", "P2", "P3A")
    }
    plan["P4"] = plan_p4(cleaned, source_id=source_id, limit=limit)
    plan["P2C"] = _conflict_parts(cleaned)
    plan["P3B"] = []
    plan["P3C"] = []
    path = document_dir / "parts" / "plan.yaml"
    write_text(path, yaml.safe_dump(plan, allow_unicode=True, sort_keys=False))
    return plan


def _conflict_parts(cleaned: list[dict[str, Any]]) -> list[dict[str, Any]]:
    import json

    from trag_prep.conflicts import conflict_candidates

    settings = load_prep_settings()
    size = max(1, int(settings.get("pair_batch") or 12))
    rows = conflict_candidates(cleaned)
    parts = []
    for index in range(0, len(rows), size):
        chunk = rows[index:index + size]
        parts.append(
            {
                "part_id": f"P2C-{len(parts) + 1:03d}",
                "items": chunk,
                "chars": len(json.dumps(chunk, ensure_ascii=False)),
                "status": "planned",
            }
        )
    return parts


def load_plan(document_dir: Path) -> dict[str, Any]:
    path = document_dir / "parts" / "plan.yaml"
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def plan_summary(plan: dict[str, Any]) -> dict[str, Any]:
    settings = load_prep_settings()
    summary = {}
    for prompt, rows in plan.items():
        chars = sum(int(row.get("chars") or 0) for row in rows)
        rub = 0.0
        for row in rows:
            estimate = estimate_request("x" * int(row.get("chars") or 0))
            rub += float(estimate.get("rub") or 0)
        summary[prompt] = {
            "parts": len(rows),
            "chars": chars,
            "rub": round(rub, 4),
            "max_tokens": settings.get("max_tokens"),
        }
    return summary


def _units(cleaned: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    units: list[list[dict[str, Any]]] = []
    for row in cleaned:
        kind = str(row.get("kind") or "")
        if not units or kind in _START_KINDS:
            units.append([row])
            continue
        units[-1].append(row)
    return units


def _overlap(cleaned: list[dict[str, Any]], group: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    ids = [str(row.get("id")) for row in cleaned]
    first = str(group[0].get("id"))
    last = str(group[-1].get("id"))
    start = ids.index(first) if first in ids else 0
    end = ids.index(last) if last in ids else len(ids) - 1
    before = []
    for row in reversed(cleaned[:start]):
        if row.get("kind") == "heading":
            before = [str(row.get("id"))]
            break
    after = []
    for row in cleaned[end + 1 :]:
        if row.get("kind") == "heading":
            after = [str(row.get("id"))]
            break
    return before, after
