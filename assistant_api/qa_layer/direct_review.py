"""Выборочная проверка прямых ответов (ТЗ 1.4.11, 5.8.2)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from assistant_api.qa_layer.commands import _append_journal


def _rows(settings, since: str) -> list[dict]:
    path = settings.resolve_path("REQUEST_LOG_DB")
    if not path or not Path(path).exists():
        return []
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        try:
            found = conn.execute(
                """
                SELECT r.request_uuid, r.ts_utc, r.query_raw, r.query_standalone, r.qa_id,
                       r.direct_band, r.slot_unknown, r.qa_reason, c.distance AS d1,
                       c.confirm_qa_id, c.confirm_scope, c.confirm_intent
                FROM requests r
                LEFT JOIN qa_candidates c
                  ON c.request_uuid = r.request_uuid AND c.qa_id = r.qa_id
                WHERE r.answer_source='qa_direct' AND r.ts_utc>=?
                ORDER BY r.id
                """,
                (since,),
            ).fetchall()
        except sqlite3.OperationalError:
            return []
    return [dict(row) for row in found]


def _reviewed(settings) -> dict[str, str]:
    path = settings.resolve_path("QA_REVIEW_LOG")
    result = {}
    if not path or not path.exists():
        return result
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("event") == "direct_reviewed" and row.get("request_uuid"):
            result[row["request_uuid"]] = row.get("decision") or ""
    return result


def select_for_review(rows: list[dict], reviewed_extended: int, share: float, full_limit: int, reviewed_wide: int = 0, reviewed_unknown: int = 0) -> list[dict]:
    chosen = []
    for row in rows:
        band = row.get("direct_band") or "core"
        digest = int(hashlib.sha256(row["request_uuid"].encode("utf-8")).hexdigest()[:8], 16)
        sampled = digest % 100 < int(share * 100)
        if band == "extended" and reviewed_extended < full_limit:
            chosen.append(row)
        elif band == "wide" and reviewed_wide < full_limit:
            chosen.append(row)
        elif row.get("slot_unknown") and reviewed_unknown < full_limit:
            chosen.append(row)
        elif sampled:
            chosen.append(row)
    return chosen


def export_direct_packet(settings, since: str) -> str:
    reviewed = _reviewed(settings)
    extended_done = sum(
        1 for row in _rows(settings, "1970-01-01")
        if (row.get("direct_band") or "") == "extended" and row["request_uuid"] in reviewed
    )
    all_rows = _rows(settings, "1970-01-01")
    wide_done = sum(1 for row in all_rows if row.get("direct_band") == "wide" and row["request_uuid"] in reviewed)
    unknown_done = sum(1 for row in all_rows if row.get("slot_unknown") and row["request_uuid"] in reviewed)
    rows = select_for_review(
        _rows(settings, since),
        extended_done,
        float(getattr(settings, "QA_DIRECT_REVIEW_SHARE", 0.1)),
        int(getattr(settings, "QA_DIRECT_REVIEW_FULL", 200)),
        wide_done,
        unknown_done,
    )
    lines = ["# Проверка прямых ответов", "", f"since: {since}", ""]
    for row in rows:
        lines.extend(
            [
                f"## {row['request_uuid']}",
                f"- вопрос: {row.get('query_raw') or ''}",
                f"- standalone: {row.get('query_standalone') or ''}",
                f"- qa_id: {row.get('qa_id') or ''}",
                f"- d1: {row.get('d1') if row.get('d1') is not None else ''}",
                f"- direct_band: {row.get('direct_band') or ''}",
                f"- slot_unknown: {int(bool(row.get('slot_unknown')))}",
                (
                    "- qa_confirm: "
                    f"{row.get('confirm_qa_id') or ''} "
                    f"{row.get('confirm_scope') or ''} "
                    f"{row.get('confirm_intent') or ''}"
                ).rstrip(),
                "- решение: ",
                "",
            ]
        )
    return "\n".join(lines)


def apply_direct_packet(settings, text: str, reviewer: str) -> int:
    count = 0
    current = None
    decision = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            if current and decision in {"ok", "false_direct"}:
                _append_journal(
                    settings,
                    {
                        "event": "direct_reviewed",
                        "request_uuid": current,
                        "decision": decision,
                        "by": reviewer,
                    },
                )
                count += 1
            current = stripped[3:].strip()
            decision = None
        elif stripped.startswith("- решение:"):
            decision = stripped.split(":", 1)[1].strip()
    if current and decision in {"ok", "false_direct"}:
        _append_journal(
            settings,
            {
                "event": "direct_reviewed",
                "request_uuid": current,
                "decision": decision,
                "by": reviewer,
            },
        )
        count += 1
    return count


def direct_summary(settings) -> dict:
    reviewed = _reviewed(settings)
    rows = _rows(settings, "1970-01-01")
    core = sum(1 for row in rows if (row.get("direct_band") or "core") == "core")
    extended = sum(1 for row in rows if row.get("direct_band") == "extended")
    unreviewed = sum(1 for row in rows if row["request_uuid"] not in reviewed)
    false_direct = sum(1 for value in reviewed.values() if value == "false_direct")
    return {
        "core": core,
        "extended": extended,
        "unreviewed": unreviewed,
        "false_direct": false_direct,
    }
