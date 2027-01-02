"""Этап 2: предварительная сборка, нарезка, ссылки, проверки. Данные вымышленные."""

from __future__ import annotations

import json
import os
from pathlib import Path

from tests.prep.docx_fixture import write_docx
from trag_prep.build import build_document, current_build_dir
from trag_prep.chunking import chunk_kb, covers_text, validate_chunking
from trag_prep.errors import PrepError
from trag_prep.links import find_links
from trag_prep.structure import build_sections, render_kb

SETTINGS = {
    "mode": "sections",
    "size": 200,
    "overlap": 0,
    "split_at": "sentence",
    "overlap_start": "word",
    "heading_max_chars": 120,
    "context_line": True,
    "warn_short": 0,
    "warn_word_break": True,
    "metadata": {"enabled": True},
    "links": {"explicit": True, "by_term": False, "external": ["standard"], "on_broken": "stop"},
}


def _document_dir(tmp_path: Path) -> Path:
    source = tmp_path / "sample.docx"
    write_docx(
        source,
        [
            "1. Раздел",
            "1.1. Первый пункт содержит достаточно длинный текст, чтобы его можно было разрезать на части без потери смысла.",
            "1.2. Второй пункт ссылается на шаг и стандарт.",
            "А) Подготовить место.",
            "Б) Выполнить работу см. п. А и ГОСТ 1-1.",
        ],
    )
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text(
        "\n".join(
            [
                "id: sample",
                f"source: {source.as_posix()}",
                "profile: general",
                "designation: Учебный документ",
                "section_style: numbered",
                "heading_rest_max: 80",
                "protected: []",
                "join_rules: []",
                "missing_docs: []",
            ]
        ),
        encoding="utf-8",
    )
    (doc / "rules.yaml").write_text("[]\n", encoding="utf-8")
    (doc / "chunking.yaml").write_text("size: 200\noverlap: 0\n", encoding="utf-8")
    return doc


