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

PROMPT_FILES = {
    "v1": ROOT / "assistant_api" / "prompts" / "qa_confirm_ru_v1.txt",
    "v2": ROOT / "assistant_api" / "prompts" / "qa_confirm_ru_v2.txt",
    "v3": ROOT / "assistant_api" / "prompts" / "qa_confirm_ru_v3.txt",
}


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", choices=("v2", "v3"), default="v2")
    parser.add_argument("--set", dest="set_name", choices=("dev", "ext"), default="dev")
    parser.add_argument("--stamp", default=datetime.now().strftime("%Y%m%d"))
    parser.add_argument("--v1-prefix", default="")
    args = parser.parse_args(argv)
    folder = ROOT / "reports" / "qa"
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
