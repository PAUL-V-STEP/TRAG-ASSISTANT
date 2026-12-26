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


def _git_sha() -> str:
    import subprocess

    root = Path(__file__).resolve().parents[1]
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            text=True,
        ).strip()
    except Exception:
        return ""
    try:
        dirty = subprocess.check_output(
            ["git", "status", "--porcelain"],
            cwd=root,
            text=True,
        ).strip()
    except Exception:
        dirty = ""
    if dirty:
        return f"{sha}+worktree"
    return sha


PASS_THRESHOLD = 87
WATCHED_TESTS = ("n03", "t042", "t048")


def _confirm_prompt(settings) -> dict:
    """Номер и SHA-256 действующего промпта qa_confirm."""
    import hashlib

    from assistant_api.qa_layer.confirm import effective_prompt_version, require_confirm_prompt

    path = require_confirm_prompt(settings)
    return {"version": effective_prompt_version(settings), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def _summarize_run(settings, results: list[dict], client, sha: str) -> dict:
    real = [result for result in results if result.get("status") != "skipped"]
    passed = sum(result.get("pass") is True for result in real)
    run_id = real[0]["quality_run_id"] if real else ""
    match = [result for result in real if result.get("type") == "match"]
    direct_share = (
        sum(result.get("decision") == "direct" for result in match) / len(match) if match else 0.0
    )
    contrast_errors = sum(
        result.get("type") == "contrast" and result.get("pass") is not True for result in real
    )
    nomatch_errors = sum(
        result.get("type") == "no_match" and result.get("pass") is not True for result in real
    )
    dg4 = next((result for result in real if result.get("id") == "dg4"), None)
    dg4_ok = bool(dg4 and dg4.get("clarification") and dg4.get("pass") is True)
    complete = len(real) == 94 and all(result.get("pass") is not None for result in real)
    accepted = (
        complete
        and passed >= PASS_THRESHOLD
        and direct_share >= float(settings.QA_TEST_MIN_DIRECT_SHARE)
        and contrast_errors <= int(settings.QA_TEST_MAX_CONTRAST_ERRORS)
        and nomatch_errors <= int(settings.QA_TEST_MAX_NOMATCH_ERRORS)
        and dg4_ok
    )
    cost = _cost_summary(getattr(client, "request_log", None), run_id, len(real) or 1)
    return {
        "run_id": run_id,
        "sha": sha,
        "passed": passed,
        "total": len(real),
        "direct_share": direct_share,
        "contrast_errors": contrast_errors,
        "nomatch_errors": nomatch_errors,
        "dg4_ok": dg4_ok,
        "complete": complete,
        "accepted": accepted,
        "cost": cost,
        "results": results,
        "real": real,
    }


def _gate_reasons(settings, summaries: list[dict], runs_required: int) -> list[str]:
    """Условия приёмки, не выполненные хотя бы в одном прогоне."""
    reasons = []
    if len(summaries) != runs_required or any(not item["complete"] for item in summaries):
        reasons.append("прогон неполный")
    if any(item["passed"] < PASS_THRESHOLD for item in summaries):
        reasons.append(f"пройдено меньше {PASS_THRESHOLD}")
    if any(item["direct_share"] < float(settings.QA_TEST_MIN_DIRECT_SHARE) for item in summaries):
        reasons.append("доля direct ниже предела")
    if any(item["contrast_errors"] > int(settings.QA_TEST_MAX_CONTRAST_ERRORS) for item in summaries):
        reasons.append("ошибки contrast")
    if any(item["nomatch_errors"] > int(settings.QA_TEST_MAX_NOMATCH_ERRORS) for item in summaries):
        reasons.append("ошибки no_match")
    if any(not item["dg4_ok"] for item in summaries):
        reasons.append("dg4 не пройден")
    return reasons


def _stability_rows(runs: list[dict]) -> list[dict]:
    by_id: dict[str, list[dict]] = {}
    for run in runs:
        for result in run["real"]:
            by_id.setdefault(str(result.get("id")), []).append(result)
    rows = []
    for test_id, items in by_id.items():
        signatures = {
            (item.get("decision"), item.get("got_id"), item.get("pass"), item.get("reason"))
            for item in items
        }
        rows.append(
            {
                "id": test_id,
                "unstable": len(signatures) > 1 or len(items) != len(runs),
                "runs": [
                    {
                        "decision": item.get("decision"),
                        "qa_id": item.get("got_id"),
                        "reason": item.get("reason"),
                        "pass": item.get("pass"),
                        "confirm_qa_id": item.get("confirm_qa_id"),
                        "confirm_scope": item.get("confirm_scope"),
                    }
                    for item in items
                ],
            }
        )
    return rows


def run_quality(settings, *, run_tests_fn=None, pipeline_parts_fn=None) -> int:
    runs_required = int(settings.QA_TEST_RUNS)
    if runs_required < 3:
        raise SystemExit("Приёмочный режим требует QA_TEST_RUNS=3")

    if run_tests_fn is None or pipeline_parts_fn is None:
        from assistant_api.qa_layer.cli import _pipeline_parts
        from assistant_api.qa_layer.runtime import QARuntime
        from assistant_api.qa_layer.testing import run_tests

        vector_store, kb_version, client = _pipeline_parts(settings)
        runtime = QARuntime(
            settings.with_overrides({"QA_LAYER_ENABLED": True, "QA_MODE": "full"}),
            vector_store,
            kb_version,
        )
        problem = runtime.items_problem()
        if problem:
            raise SystemExit(f"{problem}: выполните qa_tool build")
        run_tests_fn = run_tests_fn or (
            lambda: run_tests(settings, runtime, client)
        )
        index_version = vector_store.index_version
    else:
        vector_store, kb_version, client = pipeline_parts_fn(settings)
        index_version = getattr(vector_store, "index_version", "")

    sha = _git_sha()
    prompt = _confirm_prompt(settings)
    summaries = []
    for _ in range(runs_required):
        try:
            results = run_tests_fn()
            summaries.append(_summarize_run(settings, results, client, sha))
        except Exception as exc:
            summaries.append(
                {
                    "run_id": "",
                    "sha": sha,
                    "passed": 0,
                    "total": 0,
                    "direct_share": 0.0,
                    "contrast_errors": 0,
                    "nomatch_errors": 0,
                    "dg4_ok": False,
                    "complete": False,
                    "accepted": False,
                    "cost": {"calls": 0, "cost_rub": None, "budget_rub": None, "unknown": 0},
                    "results": [],
                    "real": [],
                    "error": str(exc),
                }
            )
    accepted = all(item["accepted"] for item in summaries) and len(summaries) == runs_required
    threshold_ok = len(summaries) == runs_required and all(
        item["complete"] and item["passed"] >= PASS_THRESHOLD for item in summaries
    )
    reasons = _gate_reasons(settings, summaries, runs_required)
    worst = min(summaries, key=lambda item: (item["accepted"], item["passed"], item["direct_share"]))
    stability = _stability_rows(summaries)
    unstable = [row for row in stability if row["unstable"]]

    lines = [
        "# Q-A качество TRAG — gpt-6-luna",
        "",
        f"Дата UTC: {datetime.now(timezone.utc).isoformat()}",
        "Модель: `openai/gpt-6-luna`, reasoning_effort=`none`",
        f"index_version: `{index_version}`",
        f"SHA: `{sha}`",
        f"Промпт qa_confirm: v{prompt['version']}, SHA-256 `{prompt['sha256']}`",
        "memory_isolation=per_item",
        "cache=off",
        f"QA_ITEM_ROWS={getattr(settings, 'QA_ITEM_ROWS', 'off')}, QA_ITEM_TEXT={getattr(settings, 'QA_ITEM_TEXT', 'with_question')}",
        "",
        "## Три прогона",
        "",
        "| Прогон | Пройдено | Доля direct | contrast | no_match | run_id | SHA | Итог |",
        "|---|---:|---:|---:|---:|---|---|---|",
    ]
    for index, item in enumerate(summaries, 1):
        lines.append(
            f"| {index} | {item['passed']}/{item['total']} | {item['direct_share']:.2%} | "
            f"{item['contrast_errors']} | {item['nomatch_errors']} | `{item['run_id']}` | "
            f"`{item['sha']}` | {'пройден' if item['accepted'] else 'не пройден'} |"
        )
    lines.extend(
        [
            "",
            f"**Итог по худшему прогону: {worst['passed']} / {worst['total']}**",
            f"**Порог 87/94 в каждом прогоне: {'пройден' if threshold_ok else 'не пройден'}**",
            "**Общий итог приёмки: "
            + ("пройден" if accepted else f"не пройден ({'; '.join(reasons)})")
            + "**",
            f"Доля direct среди match в худшем прогоне: {worst['direct_share']:.2%}",
            f"Ошибок contrast: {worst['contrast_errors']}; ошибок no_match: {worst['nomatch_errors']}",
            "",
            f"Неустойчивых тестов: {len(unstable)}",
        ]
    )
    if len(unstable) > 5:
        lines.append("Неустойчивых тестов больше 5: сообщение владельцу, gate не меняется.")
    lines.extend(["", "## Отдельные вопросы", ""])
    watched = {row["id"]: row for row in stability if row["id"] in WATCHED_TESTS}
    for test_id in WATCHED_TESTS:
        runs_text = "; ".join(
            f"{item.get('decision')}/{item.get('qa_id') or '-'}/{item.get('reason')}/"
            f"{'pass' if item.get('pass') else 'fail'}"
            for item in (watched.get(test_id) or {}).get("runs", [])
        )
        lines.append(f"- `{test_id}`: {runs_text or 'нет данных'}")
    lines.extend(["", "## Устойчивость", ""])
    lines.append("| Тест | unstable | прогон 1 | прогон 2 | прогон 3 |")
    lines.append("|---|---|---|---|---|")
    for row in stability:
        cells = []
        for item in row["runs"]:
            cells.append(
                f"{item.get('decision')}/{item.get('qa_id')}/{item.get('reason')}/"
                f"{'pass' if item.get('pass') else 'fail'}"
                f"/confirm={item.get('confirm_qa_id') or '-'}:{item.get('confirm_scope') or '-'}"
            )
        while len(cells) < 3:
            cells.append("нет")
        lines.append(
            f"| `{row['id']}` | {'unstable' if row['unstable'] else ''} | "
            + " | ".join(cells)
            + " |"
        )
    lines.extend(["", "## Непройденные тесты худшего прогона", ""])
    failed = [result for result in worst["real"] if result.get("pass") is not True]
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
            "Порог 87/94 — учебный критерий приёмки. Итог считается по худшему из трёх прогонов.",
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
                "sha": sha,
                "qa_confirm_prompt": prompt,
                "accepted": accepted,
                "runs": [
                    {key: value for key, value in item.items() if key != "real"}
                    for item in summaries
                ],
                "unstable": unstable,
                "memory_isolation": "per_item",
                "cache": "off",
            },
            ensure_ascii=False,
            default=str,
            indent=2,
        ),
        encoding="utf-8",
    )
    return 0 if accepted else 2
