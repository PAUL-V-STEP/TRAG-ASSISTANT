"""Расширенный рабочий список терминов между P3A и P3B."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from trag_prep.fragments import term_fragments
from trag_prep.glossary import lemma_key, load_entries, merge_entry, normalize_glossary_row, term_key
from trag_prep.io_text import write_text

_WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z0-9-]+")


def work_path(document_dir: Path) -> Path:
    return document_dir / "glossary_work.yaml"


def load_work(document_dir: Path) -> list[dict[str, Any]]:
    path = work_path(document_dir)
    if not path.is_file():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    return data if isinstance(data, list) else []


def glossary_for_screen(document_dir: Path) -> tuple[list[dict[str, Any]], str]:
    work = load_work(document_dir)
    if work:
        return work, "work"
    return load_entries(document_dir), "final"


def save_work(document_dir: Path, rows: list[dict[str, Any]]) -> None:
    write_text(work_path(document_dir), yaml.safe_dump(rows, allow_unicode=True, sort_keys=False) if rows else "[]\n")


def build_work(document_dir: Path, accepted: list[dict[str, Any]], cleaned: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    for row in accepted:
        item = normalize_glossary_row(
            {
                "canonical": row.get("canonical"),
                "abbr": row.get("abbr") or [],
                "variants": row.get("same_in_doc") or row.get("variants") or [],
                "status": "proposed",
            }
        )
        name = str(item.get("canonical") or "").strip()
        if not name:
            continue
        key = lemma_key(name) or term_key(name)
        if key in index:
            merge_entry(index[key], item)
            continue
        merged.append(item)
        index[key] = item
    for item in merged:
        places = scan_places(item, cleaned)
        item["uses"] = len(places)
        item["paragraphs"] = places
        item.pop("quote", None)
        item.pop("id", None)
    save_work(document_dir, merged)
    return merged


def scan_places(item: dict[str, Any], cleaned: list[dict[str, Any]]) -> list[str]:
    names = [str(item.get("canonical") or ""), *(item.get("abbr") or []), *(item.get("variants") or [])]
    found: list[str] = []
    for row in cleaned:
        text = str(row.get("text") or "")
        if any(_whole_word(text, name) for name in names if str(name).strip()):
            found.append(str(row.get("id")))
    return found


def candidate_pairs(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    pairs: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for index, left in enumerate(rows):
        blocked = {term_key(item) for item in (left.get("do_not_merge") or [])}
        for right in rows[index + 1 :]:
            if term_key(right.get("canonical")) in blocked or term_key(left.get("canonical")) in {
                term_key(item) for item in (right.get("do_not_merge") or [])
            }:
                continue
            if not _close(left, right):
                continue
            key = tuple(sorted((str(left.get("canonical")), str(right.get("canonical")))))
            if key in seen:
                continue
            seen.add(key)
            pairs.append({"left": key[0], "right": key[1]})
    return pairs


def pair_payload(pair: dict[str, str], rows: list[dict[str, Any]], cleaned: list[dict[str, Any]]) -> dict[str, Any]:
    from trag_prep.propose import load_prep_settings

    settings = load_prep_settings()
    by_name = {str(row.get("canonical")): row for row in rows}
    left = by_name.get(pair["left"]) or {"canonical": pair["left"]}
    right = by_name.get(pair["right"]) or {"canonical": pair["right"]}
    return {
        "left": left.get("canonical"),
        "right": right.get("canonical"),
        "left_fragments": term_fragments(str(left.get("canonical") or ""), cleaned, int(settings["context_bytes"])),
        "right_fragments": term_fragments(str(right.get("canonical") or ""), cleaned, int(settings["context_bytes"])),
    }


def term_payload(row: dict[str, Any], cleaned: list[dict[str, Any]]) -> dict[str, Any]:
    from trag_prep.propose import load_prep_settings

    settings = load_prep_settings()
    names = [str(row.get("canonical") or ""), *(row.get("abbr") or []), *(row.get("variants") or [])]
    fragments = []
    for name in names:
        fragments.extend(term_fragments(name, cleaned, int(settings["context_bytes"])))
        if len(fragments) >= 2:
            break
    return {
        "canonical": row.get("canonical"),
        "abbr": row.get("abbr") or [],
        "uses": row.get("uses") or 0,
        "fragments": fragments[:2],
    }


def _close(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_words = set(_WORD_RE.findall(str(left.get("canonical") or "").casefold()))
    right_words = set(_WORD_RE.findall(str(right.get("canonical") or "").casefold()))
    if left_words & right_words:
        return True
    left_abbr = {str(item).casefold() for item in (left.get("abbr") or [])}
    right_abbr = {str(item).casefold() for item in (right.get("abbr") or [])}
    if left_abbr & right_abbr:
        return True
    if str(left.get("canonical") or "").casefold() in right_abbr or str(right.get("canonical") or "").casefold() in left_abbr:
        return True
    left_places = set(left.get("paragraphs") or [])
    right_places = set(right.get("paragraphs") or [])
    return bool(left_places & right_places)


def _whole_word(text: str, name: str) -> bool:
    needle = " ".join(str(name or "").split())
    if not needle:
        return False
    return re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", text, re.IGNORECASE) is not None


def load_glossary_or_work(document_dir: Path) -> list[dict[str, Any]]:
    work = load_work(document_dir)
    return work or load_entries(document_dir)
