"""Замороженный holdout из 50 вопросов и обязательный quality gate."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from assistant_api.normalization.topic_guard import topic_changed
from assistant_api.qa_layer.facts import facts_found, facts_strict
from assistant_api.qa_layer.loader import load_qa_base
from assistant_api.settings import load_settings

HOLDOUT_SIZE = 50
MIN_CORRECT = 43
H3_DECISION_NOTE = (
    "Порог точности решений 85% снят решением владельца от 26.12.2026 после результатов H2 (28 из 44); "
    "этот прогон не подтверждает качество выбора записи"
)


def assert_frozen(path: Path, changelog: Path, expected_sha: str, name: str) -> str:
    """Проверяет замороженный набор: SHA-256 файла, запись в CHANGELOG.md и 50 вопросов."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != expected_sha or expected_sha not in changelog.read_text(encoding="utf-8"):
        raise ValueError(f"{name} не совпадает с замороженным SHA-256")
    load_holdout(path)
    return digest


def assert_h2_frozen(path: Path, changelog: Path, expected_sha: str) -> str:
    return assert_frozen(path, changelog, expected_sha, "H2")


def load_holdout(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rows = data.get("tests") or data.get("questions") or data.get("holdout") or []
    if not isinstance(rows, list) or len(rows) != HOLDOUT_SIZE:
        raise ValueError(f"holdout должен содержать ровно {HOLDOUT_SIZE} вопросов")
    ids = [str(row.get("id") or "") for row in rows]
    if any(not value for value in ids) or len(set(ids)) != HOLDOUT_SIZE:
        raise ValueError("holdout требует 50 уникальных непустых id")
    return rows


def _groups() -> dict[str, str]:
    settings = load_settings()
    records = load_qa_base(settings.resolve_path("QA_BASE_FILE")).get("records") or []
    return {str(record["id"]): str(record.get("answer_group") or record["id"]) for record in records}


def classify_direct(
    actual_decision,
    actual_qa_id,
    expected_decision,
    expected_qa_id,
    factual_correct: bool,
    groups: dict[str, str] | None = None,
) -> tuple[bool, bool]:
    """Возвращает (false_direct, direct_over_hybrid)."""
    if actual_decision != "direct":
        return False, False
    if expected_decision == "none" or not expected_qa_id:
        return True, False
    groups = groups or {}
    same = (actual_qa_id or None) == expected_qa_id or (
        actual_qa_id in groups and expected_qa_id in groups and groups[actual_qa_id] == groups[expected_qa_id]
    )
    if not same or not factual_correct:
        return True, False
    if expected_decision == "hybrid":
        return False, True
    return False, False


def evaluate_holdout(cases: list[dict], results: list[dict]) -> dict:
    if len(cases) != HOLDOUT_SIZE or len(results) != HOLDOUT_SIZE:
        raise ValueError("Для gate нужны результаты всех 50 вопросов")
    by_id = {str(result.get("id")): result for result in results}
    details = []
    decision_ok = 0
    factual_ok = 0
    factual_strict_ok = 0
    false_direct = 0
    direct_over_hybrid = 0
    topic_changed_count = 0
    groups = _groups()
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
        facts = case.get("facts") or []
        answer = (result or {}).get("answer") or ""
        factual_correct = bool(completed and facts_found(facts, answer))
        factual_strict = bool(completed and facts_strict(facts, answer))
        is_false_direct, over_hybrid = classify_direct(
            actual_decision, actual_qa_id, expected_decision, expected_qa_id, factual_correct, groups
        )
        decision_ok += int(decision_correct)
        factual_ok += int(factual_correct)
        factual_strict_ok += int(factual_strict)
        false_direct += int(is_false_direct)
        direct_over_hybrid += int(over_hybrid)
        standalone = (result or {}).get("standalone")
        changed = bool(standalone) and topic_changed(str(case.get("question") or ""), str(standalone))
        if changed:
            topic_changed_count += 1
        details.append({
            "id": case_id,
            "decision_correct": decision_correct,
            "factual_correct": factual_correct,
            "factual_strict": factual_strict,
            "false_direct": is_false_direct,
            "direct_over_hybrid": over_hybrid,
            "topic_changed": changed,
            "completed": completed,
        })
    passed = factual_ok >= MIN_CORRECT and false_direct == 0 and topic_changed_count == 0
    return {
        "decision_accuracy": decision_ok / HOLDOUT_SIZE,
        "factual_answer_accuracy": factual_ok / HOLDOUT_SIZE,
        "decision_correct": decision_ok,
        "factual_correct": factual_ok,
        "factual_strict": factual_strict_ok,
        "false_direct": false_direct,
        "direct_over_hybrid": direct_over_hybrid,
        "topic_changed": topic_changed_count,
        "total": HOLDOUT_SIZE,
        "passed": passed,
        "decision_is_gate": False,
        "memory_isolation": "per_item",
        "details": details,
    }


def write_holdout_report(report: dict, path: Path, *, source: str) -> None:
    lines = [
        "# Holdout Q-A",
        "",
        f"- Источник: `{source}`",
        f"- Дата UTC: {datetime.now(timezone.utc).isoformat()}",
        f"- decision_accuracy: {report['decision_accuracy']:.2%} ({report['decision_correct']}/50); не gate",
        f"- factual_answer_accuracy: {report['factual_answer_accuracy']:.2%} ({report['factual_correct']}/50)",
        f"- factual_strict: {report.get('factual_strict', 0)}/50 (информационно)",
        f"- Ложных direct: {report['false_direct']}",
        f"- direct_over_hybrid: {report.get('direct_over_hybrid', 0)}",
        f"- Смен темы: {report.get('topic_changed', 0)}",
        f"- Gate: {'пройден' if report['passed'] else 'не пройден'}",
        f"- memory_isolation={report.get('memory_isolation', 'per_item')}",
        "",
        "Gate H1: не менее 43/50 по фактам, 0 смен темы и 0 ложных direct. decision_accuracy публикуется и gate не является.",
        "Holdout не использовался для настройки paraphrases, rerank или порогов.",
        "",
        "## Ошибки",
    ]
    for row in report["details"]:
        if not row["decision_correct"] or not row["factual_correct"] or row["false_direct"]:
            lines.append(f"- `{row['id']}`: {json.dumps(row, ensure_ascii=False)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _group(qa_id: str | None, records: dict) -> str | None:
    if not qa_id:
        return None
    record = records.get(qa_id) or {}
    return record.get("answer_group") or qa_id


def _record_ok(actual: str | None, expected: str | None, records: dict) -> bool:
    if not expected:
        return not actual
    return _group(actual, records) == _group(expected, records)


def evaluate_h2(cases: list[dict], results: list[dict], records: dict | None = None, min_eligible: int = 35, band_max: float = 0.25, *, regression: bool = False) -> dict:
    """Метрики 5.10.5. Итог H2 (5.10.5 п. 7) и H3 (5.10.6 п. 5) — факты и ложные direct.

    Решение по полосе вычисляется и публикуется информационно. ``regression=True`` — H2, иначе H3.
    """
    import math

    if len(cases) != HOLDOUT_SIZE or len(results) != HOLDOUT_SIZE:
        raise ValueError("Для gate нужны результаты всех 50 вопросов")
    records = records or {}
    by_id = {str(result.get("id")): result for result in results}
    details = []
    factual_ok = 0
    factual_strict_ok = 0
    false_direct = 0
    direct_over_hybrid = 0
    decision_all = 0
    eligible = []
    out_of_band = []
    confirmed_direct = 0
    direct_in_band = 0
    confirm_outcomes: dict[str, int] = {}
    for case in cases:
        case_id = str(case["id"])
        result = by_id.get(case_id) or {}
        completed = bool(result) and not result.get("error_code") and result.get("status", "ok") not in {"error", "abandoned"}
        expected_decision = case.get("expected_decision")
        expected_qa_id = case.get("expected_qa_id")
        actual_decision = result.get("qa_decision", result.get("decision"))
        actual_qa_id = result.get("qa_id")
        decision_correct = bool(
            completed
            and actual_decision == expected_decision
            and _record_ok(actual_qa_id, expected_qa_id, records)
        )
        answer = result.get("answer") or ""
        facts = case.get("facts") or []
        factual_correct = bool(completed and facts_found(facts, answer))
        factual_strict = bool(completed and facts_strict(facts, answer))
        groups = {qa_id: str((record or {}).get("answer_group") or qa_id) for qa_id, record in records.items()}
        is_false_direct, over_hybrid = classify_direct(
            actual_decision, actual_qa_id, expected_decision, expected_qa_id, factual_correct, groups
        )
        expected_d = result.get("expected_d")
        reason = result.get("expected_reason")
        if expected_decision == "none":
            in_band = True
        elif expected_d is None:
            in_band = False
            reason = reason or "expected_missing"
        else:
            in_band = float(expected_d) <= band_max
        factual_ok += int(factual_correct)
        factual_strict_ok += int(factual_strict)
        false_direct += int(is_false_direct)
        direct_over_hybrid += int(over_hybrid)
        decision_all += int(decision_correct)
        row = {
            "id": case_id,
            "decision_correct": decision_correct,
            "factual_correct": factual_correct,
            "factual_strict": factual_strict,
            "false_direct": is_false_direct,
            "direct_over_hybrid": over_hybrid,
            "in_band": in_band,
            "expected_d": expected_d,
            "expected_reason": reason,
            "completed": completed,
            "qa_reason": result.get("qa_reason"),
            "qa_step": result.get("qa_step"),
        }
        details.append(row)
        if expected_decision == "none" or in_band:
            eligible.append(row)
        elif expected_decision in {"direct", "hybrid"}:
            out_of_band.append(row)
        if expected_decision == "direct" and in_band:
            direct_in_band += 1
            if actual_decision == "direct" and decision_correct:
                confirmed_direct += 1
        outcome = result.get("qa_reason") or "none"
        confirm_outcomes[outcome] = confirm_outcomes.get(outcome, 0) + 1
    eligible_ok = sum(int(row["decision_correct"]) for row in eligible)
    need = math.ceil(0.85 * len(eligible)) if eligible else 0
    decision_defined = len(eligible) >= min_eligible
    decision_passed = decision_defined and eligible_ok >= need
    facts_passed = factual_ok >= MIN_CORRECT and false_direct == 0
    report = {
        "decision_accuracy": decision_all / HOLDOUT_SIZE,
        "decision_accuracy_in_band": (eligible_ok / len(eligible)) if eligible else 0.0,
        "eligible": len(eligible),
        "eligible_correct": eligible_ok,
        "eligible_need": need,
        "decision_gate": "не определён" if not decision_defined else ("пройден" if decision_passed else "не пройден"),
        "factual_answer_accuracy": factual_ok / HOLDOUT_SIZE,
        "factual_correct": factual_ok,
        "factual_strict": factual_strict_ok,
        "false_direct": false_direct,
        "direct_over_hybrid": direct_over_hybrid,
        "out_of_band_share": len(out_of_band) / HOLDOUT_SIZE,
        "out_of_band": out_of_band,
        "confirmed_direct_in_band": confirmed_direct,
        "direct_in_band": direct_in_band,
        "confirm_outcomes": confirm_outcomes,
        "second_step": sum(row["qa_step"] == 2 for row in details),
        "second_step_correct": sum(row["qa_step"] == 2 and bool(row["decision_correct"]) for row in details),
        "factual_semantic": None,
        "passed": facts_passed,
        "decision_is_gate": False,
        "regression": regression,
        "memory_isolation": "per_item",
        "details": details,
    }
    if not regression:
        report["gate"] = {
            "factual_correct_min": MIN_CORRECT,
            "factual_passed": factual_ok >= MIN_CORRECT,
            "false_direct_max": 0,
            "false_direct_passed": false_direct == 0,
        }
        report["former_decision_threshold"] = {
            "status": "информационно",
            "need": need,
            "correct": eligible_ok,
            "eligible": len(eligible),
            "min_eligible": min_eligible,
            "reached": decision_passed,
        }
        report["decision_note"] = H3_DECISION_NOTE
    return report


def write_h2_report(report: dict, path: Path, *, source: str, name: str = "H2", sha256: str = "") -> None:
    """Отчёт 5.10.5 для H2 (регрессия) и H3 (приёмка)."""
    regression = bool(report.get("regression"))
    former = report.get("former_decision_threshold") or {}
    if regression:
        decision_lines = [f"- Gate решения: {report['decision_gate']} (информационно)"]
    else:
        gate = report["gate"]
        reached = "достигнут" if former["reached"] else "не достигнут"
        if former["eligible"] < former["min_eligible"]:
            reached += f"; вопросов в полосе меньше {former['min_eligible']}"
        decision_lines = [
            f"- Прежний порог решений 85%: {reached} (информационно)",
            f"- {report['decision_note']}.",
            f"- Условие 1, факты не менее 43 из 50: {'выполнено' if gate['factual_passed'] else 'не выполнено'}",
            f"- Условие 2, ложных direct 0: {'выполнено' if gate['false_direct_passed'] else 'не выполнено'}",
        ]
    lines = [
        f"# {'Регрессия' if regression else 'Приёмка'} {name}",
        "",
        "- Назначение: " + (
            "регрессия; gate — факты не менее 43 из 50 и 0 ложных direct"
            if regression
            else "приёмка; gate — факты не менее 43 из 50 и 0 ложных direct (ТЗ 1.4.26, 5.10.6 п. 5)"
        ),
        *([f"- SHA-256 набора: `{sha256}`"] if sha256 else []),
        f"- Источник: `{source}`",
        f"- Дата UTC: {datetime.now(timezone.utc).isoformat()}",
        f"- decision_accuracy по всем 50: {report['decision_accuracy']:.2%} (информационно)",
        f"- decision_accuracy_in_band: {report['eligible_correct']}/{report['eligible']}; нужно {report['eligible_need']}{'' if regression else ' (информационно)'}",
        *decision_lines,
        f"- factual_answer_accuracy: {report['factual_answer_accuracy']:.2%} ({report['factual_correct']}/50)",
        f"- factual_strict: {report.get('factual_strict', 0)}/50 (информационно)",
        f"- Ложных direct: {report['false_direct']}",
        f"- direct_over_hybrid: {report.get('direct_over_hybrid', 0)}",
        f"- out_of_band_share: {report['out_of_band_share']:.2%}",
        f"- Подтверждённых direct среди direct в полосе: {report['confirmed_direct_in_band']}/{report['direct_in_band']}",
        "- Решения второго шага по пунктам ответа: "
        f"{report.get('second_step', 0)}, верных {report.get('second_step_correct', 0)}, "
        f"неверных {report.get('second_step', 0) - report.get('second_step_correct', 0)}",
        f"- factual_semantic: не выполнялась, gate не является",
        f"- Итог: {'пройден' if report['passed'] else 'не пройден'}",
        f"- memory_isolation={report.get('memory_isolation', 'per_item')}",
        "",
        "## Вне полосы",
        "",
    ]
    if not report["out_of_band"]:
        lines.append("Нет.")
    else:
        for row in report["out_of_band"]:
            lines.append(
                f"- `{row['id']}`: expected_d={row['expected_d']}, причина={row['expected_reason']}"
            )
    lines.extend(["", "## Исходы qa_confirm", ""])
    for reason, count in sorted(report["confirm_outcomes"].items()):
        lines.append(f"- {reason}: {count}")
    lines.extend(["", "## Ошибки", ""])
    for row in report["details"]:
        if not row["factual_correct"] or row["false_direct"] or (row["in_band"] and not row["decision_correct"]):
            lines.append(f"- `{row['id']}`: {json.dumps(row, ensure_ascii=False)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
