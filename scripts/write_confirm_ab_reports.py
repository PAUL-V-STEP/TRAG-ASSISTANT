"""Собрать отчёты confirm_ab и dev_band по готовым прогонам."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.qa_layer.band import evaluate_ext, select_band, write_confirm_ab
from scripts.evaluate_confirm_ab import DEV2_SHA, PROMPT_SHA, V4_CONDITIONS

PROMPT_FILES = {
    "v1": ROOT / "assistant_api" / "prompts" / "qa_confirm_ru_v1.txt",
    "v2": ROOT / "assistant_api" / "prompts" / "qa_confirm_ru_v2.txt",
    "v3": ROOT / "assistant_api" / "prompts" / "qa_confirm_ru_v3.txt",
    "v4": ROOT / "assistant_api" / "prompts" / "qa_confirm_ru_v4.txt",
}

# ТЗ 1.4.23: 5.10.4 п. 1в и 5.8.1 п. 2.5.4.
V4_MIN_CORRECT = 220
V4_BETTER_FROM = 235
V4_TARGET = "n003"
V4_NARROWER = ("d049", "e016", "e019", "e020", "n021", "n022")


def prompt_sha(variant: str) -> str:
    return hashlib.sha256(PROMPT_FILES[variant].read_bytes()).hexdigest()


def load_runs(folder: Path, prefix: str) -> list[dict]:
    return [json.loads((folder / f"{prefix}_run{i}.json").read_text(encoding="utf-8")) for i in (1, 2, 3)]


def write_band(path_md: Path, path_json: Path, candidate: str, band: dict) -> None:
    lines = [
        "# Выбор полосы подтверждения",
        "",
        f"- Подсказка: {candidate}",
        "- Прогоны: три DEV принятой подсказки при полосе 0,40",
        f"- Выбрано: {band['selected']}",
        "",
        "| полоса | прогон | ложных direct | none в широкой | доля верной записи |",
        "|---:|---:|---:|---:|---:|",
    ]
    for item in band["table"]:
        for index, run in enumerate(item["runs"], 1):
            lines.append(
                f"| {item['band']:.2f} | {index} | {run['false_direct']} | {run['none_in_wide']} | {run['wide_share']:.3f} |"
            )
    path_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path_json.write_text(json.dumps(band, ensure_ascii=False, indent=2), encoding="utf-8")


def write_ext_report(folder: Path, candidate: str, stamp: str, verdict: dict) -> Path:
    name = f"confirm_ab_ext_{candidate}_{stamp}"
    payload = {"candidate": candidate, "set": "ext", "verdict": verdict}
    (folder / f"{name}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        f"# Сравнение подсказок на дополнении DEV, {candidate}",
        "",
        f"- принято: {'да' if verdict['accepted'] else 'нет'}",
        f"- сумма верных v1: {verdict['v1_correct']}",
        f"- сумма верных {candidate}: {verdict['candidate_correct']}",
        f"- none с direct/hybrid у v1: {verdict['none_answered_v1']}",
        f"- none с direct/hybrid у {candidate}: {verdict['none_answered_candidate']}",
        f"- вопросов none с вызовом модели: {verdict['none_confirm_called']}",
        f"- не больше одного none с direct/hybrid в полосе 0,25–0,40: {'да' if verdict['none_wide_ok'] else 'нет'}",
    ]
    if verdict["none_confirm_insufficient"]:
        lines.append("- защита от ложных direct проверена недостаточно")
    lines.extend(["", "## Вопросы", ""])
    for item in verdict["questions"]:
        lines.append(f"### {item['id']}: {item.get('question') or ''}")
        lines.append(f"- ожидание: {item.get('expected_decision')}")
        for label, rows in (("v1", item["v1"]), (candidate, item["candidate"])):
            for index, row in enumerate(rows, 1):
                lines.append(
                    f"- {label} #{index}: {row.get('decision')} {row.get('qa_id')} "
                    f"{row.get('reason')} d1={row.get('d1')} confirm={row.get('confirm_called')}"
                )
        lines.append("")
    path = folder / f"{name}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def v4_run_problems(runs: list[dict], base: list[dict]) -> list[str]:
    """Причины, по которым прогоны v4 нельзя сравнивать с базой."""
    problems = []
    expected_ids = [row["id"] for row in base[0]["results"]]
    for index, run in enumerate(runs, 1):
        if run.get("variant") != "v4" or run.get("prompt_sha256") != PROMPT_SHA["v4"]:
            problems.append(f"прогон {index}: не промпт v4")
        if run.get("dev_sha256") != DEV2_SHA:
            problems.append(f"прогон {index}: другой набор")
        for key, value in V4_CONDITIONS.items():
            if run.get(key) != value:
                problems.append(f"прогон {index}: {key}={run.get(key)}")
        if [row["id"] for row in run.get("results") or []] != expected_ids:
            problems.append(f"прогон {index}: вопросы не завершены")
    if len({run.get("git_sha") for run in runs}) != 1 or not runs[0].get("git_sha"):
        problems.append("прогоны выполнены на разных коммитах")
    return problems


def evaluate_v4(runs: list[dict], base: list[dict]) -> dict:
    def count(run, key):
        return sum(1 for row in run["results"] if row.get(key))

    def rows_of(source, qid):
        return [row for run in source for row in run["results"] if row["id"] == qid]

    def brief(rows):
        return [
            {key: row.get(key) for key in ("decision", "qa_id", "reason", "confirm_scope", "decision_correct")}
            for row in rows
        ]

    correct = [count(run, "decision_correct") for run in runs]
    false_direct = [count(run, "false_direct") for run in runs]
    band = select_band(runs)
    band_ok = next(item["ok"] for item in band["table"] if item["band"] == 0.40)
    questions = {row["id"]: row for row in base[0]["results"]}
    changed = [
        qid
        for qid in questions
        if {(row["decision"], row["qa_id"]) for row in rows_of(runs, qid)}
        != {(row["decision"], row["qa_id"]) for row in rows_of(base, qid)}
    ]
    shown = dict.fromkeys([V4_TARGET, *V4_NARROWER, *changed])
    reasons = []
    if sum(correct) < V4_MIN_CORRECT:
        reasons.append(f"сумма верных {sum(correct)} меньше {V4_MIN_CORRECT}")
    if any(false_direct):
        reasons.append("есть ложные direct")
    if not band_ok:
        reasons.append("полоса 0,40 не подтверждена")
    return {
        "accepted": not reasons,
        "reasons": reasons,
        "correct": correct,
        "correct_sum": sum(correct),
        "better": sum(correct) >= V4_BETTER_FROM,
        "base_correct": [count(run, "decision_correct") for run in base],
        "false_direct": false_direct,
        "confirm_unavailable": [
            sum(1 for row in run["results"] if row.get("reason") == "confirm_unavailable") for run in runs
        ],
        "target_fixed": all(row.get("decision_correct") for row in rows_of(runs, V4_TARGET)),
        "band_ok": band_ok,
        "band": band,
        "changed": changed,
        "questions": [
            {
                "id": qid,
                "question": questions[qid].get("question"),
                "expected": [questions[qid].get("expected_decision"), questions[qid].get("expected_qa_id")],
                "v3": brief(rows_of(base, qid)),
                "v4": brief(rows_of(runs, qid)),
            }
            for qid in shown
            if qid in questions
        ],
    }


def write_v4_report(folder: Path) -> dict:
    base = load_runs(folder, "confirm_ab_dev2_v3_1422")
    runs = load_runs(folder, "confirm_ab_dev2_v4_1423")
    problems = v4_run_problems(runs, base)
    if problems:
        raise SystemExit("прогоны v4 недействительны: " + "; ".join(problems))
    verdict = evaluate_v4(runs, base)

    def numbers(values):
        return ", ".join(str(value) for value in values)

    def result(rows):
        return "; ".join(
            f"{row['decision']}/{row['qa_id'] or '-'}/{row['reason']}/{row['confirm_scope'] or '-'}"
            f" ({'верно' if row['decision_correct'] else 'неверно'})"
            for row in rows
        )

    lines = [
        "# Проверка промпта v4 на DEV2",
        "",
        f"- Условия шага 2: {'выполнены' if verdict['accepted'] else 'не выполнены: ' + '; '.join(verdict['reasons'])}",
        f"- Коммит: {runs[0]['git_sha']}",
        f"- SHA-256 промпта v4: {runs[0]['prompt_sha256']}",
        f"- Верных по прогонам: {numbers(verdict['correct'])}; сумма {verdict['correct_sum']} из 300, порог {V4_MIN_CORRECT}",
        f"- База v3 (1.4.22): {numbers(verdict['base_correct'])}; сумма {sum(verdict['base_correct'])}",
        f"- Улучшение (сумма от {V4_BETTER_FROM}): {'да' if verdict['better'] else 'нет'}",
        f"- Ложных direct: {numbers(verdict['false_direct'])}",
        f"- confirm_unavailable: {numbers(verdict['confirm_unavailable'])}",
        f"- Полоса 0,40: {'подтверждена' if verdict['band_ok'] else 'не подтверждена'}",
        f"- {V4_TARGET}: "
        + ("исправлен во всех прогонах" if verdict["target_fixed"] else "не исправлен, гипотеза 0.28 не подтверждена"),
        f"- Решение отличается от v3: {', '.join(verdict['changed']) or 'нет'}",
        "",
        "## Вопросы",
        "",
    ]
    for item in verdict["questions"]:
        expected = "/".join(str(value) for value in item["expected"] if value)
        lines.append(f"- {item['id']}: {item['question']} Ожидалось {expected}.")
        lines.append(f"  - v3: {result(item['v3'])}")
        lines.append(f"  - v4: {result(item['v4'])}")
    stem = folder / "confirm_ab_dev2_v4_1423_svodka"
    stem.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    stem.with_suffix(".json").write_text(json.dumps(verdict, ensure_ascii=False, indent=2), encoding="utf-8")
    band_stem = folder / "dev_band_dev2_v4_1423"
    write_band(band_stem.with_suffix(".md"), band_stem.with_suffix(".json"), "v4", verdict["band"])
    return verdict


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", choices=("v2", "v3", "v4"), default="v2")
    parser.add_argument("--set", dest="set_name", choices=("dev", "ext"), default="dev")
    parser.add_argument("--stamp", default=datetime.now().strftime("%Y%m%d"))
    parser.add_argument("--v1-prefix", default="")
    args = parser.parse_args(argv)
    folder = ROOT / "reports" / "qa"
    if args.candidate == "v4":
        verdict = write_v4_report(folder)
        print(folder / "confirm_ab_dev2_v4_1423_svodka.md")
        print(f"сумма {verdict['correct_sum']} из 300, ложных direct {sum(verdict['false_direct'])}")
        print("шаг 2 пройден" if verdict["accepted"] else "шаг 2 не пройден: " + "; ".join(verdict["reasons"]))
        if not verdict["target_fixed"]:
            print(f"{V4_TARGET} не исправлен: сообщите владельцу до решения о включении")
        return 0 if verdict["accepted"] else 2
    sha = {"v1": prompt_sha("v1"), args.candidate: prompt_sha(args.candidate)}
    if args.set_name == "dev":
        v1_prefix = args.v1_prefix or ("confirm_ab_v1r" if args.candidate == "v3" else "confirm_ab_v1")
        v1 = load_runs(folder, v1_prefix)
        candidate = load_runs(folder, f"confirm_ab_{args.candidate}")
        stem = f"confirm_ab_{args.candidate}_{args.stamp}" if args.candidate != "v2" else f"confirm_ab_{args.stamp}"
        if args.candidate == "v3":
            stem = f"confirm_ab_v3_{args.stamp}"
        report = write_confirm_ab(v1, candidate, folder, sha, candidate=args.candidate, stem=stem)
        print(report["path"])
        print("accepted", report["verdict"]["accepted"])
        if args.candidate == "v3" and report["verdict"]["accepted"]:
            band = select_band(candidate)
            write_band(folder / f"dev_band_v3_{args.stamp}.md", folder / f"dev_band_v3_{args.stamp}.json", "v3", band)
            print("band", band["selected"])
        return 0
    v1 = load_runs(folder, "confirm_ab_ext_v1")
    candidate = load_runs(folder, f"confirm_ab_ext_{args.candidate}")
    verdict = evaluate_ext(v1, candidate)
    path = write_ext_report(folder, args.candidate, args.stamp, verdict)
    print(path)
    print("accepted", verdict["accepted"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
