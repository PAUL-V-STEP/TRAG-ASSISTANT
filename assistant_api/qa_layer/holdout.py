"""Замороженный holdout из 50 вопросов и обязательный quality gate."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from assistant_api.normalization.topic_guard import topic_changed
from assistant_api.qa_layer.loader import fact_norm

HOLDOUT_SIZE = 50
MIN_CORRECT = 43


def load_holdout(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rows = data.get("tests") or data.get("questions") or data.get("holdout") or []
    if not isinstance(rows, list) or len(rows) != HOLDOUT_SIZE:
        raise ValueError(f"holdout должен содержать ровно {HOLDOUT_SIZE} вопросов")
    ids = [str(row.get("id") or "") for row in rows]
    if any(not value for value in ids) or len(set(ids)) != HOLDOUT_SIZE:
        raise ValueError("holdout требует 50 уникальных непустых id")
    return rows


def evaluate_holdout(cases: list[dict], results: list[dict]) -> dict:
    if len(cases) != HOLDOUT_SIZE or len(results) != HOLDOUT_SIZE:
        raise ValueError("Для gate нужны результаты всех 50 вопросов")
    by_id = {str(result.get("id")): result for result in results}
    details = []
    decision_ok = 0
    factual_ok = 0
    false_direct = 0
    topic_changed_count = 0
    for case in cases:
        case_id = str(case["id"])
        result = by_id.get(case_id)
        completed = bool(result) and not result.get("error_code") and result.get("status", "ok") not in {"error", "abandoned"}
        actual_decision = (result or {}).get("qa_decision", (result or {}).get("decision"))
        actual_qa_id = (result or {}).get("qa_id")
        expected_decision = case.get("expected_decision", case.get("decision"))
        expected_qa_id = case.get("expected_qa_id", case.get("expected_id"))
        decision_correct = bool(
            completed
            and actual_decision == expected_decision
            and (actual_qa_id or None) == (expected_qa_id or None)
        )
        answer_norm = fact_norm((result or {}).get("answer") or "")
        facts = case.get("facts") or []
        factual_correct = bool(
            completed
            and all(fact_norm(str(fact)) in answer_norm for fact in facts)
        )
        is_false_direct = bool(
            actual_decision == "direct"
            and (
                expected_decision != "direct"
                or (actual_qa_id or None) != (expected_qa_id or None)
            )
        )
        decision_ok += int(decision_correct)
        factual_ok += int(factual_correct)
        false_direct += int(is_false_direct)
        standalone = (result or {}).get("standalone")
        changed = bool(standalone) and topic_changed(str(case.get("question") or ""), str(standalone))
        if changed:
            topic_changed_count += 1
        details.append({
            "id": case_id,
            "decision_correct": decision_correct,
            "factual_correct": factual_correct,
            "false_direct": is_false_direct,
            "topic_changed": changed,
            "completed": completed,
        })
    passed = decision_ok >= MIN_CORRECT and factual_ok >= MIN_CORRECT and false_direct == 0
    return {
        "decision_accuracy": decision_ok / HOLDOUT_SIZE,
        "factual_answer_accuracy": factual_ok / HOLDOUT_SIZE,
        "decision_correct": decision_ok,
        "factual_correct": factual_ok,
        "false_direct": false_direct,
        "topic_changed": topic_changed_count,
        "total": HOLDOUT_SIZE,
        "passed": passed,
        "memory_isolation": "per_item",
        "details": details,
    }


def write_holdout_report(report: dict, path: Path, *, source: str) -> None:
    lines = [
        "# Holdout Q-A",
        "",
        f"- Источник: `{source}`",
        f"- Дата UTC: {datetime.now(timezone.utc).isoformat()}",
        f"- decision_accuracy: {report['decision_accuracy']:.2%} ({report['decision_correct']}/50)",
        f"- factual_answer_accuracy: {report['factual_answer_accuracy']:.2%} ({report['factual_correct']}/50)",
        f"- Ложных direct: {report['false_direct']}",
        f"- Смен темы: {report.get('topic_changed', 0)}",
        f"- Gate: {'пройден' if report['passed'] else 'не пройден'}",
        f"- memory_isolation={report.get('memory_isolation', 'per_item')}",
        "",
        "Пороги заранее зафиксированы: не менее 43/50 по каждой метрике и 0 ложных direct.",
        "Holdout не использовался для настройки paraphrases, rerank или порогов.",
        "",
        "## Ошибки",
    ]
    for row in report["details"]:
        if not row["decision_correct"] or not row["factual_correct"] or row["false_direct"]:
            lines.append(f"- `{row['id']}`: {json.dumps(row, ensure_ascii=False)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
