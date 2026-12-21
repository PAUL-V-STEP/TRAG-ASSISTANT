"""Финальный прогон 94 Q-A тестов и отчёт качества GPT-6 Luna."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def _cost_summary(request_log, run_id: str, requests_count: int) -> dict:
    if request_log is None or not run_id:
        return {"calls": 0, "cost_rub": 0.0, "budget_rub": 0.0, "unknown": 0}
    with sqlite3.connect(request_log.db_path) as conn:
        calls = conn.execute(
            """
            SELECT COUNT(c.id), SUM(c.cost_rub),
                SUM(CASE WHEN c.cost_source='unknown' THEN 1 ELSE 0 END)
            FROM llm_calls c JOIN requests r ON r.id=c.request_log_id
            WHERE r.session_id=?
            """,
            (f"qa_tool:{run_id}",),
        ).fetchone()
        budget = conn.execute(
            """
            SELECT SUM(l.budget_amount_rub) FROM spend_ledger l
            JOIN requests r ON r.request_uuid=l.request_uuid
            WHERE r.session_id=?
            """,
            (f"qa_tool:{run_id}",),
        ).fetchone()[0]
    call_count = calls[0] or 0
    return {
        "calls": call_count,
        "cost_rub": (calls[1] or 0.0) / requests_count if requests_count else None,
        "budget_rub": (budget or 0.0) / requests_count if requests_count else None,
        "unknown": calls[2] or 0,
    }


def run_quality(settings) -> int:
    from assistant_api.qa_layer.cli import _pipeline_parts
    from assistant_api.qa_layer.runtime import QARuntime
    from assistant_api.qa_layer.testing import run_tests

    vector_store, kb_version, client = _pipeline_parts(settings)
    runtime = QARuntime(
        settings.with_overrides({"QA_LAYER_ENABLED": True, "QA_MODE": "full"}),
        vector_store,
        kb_version,
    )
    results = run_tests(settings, runtime, client)
    real = [result for result in results if result.get("status") != "skipped"]
    passed = sum(result.get("pass") is True for result in real)
    run_id = real[0]["quality_run_id"] if real else ""
    total_ms = sum(result.get("total_ms") or 0 for result in real) / len(real) if real else None
    no_context = sum(bool(result.get("no_context")) for result in real) / len(real) if real else None
    cost = _cost_summary(getattr(client, "request_log", None), run_id, len(real))
    match = [result for result in real if result.get("type") == "match"]
    direct_share = (
        sum(result.get("decision") == "direct" for result in match) / len(match) if match else 0.0
    )
    contrast_errors = sum(result.get("type") == "contrast" and result.get("pass") is not True for result in real)
    nomatch_errors = sum(result.get("type") == "no_match" and result.get("pass") is not True for result in real)
    accepted = (
        len(real) == 94
        and passed >= 87
        and direct_share >= float(settings.QA_TEST_MIN_DIRECT_SHARE)
        and contrast_errors <= int(settings.QA_TEST_MAX_CONTRAST_ERRORS)
        and nomatch_errors <= int(settings.QA_TEST_MAX_NOMATCH_ERRORS)
    )

    lines = [
        "# Q-A качество TRAG — gpt-6-luna",
        "",
        f"Дата UTC: {datetime.now(timezone.utc).isoformat()}",
        "Модель: `openai/gpt-6-luna`, reasoning_effort=`none`",
        f"index_version: `{vector_store.index_version}`",
        f"Запуск: `{run_id}`",
        "memory_isolation=per_item",
        "",
        f"**Пройдено: {passed} / {len(real)}**",
        f"**Порог 87/94: {'пройден' if accepted else 'не пройден'}**",
        f"Доля direct среди match: {direct_share:.2%}",
        f"Ошибок contrast: {contrast_errors}; ошибок no_match: {nomatch_errors}",
        "",
        f"QA_HYBRID_NUMBER_CHECK: `{str(settings.QA_HYBRID_NUMBER_CHECK).lower()}`",
        f"Доля no_context/decision=none: {no_context if no_context is not None else 'n/a'}",
        f"Среднее время запроса, мс: {total_ms if total_ms is not None else 'n/a'}",
        f"Средняя фактическая/расчётная стоимость запроса, ₽: {cost['cost_rub']}",
        f"Средняя сумма по бюджетному ledger, ₽: {cost['budget_rub']}",
        f"Платных вызовов: {cost['calls']}; unknown стоимости: {cost['unknown']}",
        "",
        "## Непройденные тесты",
        "",
    ]
    failed = [result for result in real if result.get("pass") is not True]
    if failed:
        lines.extend(
            f"- `{result.get('id')}`: decision={result.get('decision')}, got={result.get('got_id')}, reason={result.get('reason')}"
            for result in failed
        )
    else:
        lines.append("Нет.")
    lines.extend(
        [
            "",
            "Порог 87/94 — учебный критерий приёмки ТЗ 1.3.2.",
            "Стоимость unknown не считается фактическим нулём; для неё отдельно показан ledger-резерв.",
            "",
        ]
    )
    reports = settings.data_dir() / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "quality_gpt-6-luna.md").write_text("\n".join(lines), encoding="utf-8")
    (reports / "quality_gpt-6-luna.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "passed": passed,
                "total": len(real),
                "accepted": accepted,
                "results": results,
                "memory_isolation": "per_item",
            },
            ensure_ascii=False,
            default=str,
            indent=2,
        ),
        encoding="utf-8",
    )
    return 0 if accepted else 2
