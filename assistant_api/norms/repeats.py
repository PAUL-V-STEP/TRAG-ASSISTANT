"""Точные повторы нового пути. Файл отдельно от снимка публикации."""

from __future__ import annotations

import json
from pathlib import Path

from assistant_api.norms.forms import normalize_form


class RepeatStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.rows: list[dict] = []
        if self.path.exists():
            self.rows = json.loads(self.path.read_text(encoding="utf-8"))

    def key(
        self,
        question: str,
        *,
        product_id: str,
        execution: str,
        conditions: str,
        document_id: str,
        publication_id: str,
        index_version: str,
        model: str,
        prompt_version: str,
        rule_version: str,
    ) -> str:
        return "|".join(
            [
                normalize_form(question),
                product_id,
                execution,
                conditions,
                document_id,
                publication_id,
                index_version,
                model,
                prompt_version,
                rule_version,
            ]
        )

    def get(self, key: str) -> dict | None:
        for row in self.rows:
            if row["key"] == key:
                return row
        return None

    def put(self, key: str, topic_ids: list[str], norm_versions: list[list]) -> None:
        self.rows = [row for row in self.rows if row["key"] != key]
        self.rows.append({"key": key, "topic_ids": topic_ids, "norm_versions": norm_versions})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.rows, ensure_ascii=False), encoding="utf-8")

    def drop_publication(self, publication_id: str) -> None:
        self.rows = [row for row in self.rows if f"|{publication_id}|" not in row["key"]]
        if self.path.exists() or self.rows:
            self.path.write_text(json.dumps(self.rows, ensure_ascii=False), encoding="utf-8")