def test_preview_build_does_not_write_final_files(tmp_path: Path) -> None:
    doc = _document_dir(tmp_path)
    result = build_document(doc, preview_only=True)
    assert result["final"] is False
    assert (doc / "out" / "preview" / "kb.txt").is_file()
    assert not (doc / "out" / "kb.txt").exists()
    manifest = json.loads((doc / "out" / "preview" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["final"] is False
    kb = (doc / "out" / "preview" / "kb.txt").read_bytes()
    assert not kb.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in kb


def test_current_build_dir_follows_latest_manifest(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    preview = doc / "out" / "preview"
    preview.mkdir(parents=True)
    preview_manifest = preview / "manifest.json"
    final_manifest = doc / "out" / "manifest.json"
    preview_manifest.write_text("{}", encoding="utf-8")
    assert current_build_dir(doc) == preview
    final_manifest.write_text("{}", encoding="utf-8")
    os.utime(preview_manifest, (1, 1))
    os.utime(final_manifest, (2, 2))
    assert current_build_dir(doc) == doc / "out"
    os.utime(preview_manifest, (3, 3))
    assert current_build_dir(doc) == preview


def test_two_preview_builds_have_same_hash(tmp_path: Path) -> None:
    doc = _document_dir(tmp_path)
    build_document(doc, preview_only=True)
    first = (doc / "out" / "preview" / "manifest.json").read_text(encoding="utf-8")
    build_document(doc, preview_only=True)
    second = (doc / "out" / "preview" / "manifest.json").read_text(encoding="utf-8")
    assert json.loads(first)["kb_sha256"] == json.loads(second)["kb_sha256"]


def test_both_chunk_modes_cover_text() -> None:
    sections = build_sections(
        [
            {
                "id": "p001",
                "source_ids": ["p001"],
                "kind": "heading",
                "number": "1",
                "text": "1. Раздел",
            },
            {
                "id": "p002",
                "source_ids": ["p002"],
                "kind": "item",
                "number": "1.1",
                "text": "1.1. " + ("слово " * 80),
            },
        ],
        {"designation": "Учебный документ"},
    )
    kb = render_kb(sections)
    assert sections[1]["heading"] == "1.1"
    assert "слово" not in sections[1]["heading"]
    for mode in ("sections", "continuous"):
        settings = dict(SETTINGS)
        settings["mode"] = mode
        chunks = chunk_kb(kb, sections, settings)
        assert chunks
        assert covers_text(kb, chunks)
        if mode == "sections":
            assert all(len(chunk["sections"]) <= 1 for chunk in chunks)


def test_word_overlap_does_not_start_inside_word() -> None:
    sections = build_sections(
        [
            {
                "id": "p001",
                "source_ids": ["p001"],
                "kind": "item",
                "number": "1.1",
                "text": "1.1. " + ("длинноеслово " * 40),
            }
        ],
        {"designation": "Учебный документ"},
    )
    kb = render_kb(sections)
    settings = dict(SETTINGS)
    settings["mode"] = "continuous"
    settings["overlap"] = 40
    chunks = chunk_kb(kb, sections, settings)
    assert all(not chunk["word_break"] for chunk in chunks)


def test_step_letter_link_is_internal(tmp_path: Path) -> None:
    doc = _document_dir(tmp_path)
    source = Path(tmp_path / "sample.docx")
    write_docx(
        source,
        [
            "1. Раздел",
            "1.1. Состав работ.",
            "Б) Приготовить раствор.",
            "Г) Применить раствор см. п.Б.",
        ],
    )
    build_document(doc, preview_only=True)
    links = [
        json.loads(line)
        for line in (doc / "out" / "preview" / "links.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    step_links = [row for row in links if row["target"] == "Б"]
    assert step_links
    assert all(row["kind"] == "internal" for row in step_links)


def test_broken_link_stops_build(tmp_path: Path) -> None:
    doc = _document_dir(tmp_path)
    source = Path(tmp_path / "sample.docx")
    write_docx(source, ["1. Раздел", "1.1. Смотри пункт 9.9."])
    try:
        build_document(doc, preview_only=True)
    except PrepError as exc:
        assert "раздел" in exc.happened.lower() or "Ссылка" in exc.happened
    else:
        raise AssertionError("broken link must stop build")


def test_section_title_inside_subsection_is_not_a_link() -> None:
    sections = [
        {
            "number": "1",
            "title": "Порядок проверки",
            "heading": "1 Порядок проверки",
            "temporary_title": False,
            "blocks": [],
        },
        {
            "number": "1.1",
            "title": "",
            "heading": "1.1",
            "temporary_title": True,
            "blocks": [],
        },
    ]
    chunks = [
        {
            "chunk_id": "c1",
            "position": 0,
            "text": "1.1. Порядок проверки выполняют перед началом работы.",
            "sections": ["1.1"],
        }
    ]
    links = find_links(sections, chunks, {}, {"links": {"explicit": False, "by_term": True}})
    assert [row for row in links if row["kind"] == "by_term"] == []


def test_section_title_in_other_section_keeps_found_line() -> None:
    sections = [
        {
            "number": "1",
            "title": "Порядок проверки",
            "heading": "1 Порядок проверки",
            "temporary_title": False,
            "blocks": [],
        },
        {
            "number": "2",
            "title": "Другой раздел",
            "heading": "2 Другой раздел",
            "temporary_title": False,
            "blocks": [],
        },
    ]
    chunks = [
        {
            "chunk_id": "c2",
            "position": 1,
            "text": "2.1. Работу выполняют по разделу про порядок проверки узла.",
            "sections": ["2.1"],
        }
    ]
    links = find_links(sections, chunks, {}, {"links": {"explicit": False, "by_term": True}})
    found = [row for row in links if row["kind"] == "by_term"]
    assert len(found) == 1
    assert found[0]["target"] == "1"
    assert found[0]["quote"] == "2.1. Работу выполняют по разделу про порядок проверки узла."


def test_invalid_overlap_rejected() -> None:
    settings = dict(SETTINGS)
    settings["mode"] = "continuous"
    settings["overlap"] = 150
    try:
        validate_chunking(settings)
    except PrepError as exc:
        assert "Перекрытие" in exc.happened
    else:
        raise AssertionError("overlap must be rejected")


def test_section_mode_rejects_overlap() -> None:
    settings = dict(SETTINGS)
    settings["overlap"] = 40
    try:
        validate_chunking(settings)
    except PrepError as exc:
        assert "разделам" in exc.happened
    else:
        raise AssertionError("section overlap must be rejected")


def test_continuous_chunk_lists_section_without_heading() -> None:
    sections = build_sections(
        [
            {
                "id": "p001",
                "source_ids": ["p001"],
                "kind": "item",
                "number": "1.1",
                "text": "1.1. " + ("слово " * 30),
            },
            {
                "id": "p002",
                "source_ids": ["p002"],
                "kind": "item",
                "number": "1.2",
                "text": "1.2. Короткий хвост.",
            },
        ],
        {"designation": "Учебный документ"},
    )
    kb = render_kb(sections)
    settings = dict(SETTINGS)
    settings["mode"] = "continuous"
    settings["size"] = 200
    settings["overlap"] = 0
    chunks = chunk_kb(kb, sections, settings)
    assert any("1.1" in chunk["sections"] and not chunk["text"].startswith("1.1") for chunk in chunks)
    assert any(chunk["sections"] == ["1.2"] and "1.2" not in chunk["text"] for chunk in chunks)
    assert all(chunk["sections"] for chunk in chunks)


def test_chunk_metadata_writes_section_list(tmp_path: Path) -> None:
    doc = _document_dir(tmp_path)
    build_document(doc, preview_only=True)
    rows = [
        json.loads(line)
        for line in (doc / "out" / "preview" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert rows
    for row in rows:
        sections = json.loads(row["metadata"]["sections"])
        assert sections
        assert row["metadata"]["section"] == sections[0]
