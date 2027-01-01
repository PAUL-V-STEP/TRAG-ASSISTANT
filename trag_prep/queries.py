"""Варианты запросов: отдельный файл, больше глоссария."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from trag_prep.errors import PrepError
from trag_prep.glossary import lemma_key, term_key
from trag_prep.io_text import write_text
from trag_prep.profiles import load_yaml


def query_path(document_dir: Path) -> Path:
    return document_dir / "query_variants.yaml"


def _clean_list(values: list[Any]) -> list[str]:
    rows: list[str] = []
    seen: set[str] = set()
    for raw in values or []:
        text = " ".join(str(raw or "").split())
        key = term_key(text)
        if not text or key in seen:
            continue
        seen.add(key)
        rows.append(text)
    return rows


def _status(value: Any) -> str:
    status = str(value or "proposed")
    return status if status in {"proposed", "approved", "rejected"} else "proposed"


def _merge_list(current: list[Any], incoming: list[Any]) -> list[str]:
    return _clean_list([*(current or []), *(incoming or [])])


def normalize_query_row(row: dict[str, Any]) -> dict[str, Any] | None:
    name = " ".join(str(row.get("canonical") or "").split())
    if not name:
        return None
    return {
        "canonical": name,
        "abbr": _clean_list(row.get("abbr") or []),
        "variants": _clean_list(row.get("variants") or row.get("same_in_doc") or []),
        "query_variants": _clean_list(row.get("query_variants") or []),
        "status": _status(row.get("status") or row.get("query_status")),
    }


def merge_query_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    for raw in rows:
        item = normalize_query_row(raw)
        if item is None:
            continue
        key = lemma_key(item["canonical"]) or term_key(item["canonical"])
        current = index.get(key)
        if current is None:
            merged.append(item)
            index[key] = item
            continue
        current["abbr"] = _merge_list(current.get("abbr") or [], item.get("abbr") or [])
        current["variants"] = _merge_list(current.get("variants") or [], item.get("variants") or [])
        current["query_variants"] = _merge_list(current.get("query_variants") or [], item.get("query_variants") or [])
        if current.get("status") != "approved" and item.get("status") == "approved":
            current["status"] = "approved"
    return merged


def load_query_rows(document_dir: Path) -> list[dict[str, Any]]:
    data = load_yaml(query_path(document_dir)) or []
    if not isinstance(data, list):
        return []
    return merge_query_rows(data)


def save_query_rows(document_dir: Path, rows: list[dict[str, Any]]) -> None:
    merged = merge_query_rows(rows)
    write_text(query_path(document_dir), yaml.safe_dump(merged, allow_unicode=True, sort_keys=False) if merged else "[]\n")


def apply_p3_query_rows(document_dir: Path, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    incoming = []
    for row in rows:
        incoming.append(
            {
                "canonical": row.get("canonical"),
                "abbr": row.get("abbr") or [],
                "variants": row.get("same_in_doc") or row.get("variants") or [],
                "query_variants": row.get("query_variants") or [],
                "status": "proposed",
            }
        )
    merged = merge_query_rows([*load_query_rows(document_dir), *incoming])
    save_query_rows(document_dir, merged)
    return merged


def load_p3_query_variants(document_dir: Path) -> dict[str, Any]:
    path = document_dir / "out" / "propose" / "P3C.txt"
    if not path.is_file():
        path = document_dir / "out" / "propose" / "P3.txt"
    if not path.is_file():
        raise PrepError("Ответа P3C ещё нет.", "варианты запросов", "сначала получить предложения P3C")
    from trag_prep.verify import parse_answer

    try:
        data = parse_answer(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        raise PrepError("Ответ P3C не разобран.", str(path.name), "проверить файл предложений и повторить") from None
    incoming = []
    skipped = 0
    for row in data.get("entries") or []:
        item = normalize_query_row(
            {
                "canonical": row.get("canonical"),
                "abbr": row.get("abbr") or [],
                "variants": row.get("same_in_doc") or row.get("variants") or [],
                "query_variants": row.get("query_variants") or [],
                "status": "proposed",
            }
        )
        if item is None:
            skipped += 1
            continue
        incoming.append(item)
    merged = merge_query_rows([*load_query_rows(document_dir), *incoming])
    return {
        "ok": True,
        "loaded": len(incoming),
        "skipped": skipped,
        "total": len(merged),
        "entries": merged,
        "message": f"Из P3C загружено записей: {len(incoming)}. Всего в списке: {len(merged)}. Сохраните список после проверки.",
    }


def write_query_file(document_dir: Path, out_dir: Path) -> None:
    rows = [row for row in load_query_rows(document_dir) if row.get("status") == "approved"]
    write_text(out_dir / "query_variants.yaml", yaml.safe_dump(rows, allow_unicode=True, sort_keys=False) if rows else "[]\n")
