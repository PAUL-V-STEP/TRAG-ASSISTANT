"""Выбор полосы подтверждения и сравнение подсказок по готовым прогонам."""

from __future__ import annotations


def paraphrase_subset(runs: list[dict]) -> tuple[set[str], list[dict]]:
    if not runs:
        return set(), []
    ids = [set(item["id"] for item in run["results"]) for run in runs]
    common = set.intersection(*ids) if ids else set()
    chosen = set()
    excluded = []
    for qid in sorted(common):
        rows = []
        for run in runs:
            rows.append(next(item for item in run["results"] if item["id"] == qid))
        reasons = []
        if not all(row.get("confirm_called") for row in rows):
            reasons.append("qa_confirm вызван не во всех прогонах")
        if not all(row.get("expected_in_candidates") for row in rows):
            reasons.append("ожидаемая запись не передана модели")
        if not all(row.get("matched_kind") == "paraphrase" for row in rows):
            reasons.append("ожидаемая запись найдена не по перефразировке")
        if reasons:
            excluded.append({"id": qid, "reason": "; ".join(reasons)})
        else:
            chosen.add(qid)
    return chosen, excluded


def accept_matched(v1_runs: list[dict], v2_runs: list[dict]) -> dict:
    def correct(run):
        return sum(1 for row in run["results"] if row.get("decision_correct"))

    def false_direct(run):
        return sum(1 for row in run["results"] if row.get("false_direct"))

    subset, excluded = paraphrase_subset(v1_runs + v2_runs)
    v1_sum = sum(correct(run) for run in v1_runs)
    v2_sum = sum(correct(run) for run in v2_runs)
    v1_sub = sum(1 for run in v1_runs for row in run["results"] if row["id"] in subset and row.get("decision_correct"))
    v2_sub = sum(1 for run in v2_runs for row in run["results"] if row["id"] in subset and row.get("decision_correct"))
    unstable_v1 = _unstable(v1_runs)
    unstable_v2 = _unstable(v2_runs)
    accepted = (
        all(false_direct(run) == 0 for run in v2_runs)
        and v2_sum >= v1_sum
        and v2_sub >= v1_sub
        and unstable_v2 <= unstable_v1 + 2
    )
    return {
        "accepted": accepted,
        "v1_correct": v1_sum,
        "v2_correct": v2_sum,
        "subset": sorted(subset),
        "subset_empty": not subset,
        "subset_v1": v1_sub,
        "subset_v2": v2_sub,
        "excluded": excluded,
        "unstable_v1": unstable_v1,
        "unstable_v2": unstable_v2,
        "show_matched": accepted,
    }


def _unstable(runs: list[dict]) -> int:
    by_id = {}
    for run in runs:
        for row in run["results"]:
            by_id.setdefault(row["id"], set()).add((row.get("decision"), row.get("qa_id")))
    return sum(1 for values in by_id.values() if len(values) > 1)


def select_band(runs: list[dict]) -> dict:
    candidates = [0.25, 0.30, 0.35, 0.40]
    chosen = 0.25
    table = []
    for band in candidates:
        ok = True
        stats = []
        for run in runs:
            false_direct = 0
            none_in_wide = 0
            wide_total = 0
            wide_correct = 0
            for row in run["results"]:
                decision, qa_id = _decision_at(row, band)
                if decision == "direct" and row.get("false_direct_if_direct", row.get("false_direct")):
                    false_direct += 1
                if band > 0.25 and row.get("d1") is not None and 0.25 < float(row["d1"]) <= band:
                    if row.get("expected_decision") == "none" and decision in {"direct", "hybrid"}:
                        none_in_wide += 1
                    if decision in {"direct", "hybrid"}:
                        wide_total += 1
                        if row.get("record_correct"):
                            wide_correct += 1
            share = 1.0 if wide_total == 0 else wide_correct / wide_total
            stats.append({"false_direct": false_direct, "none_in_wide": none_in_wide, "wide_share": share})
            if false_direct or none_in_wide > 1 or share < 0.85:
                ok = False
        table.append({"band": band, "ok": ok, "runs": stats})
        if ok:
            chosen = band
    return {"selected": chosen, "table": table}


