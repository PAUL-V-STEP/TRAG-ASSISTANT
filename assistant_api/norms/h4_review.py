"""Файл просмотра H4: без названия пути, порядок случайный, ключ отдельно."""

from __future__ import annotations

import json
import random
from pathlib import Path


def write_review(path: Path, key_path: Path, rows: list[dict], seed: int = 1) -> None:
    rng = random.Random(seed)
    public = []
    keys = []
    for row in rows:
        pair = [("left", row["answer_a"], row["path_a"]), ("right", row["answer_b"], row["path_b"])]
        rng.shuffle(pair)
        public.append(
            {
                "id": row["id"],
                "question": row["question"],
                "facts": row.get("facts") or [],
                "place": row.get("place") or "",
                "first": pair[0][1],
                "second": pair[1][1],
            }
        )
        keys.append({"id": row["id"], "first": pair[0][2], "second": pair[1][2]})
    path.write_text(json.dumps(public, ensure_ascii=False, indent=2), encoding="utf-8")
    key_path.write_text(json.dumps(keys, ensure_ascii=False, indent=2), encoding="utf-8")
