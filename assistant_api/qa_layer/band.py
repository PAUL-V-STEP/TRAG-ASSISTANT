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


def write_confirm_ab(
    v1_runs: list[dict],
    candidate_runs: list[dict],
    out_dir,
    prompt_sha: dict,
    band_runs: list[dict] | None = None,
    candidate: str = "v2",
    stem: str | None = None,
) -> dict:
    import json
    from datetime import datetime
    from pathlib import Path

    verdict = accept_matched(v1_runs, candidate_runs)
    if candidate != "v2":
        verdict = {
            key: value
            for key, value in verdict.items()
            if key not in {"v2_correct", "subset_v2", "unstable_v2"}
        }
        raw = accept_matched(v1_runs, candidate_runs)
        verdict[f"{candidate}_correct"] = raw["v2_correct"]
        verdict[f"subset_{candidate}"] = raw["subset_v2"]
        verdict[f"unstable_{candidate}"] = raw["unstable_v2"]
    chosen_runs = candidate_runs if verdict["accepted"] else v1_runs
    band = select_band(band_runs or chosen_runs)
    differing = []
    v1_by_id = {}
    for run in v1_runs:
        for row in run["results"]:
            v1_by_id.setdefault(row["id"], []).append(row)
    cand_by_id = {}
    for run in candidate_runs:
        for row in run["results"]:
            cand_by_id.setdefault(row["id"], []).append(row)
    for qid in sorted(set(v1_by_id) | set(cand_by_id)):
        left = {(row.get("decision"), row.get("qa_id")) for row in v1_by_id.get(qid, [])}
        right = {(row.get("decision"), row.get("qa_id")) for row in cand_by_id.get(qid, [])}
        if left != right:
            sample = (v1_by_id.get(qid) or cand_by_id.get(qid) or [{}])[0]
            differing.append(
                {
                    "id": qid,
                    "question": sample.get("question"),
                    "candidates": sample.get("candidates"),
                    "matched": sample.get("matched"),
                    "v1": v1_by_id.get(qid),
                    candidate: cand_by_id.get(qid),
                }
            )
    report = {
        "candidate": candidate,
        "prompt_sha256": prompt_sha,
        "v1_runs": [_run_stats(run) for run in v1_runs],
        f"{candidate}_runs": [_run_stats(run) for run in candidate_runs],
        "verdict": verdict,
        "band": band,
        "differing": differing,
        "show_matched": bool(verdict["accepted"]),
    }
    if candidate == "v2":
        report["v2_runs"] = report[f"{candidate}_runs"]
    stamp = datetime.now().strftime("%Y%m%d")
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    name = stem or (f"confirm_ab_{stamp}" if candidate == "v2" else f"confirm_ab_{candidate}_{stamp}")
    json_path = folder / f"{name}.json"
    md_path = folder / f"{name}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Сравнение подсказок qa_confirm",
        "",
        f"- проверяемый вариант: {candidate}",
        f"- принято: {'да' if verdict['accepted'] else 'нет'}",
        f"- QA_CONFIRM_SHOW_MATCHED: {str(report['show_matched']).lower()}",
        f"- выбранная полоса: {band['selected']}",
        f"- SHA-256 v1: {prompt_sha.get('v1')}",
        f"- SHA-256 {candidate}: {prompt_sha.get(candidate)}",
        "",
        "## Прогоны",
        "",
    ]
    for label, runs in (("v1", report["v1_runs"]), (candidate, report[f"{candidate}_runs"])):
        for index, stats in enumerate(runs, 1):
            lines.append(
                f"- {label} #{index}: вызовов {stats['confirm_called']}, верных {stats['correct']}, "
                f"ложных direct {stats['false_direct']}, switch {stats['confirm_switch']}, "
                f"confirm_unavailable {stats['confirm_unavailable']}"
            )
    lines.extend(["", "## Подмножество «найдено по перефразировке»", ""])
    if verdict["subset_empty"]:
        lines.append("- подмножество пусто, условие суммы выполнено")
    else:
        lines.append(f"- вопросы: {', '.join(verdict['subset'])}")
        subset_cand = verdict["subset_v2"] if candidate == "v2" else verdict[f"subset_{candidate}"]
        lines.append(f"- сумма v1: {verdict['subset_v1']}, сумма {candidate}: {subset_cand}")
    unstable_cand = verdict["unstable_v2"] if candidate == "v2" else verdict[f"unstable_{candidate}"]
    correct_cand = verdict["v2_correct"] if candidate == "v2" else verdict[f"{candidate}_correct"]
    false_direct_runs = [sum(1 for row in run["results"] if row.get("false_direct")) for run in candidate_runs]
    lines.extend(
        [
            "",
            "## Условия принятия",
            "",
            f"- ложных direct по прогонам {candidate}: {', '.join(str(item) for item in false_direct_runs)}",
            f"- сумма верных v1: {verdict['v1_correct']}, сумма {candidate}: {correct_cand}",
            f"- unstable v1: {verdict['unstable_v1']}, unstable {candidate}: {unstable_cand}, предел: {verdict['unstable_v1'] + 2}",
        ]
    )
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
    return all(stored.get(key) == value for key, value in prompt_sha.items())


