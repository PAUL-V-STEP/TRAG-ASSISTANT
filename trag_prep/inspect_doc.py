"""Осмотр документа до обработки. Ничего не меняет и не вызывает модель."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from trag_prep.extract import extract_document
from trag_prep.sources import source_id_for_extract
from trag_prep.parse import parse_paragraphs
from trag_prep.profiles import load_profile, merged_rules
from trag_prep.rules import apply_rule_text


def inspect_document(
    source: Path,
    profile_name: str,
    document: dict[str, Any] | None = None,
) -> dict[str, Any]:
    profile = load_profile(profile_name)
    document = document or {}
    section_style = str(document.get("section_style") or profile.get("section_style") or "numbered")
    extracted = extract_document(
        source,
        expected_sha256=document.get("sha256"),
        section_style=section_style,
        source_id=source_id_for_extract(document),
        stop_on_numbering=False,
    )
    paragraphs = extracted["blocks"]
    nonempty = [row for row in paragraphs if not row["empty"]]
    chars = sum(len(row["text"]) for row in nonempty)
    parsed = parse_paragraphs(paragraphs, {**profile, **document})
    rules = []
    document_dir = Path(document["dir"]) if document.get("dir") else None
    if document_dir:
        rules = merged_rules(document_dir, profile_name)
    else:
        from trag_prep.profiles import PREP_ROOT, load_yaml

        rules = list(load_yaml(PREP_ROOT / "_base" / "rules.yaml") or [])
        rules.extend(load_yaml(PREP_ROOT / "_profiles" / profile_name / "rules.yaml") or [])
    fired = []
    for rule in rules:
        hits = 0
        for row in nonempty:
            if apply_rule_text(rule, row["text"]) != row["text"]:
                hits += 1
        if hits:
            fired.append({"id": rule["id"], "paragraphs": hits})
    unknown = []
    for row in nonempty:
        text = row["text"]
        if text.startswith("–") or text.startswith("*"):
            unknown.append({"id": row["id"], "reason": "незнакомый маркер"})
    links = _find_links(nonempty, profile)
    abbreviations = sorted(
        {
            token
            for row in nonempty
            for token in re.findall(r"\b[А-ЯA-Z]{2,}(?:-\d+)?\b", row["text"])
        }
    )
    return {
        "paragraphs": len(paragraphs),
        "nonempty": len(nonempty),
        "empty": len(paragraphs) - len(nonempty),
        "chars": chars,
        "section_style": section_style,
        "numbered": sum(1 for row in parsed if row.get("number")),
        "tables": len(extracted["tables"]),
        "drawings": len(extracted["figures"]),
        "auto_number": bool(extracted.get("auto_number")),
        "revisions": int(extracted.get("revisions") or 0),
        "skips": list(extracted.get("skips") or []),
        "abbreviations": abbreviations,
        "links": links,
        "rules_fired": fired,
        "unknown": unknown,
        "unrecognized": [row["id"] for row in parsed if row.get("unrecognized")],
    }


def _find_links(paragraphs: list[dict], profile: dict) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    patterns = profile.get("link_patterns") or {}
    for kind, items in patterns.items():
        for pattern in items:
            compiled = re.compile(pattern)
            for row in paragraphs:
                if compiled.search(row["text"]):
                    found.append({"id": row["id"], "kind": kind})
    return found
