"""Предварительная и итоговая сборка. Итог — только когда открытых вопросов нет."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import yaml

from trag_prep.check import run_checks
from trag_prep.chunking import chunk_kb, chunk_warnings, metadata_for, validate_chunking
from trag_prep.clean import clean_elements
from trag_prep.catalogs import write_catalogs
from trag_prep.extract import extract_document
from trag_prep.parts import write_plan
from trag_prep.sources import ensure_source_record, source_id_for_extract
from trag_prep.io_text import sha256_file, write_json, write_text
from trag_prep.journal import Journal
from trag_prep.links import find_links
from trag_prep.parse import parse_paragraphs
from trag_prep.profiles import PREP_ROOT, PROJECT_ROOT, load_document, load_profile, load_yaml, merged_rules
from trag_prep.progress import dismiss_progress, reset_progress
from trag_prep.glossary import apply_glossary_expansion, record_glossary_texts
from trag_prep.questions import apply_external_marks, apply_link_decisions, apply_text_edits, approved_titles, clear_needs_rebuild, ensure_questions, load_decisions, open_count
from trag_prep.structure import build_sections, render_kb


def current_build_dir(document_dir: Path) -> Path:
    final_dir = document_dir / "out"
    preview_dir = final_dir / "preview"
    final_manifest = final_dir / "manifest.json"
    preview_manifest = preview_dir / "manifest.json"
    if final_manifest.is_file() and preview_manifest.is_file():
        if preview_manifest.stat().st_mtime > final_manifest.stat().st_mtime:
            return preview_dir
        return final_dir
    if final_manifest.is_file():
        return final_dir
    return preview_dir


def load_chunking(document_dir: Path, profile_name: str) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for path in (
        PREP_ROOT / "_base" / "chunking.yaml",
        PREP_ROOT / "_profiles" / profile_name / "chunking.yaml",
        document_dir / "chunking.yaml",
    ):
        data = load_yaml(path) or {}
        if isinstance(data, dict):
            merged = _deep_merge(merged, data)
    if merged.get("mode") == "sections":
        merged["overlap"] = 0
    validate_chunking(merged)
    return merged


def build_document(document_dir: Path, *, preview_only: bool = True) -> dict[str, Any]:
    dismiss_progress(document_dir)
    document = load_document(document_dir)
    profile = load_profile(str(document["profile"]))
    source = Path(document["source"])
    if not source.is_absolute():
        source = PROJECT_ROOT / source
    settings = load_chunking(document_dir, str(document["profile"]))
    extracted = extract_document(
        source,
        expected_sha256=document.get("sha256"),
        section_style=str(document.get("section_style") or profile.get("section_style")),
        source_id=source_id_for_extract(document),
    )
    paragraphs = extracted["blocks"]
    source_id = str(document.get("source_id") or "s01")
    ensure_source_record(document_dir, {**document, "source_id": source_id})
    write_catalogs(document_dir, extracted, source_id)
    parsed = parse_paragraphs(paragraphs, document)
    rules = merged_rules(document_dir, str(document["profile"]))
    cleaned = clean_elements(
        parsed,
        rules,
        critical_words=list(profile.get("critical_words") or []),
        protected=list(document.get("protected") or []),
    )
    cleaned = apply_text_edits(cleaned, load_decisions(document_dir))
    sections, _notes = _prepared_sections(cleaned, document, document_dir, settings)
    kb_text = render_kb(sections)
    kb_again = render_kb(_prepared_sections(cleaned, document, document_dir, settings)[0])
    chunks = chunk_kb(kb_text, sections, settings)
    chunks_again = chunk_kb(kb_again, sections, settings)
    links = find_links(sections, chunks, document, settings)
    decisions = ensure_questions(document_dir, cleaned, links)
    cleaned = apply_external_marks(cleaned, decisions)
    write_json(document_dir / "out" / "cleaned.json", cleaned)
    document = {**document, "approved_titles": approved_titles(decisions)}
    sections, glossary_notes = _prepared_sections(cleaned, document, document_dir, settings)
    kb_text = render_kb(sections)
    kb_again = render_kb(_prepared_sections(cleaned, document, document_dir, settings)[0])
    record_glossary_texts(cleaned, sections)
    write_json(document_dir / "out" / "cleaned.json", cleaned)
    write_plan(document_dir, cleaned, source_id)
    chunks = chunk_kb(kb_text, sections, settings)
    chunks_again = chunk_kb(kb_again, sections, settings)
    links = find_links(sections, chunks, document, settings)
    links = apply_link_decisions(links, decisions)
    run_checks(
        paragraphs=paragraphs,
        elements=cleaned,
        kb_text=kb_text,
        kb_text_again=kb_again,
        chunks=chunks,
        chunks_again=chunks_again,
        links=links,
        critical_words=list(profile.get("critical_words") or []),
    )
    open_questions = open_count(decisions)
    final = (not preview_only) and open_questions == 0
    out = document_dir / "out" / ("preview" if not final else "")
    if final:
        out = document_dir / "out"
    _write_outputs(
        out,
        document_dir=document_dir,
        document=document,
        source=source,
        kb_text=kb_text,
        chunks=chunks,
        links=links,
        settings=settings,
        cleaned=cleaned,
        final=final,
        open_questions=open_questions,
        glossary_notes=glossary_notes,
    )
    journal = Journal(out / "log.jsonl", str(document.get("id")))
    journal.add("build", "message", str(out), "сборка проверена", "смотреть предварительные файлы")
    journal.save()
    clear_needs_rebuild(document_dir)
    return {
        "final": final,
        "open_questions": open_questions,
        "chunks": len(chunks),
        "links": len(links),
        "warnings": chunk_warnings(chunks, settings),
        "out": str(out),
    }


def clear_build(document_dir: Path) -> dict[str, Any]:
    """Удаляет внутреннее представление сборки и историю работы с ней. Исходник и настройки документа не трогает."""
    reset_progress()
    removed = []
    for name in ("decisions.yaml", "glossary.yaml", "query_variants.yaml", "figures.yaml", "tables.yaml", "glossary_work.yaml"):
        path = document_dir / name
        if path.is_file():
            path.unlink()
            removed.append(name)
    for name in ("out", "prompts", "parts", "sources"):
        path = document_dir / name
        if path.exists():
            shutil.rmtree(path)
            removed.append(name)
    return {"ok": True, "removed": removed}


def trial_chunks(document_dir: Path, size: int | None, overlap: int | None) -> dict[str, Any]:
    document = load_document(document_dir)
    profile = load_profile(str(document["profile"]))
    source = Path(document["source"])
    if not source.is_absolute():
        source = PROJECT_ROOT / source
    settings = load_chunking(document_dir, str(document["profile"]))
    if size is not None:
        settings["size"] = size
    if overlap is not None:
        settings["overlap"] = overlap
    if settings.get("mode") == "sections":
        settings["overlap"] = 0
    validate_chunking(settings)
    paragraphs = extract_document(
        source,
        expected_sha256=document.get("sha256"),
        section_style=str(document.get("section_style") or profile.get("section_style")),
        source_id=source_id_for_extract(document),
    )["blocks"]
    parsed = parse_paragraphs(paragraphs, document)
    cleaned = clean_elements(
        parsed,
        merged_rules(document_dir, str(document["profile"])),
        critical_words=list(profile.get("critical_words") or []),
        protected=list(document.get("protected") or []),
    )
    sections, _notes = _prepared_sections(cleaned, document, document_dir, settings)
    kb_text = render_kb(sections)
    chunks = chunk_kb(kb_text, sections, settings)
    lengths = [len(chunk["text"]) for chunk in chunks]
    return {
        "size": settings["size"],
        "overlap": settings["overlap"],
        "chunks": len(chunks),
        "avg": round(sum(lengths) / len(lengths), 1) if lengths else 0,
        "max": max(lengths) if lengths else 0,
        "longer_than_size": sum(1 for length in lengths if length > int(settings["size"])),
        "word_breaks": sum(1 for chunk in chunks if chunk.get("word_break")),
    }


def _write_outputs(
    out: Path,
    *,
    document_dir: Path,
    document: dict[str, Any],
    source: Path,
    kb_text: str,
    chunks: list[dict[str, Any]],
    links: list[dict[str, Any]],
    settings: dict[str, Any],
    cleaned: list[dict[str, Any]],
    final: bool,
    open_questions: int,
    glossary_notes: list[str] | None = None,
) -> None:
    out.mkdir(parents=True, exist_ok=True)
    write_text(out / "kb.txt", kb_text)
    lines = []
    for chunk in chunks:
        row = {
            "chunk_id": chunk["chunk_id"],
            "position": chunk["position"],
            "text": chunk["text"],
            "metadata": metadata_for(chunk, chunks, settings, document),
        }
        lines.append(json.dumps(row, ensure_ascii=False))
    write_text(out / "chunks.jsonl", "\n".join(lines))
    write_text(out / "links.jsonl", "\n".join(json.dumps(row, ensure_ascii=False) for row in links))
    from trag_prep.catalogs import load_catalog

    figures = load_catalog(document_dir, "figures.yaml")
    tables = load_catalog(document_dir, "tables.yaml")
    report = [
        "# Отчёт предварительной сборки",
        "",
        f"Открытых вопросов: {open_questions}",
        f"Рисунков: {len(figures)}",
        f"Таблиц: {len(tables)}",
        "",
    ]
    for element in cleaned:
        for change in element.get("changes") or []:
            report.append(f"- {element['id']}: правило {change['rule']}, вид {change['kind']}")
    if glossary_notes:
        report.append("")
        report.extend(glossary_notes)
    write_text(out / "report.md", "\n".join(report))
    from trag_prep.glossary import write_glossary_file

    write_glossary_file(document_dir, out)
    from trag_prep.queries import write_query_file

    write_query_file(document_dir, out)
    manifest = {
        "final": final,
        "open_questions": open_questions,
        "source_sha256": sha256_file(source),
        "kb_sha256": sha256_file(out / "kb.txt"),
        "chunks_sha256": sha256_file(out / "chunks.jsonl"),
    }
    write_json(out / "manifest.json", manifest)


def _prepared_sections(
    elements: list[dict[str, Any]],
    document: dict[str, Any],
    document_dir: Path,
    settings: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[str]]:
    sections = build_sections(elements, document, context_line=bool(settings.get("context_line", True)))
    notes = apply_glossary_expansion(sections, document_dir)
    return sections, notes


def _deep_merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result