def write_confirm_ab(v1_runs: list[dict], v2_runs: list[dict], out_dir, prompt_sha: dict, band_runs: list[dict] | None = None) -> dict:
    import json
    from datetime import datetime
    from pathlib import Path

    verdict = accept_matched(v1_runs, v2_runs)
    chosen_runs = v2_runs if verdict["accepted"] else v1_runs
    band = select_band(band_runs or chosen_runs)
    differing = []
    v1_by_id = {}
    for run in v1_runs:
        for row in run["results"]:
            v1_by_id.setdefault(row["id"], []).append(row)
    v2_by_id = {}
    for run in v2_runs:
        for row in run["results"]:
            v2_by_id.setdefault(row["id"], []).append(row)
    for qid in sorted(set(v1_by_id) | set(v2_by_id)):
        left = {(row.get("decision"), row.get("qa_id")) for row in v1_by_id.get(qid, [])}
        right = {(row.get("decision"), row.get("qa_id")) for row in v2_by_id.get(qid, [])}
        if left != right:
            sample = (v1_by_id.get(qid) or v2_by_id.get(qid) or [{}])[0]
            differing.append(
                {
                    "id": qid,
                    "question": sample.get("question"),
                    "candidates": sample.get("candidates"),
                    "matched": sample.get("matched"),
                    "v1": v1_by_id.get(qid),
                    "v2": v2_by_id.get(qid),
                }
            )
    report = {
        "prompt_sha256": prompt_sha,
        "v1_runs": [_run_stats(run) for run in v1_runs],
        "v2_runs": [_run_stats(run) for run in v2_runs],
        "verdict": verdict,
        "band": band,
        "differing": differing,
        "show_matched": bool(verdict["accepted"]),
    }
    stamp = datetime.now().strftime("%Y%m%d")
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    json_path = folder / f"confirm_ab_{stamp}.json"
    md_path = folder / f"confirm_ab_{stamp}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Сравнение подсказок qa_confirm",
        "",
        f"- принято: {'да' if verdict['accepted'] else 'нет'}",
        f"- QA_CONFIRM_SHOW_MATCHED: {str(report['show_matched']).lower()}",
        f"- выбранная полоса: {band['selected']}",
        f"- SHA-256 v1: {prompt_sha.get('v1')}",
        f"- SHA-256 v2: {prompt_sha.get('v2')}",
        "",
        "## Прогоны",
        "",
    ]
    for label, runs in (("v1", report["v1_runs"]), ("v2", report["v2_runs"])):
        for index, stats in enumerate(runs, 1):
            lines.append(
                f"- {label} #{index}: вызовов {stats['confirm_called']}, верных {stats['correct']}, "
                f"ложных direct {stats['false_direct']}, switch {stats['confirm_switch']}"
            )
    lines.extend(["", "## Подмножество «найдено по перефразировке»", ""])
    if verdict["subset_empty"]:
        lines.append("- подмножество пусто, условие суммы выполнено")
    else:
        lines.append(f"- вопросы: {', '.join(verdict['subset'])}")
        lines.append(f"- сумма v1: {verdict['subset_v1']}, сумма v2: {verdict['subset_v2']}")
    lines.extend(["", "## Вне подмножества", ""])
    for item in verdict["excluded"]:
        lines.append(f"- {item['id']}: {item['reason']}")
    lines.extend(["", "## Различающиеся решения", ""])
    for item in differing:
        lines.append(f"- {item['id']}: {item.get('question') or ''}")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report["path"] = str(md_path)
    return report


def confirm_ab_current(report: dict, prompt_sha: dict) -> bool:
    stored = report.get("prompt_sha256") or {}
    return stored.get("v1") == prompt_sha.get("v1") and stored.get("v2") == prompt_sha.get("v2")


def _run_stats(run: dict) -> dict:
    rows = run.get("results") or []
    return {
        "confirm_called": sum(1 for row in rows if row.get("confirm_called")),
        "correct": sum(1 for row in rows if row.get("decision_correct")),
        "false_direct": sum(1 for row in rows if row.get("false_direct")),
        "confirm_switch": sum(1 for row in rows if row.get("reason") == "confirm_switch"),
    }


def _decision_at(row: dict, band: float) -> tuple[str, str | None]:
    d1 = row.get("d1")
    if d1 is not None and float(d1) > band:
        return "none", None
    return row.get("decision") or "none", row.get("qa_id")
