"""Каталоги рисунков и таблиц. Подписи в Git не попадают."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from trag_prep.io_text import write_json, write_text


def write_catalogs(document_dir: Path, extracted: dict[str, Any], source_id: str = "s01") -> None:
    figures = list(extracted.get("figures") or [])
    tables = list(extracted.get("tables") or [])
    write_text(
        document_dir / "figures.yaml",
        yaml.safe_dump(figures, allow_unicode=True, sort_keys=False) if figures else "[]\n",
    )
    write_text(
        document_dir / "tables.yaml",
        yaml.safe_dump(tables, allow_unicode=True, sort_keys=False) if tables else "[]\n",
    )
    out = document_dir / "out" / "sources" / source_id
    write_json(out / "extract.json", extracted.get("blocks") or [])


def load_catalog(document_dir: Path, name: str) -> list[dict[str, Any]]:
    path = document_dir / name
    if not path.is_file():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    return data if isinstance(data, list) else []