def _run_stats(run: dict) -> dict:
    rows = run.get("results") or []
    return {
        "confirm_called": sum(1 for row in rows if row.get("confirm_called")),
        "correct": sum(1 for row in rows if row.get("decision_correct")),
        "false_direct": sum(1 for row in rows if row.get("false_direct")),
        "confirm_switch": sum(1 for row in rows if row.get("reason") == "confirm_switch"),
        "confirm_unavailable": sum(1 for row in rows if row.get("reason") == "confirm_unavailable"),
    }


def evaluate_ext(v1_runs: list[dict], candidate_runs: list[dict]) -> dict:
    def correct(run):
        return sum(1 for row in run["results"] if row.get("decision_correct"))

    def false_direct(run):
        return sum(1 for row in run["results"] if row.get("false_direct"))

    def none_answered(runs):
        total = 0
        for run in runs:
            for row in run["results"]:
                if row.get("expected_decision") == "none" and row.get("decision") in {"direct", "hybrid"}:
                    total += 1
        return total

    def none_wide(run):
        count = 0
        for row in run["results"]:
            d1 = row.get("d1")
            if (
                row.get("expected_decision") == "none"
                and d1 is not None
                and 0.25 < float(d1) <= 0.40
                and row.get("decision") in {"direct", "hybrid"}
            ):
                count += 1
        return count

    v1_correct = sum(correct(run) for run in v1_runs)
    cand_correct = sum(correct(run) for run in candidate_runs)
    none_v1 = none_answered(v1_runs)
    none_cand = none_answered(candidate_runs)
    wide_ok = all(none_wide(run) <= 1 for run in candidate_runs)
    accepted = (
        all(false_direct(run) == 0 for run in candidate_runs)
        and cand_correct >= v1_correct
        and none_cand <= none_v1
        and wide_ok
    )
    none_called = 0
    none_ids = set()
    for run in v1_runs + candidate_runs:
        for row in run["results"]:
            if row.get("expected_decision") == "none" and row.get("confirm_called"):
                none_ids.add(row["id"])
    none_called = len(none_ids)
    questions = []
    ids = []
    if v1_runs:
        ids = [row["id"] for row in v1_runs[0]["results"]]
    for qid in ids:
        item = {"id": qid, "v1": [], "candidate": []}
        for run in v1_runs:
            row = next(entry for entry in run["results"] if entry["id"] == qid)
            item["question"] = row.get("question")
            item["expected_decision"] = row.get("expected_decision")
            item["v1"].append(
                {
                    "decision": row.get("decision"),
                    "qa_id": row.get("qa_id"),
                    "reason": row.get("reason"),
                    "d1": row.get("d1"),
                    "confirm_called": row.get("confirm_called"),
                }
            )
        for run in candidate_runs:
            row = next(entry for entry in run["results"] if entry["id"] == qid)
            item["candidate"].append(
                {
                    "decision": row.get("decision"),
                    "qa_id": row.get("qa_id"),
                    "reason": row.get("reason"),
                    "d1": row.get("d1"),
                    "confirm_called": row.get("confirm_called"),
                }
            )
        questions.append(item)
    return {
        "accepted": accepted,
        "v1_correct": v1_correct,
        "candidate_correct": cand_correct,
        "none_answered_v1": none_v1,
        "none_answered_candidate": none_cand,
        "none_wide_ok": wide_ok,
        "none_confirm_called": none_called,
        "none_confirm_insufficient": none_called < 5,
        "questions": questions,
    }


def _decision_at(row: dict, band: float) -> tuple[str, str | None]:
    d1 = row.get("d1")
    if d1 is not None and float(d1) > band:
        return "none", None
    return row.get("decision") or "none", row.get("qa_id")
