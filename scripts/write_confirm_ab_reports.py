"""Собрать отчёты confirm_ab и dev_band по шести готовым прогонам DEV."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.qa_layer.band import select_band, write_confirm_ab

PROMPT_SHA = {
    "v1": "6368ee4a4fa840e4363aa1f6e7ae745b1fbb6e863fd5c8f1028c2c80fda60739",
    "v2": "d73b7c65658e1ec973c3fe6184fac1a4f51bf58d6b668dbb5a1ced0b4a54d4aa",
}


def main() -> int:
    v1 = [json.loads((ROOT / "reports" / "qa" / f"confirm_ab_v1_run{i}.json").read_text(encoding="utf-8")) for i in (1, 2, 3)]
    v2 = [json.loads((ROOT / "reports" / "qa" / f"confirm_ab_v2_run{i}.json").read_text(encoding="utf-8")) for i in (1, 2, 3)]
    report = write_confirm_ab(v1, v2, ROOT / "reports" / "qa", PROMPT_SHA)
    chosen = v2 if report["verdict"]["accepted"] else v1
    band = select_band(chosen)
    lines = [
        "# Выбор полосы подтверждения",
        "",
        f"- Подсказка: {'v2' if report['verdict']['accepted'] else 'v1'}",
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
    out = ROOT / "reports" / "qa"
    (out / "dev_band_20261222.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "dev_band_20261222.json").write_text(json.dumps(band, ensure_ascii=False, indent=2), encoding="utf-8")
    print(report["path"])
    print("accepted", report["verdict"]["accepted"], "band", band["selected"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
