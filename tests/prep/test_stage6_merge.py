"""Склейка частей, фрагменты и запуск по частям без сети."""

from __future__ import annotations

import json
from pathlib import Path

from trag_prep.fragments import term_fragments
from trag_prep.glossary_work import build_work, candidate_pairs, load_work, save_work
from trag_prep.merge import merge_part_answers
from trag_prep.propose import _apply_pairs, propose_document
from tests.prep.docx_fixture import write_docx


def test_merge_keeps_titles_and_drops_duplicate_target() -> None:
    merged = merge_part_answers(
        "P1",
        [
            {"titles": [{"target": "1.1", "values": ["Первый пункт"], "quote": "Первый пункт"}], "subheadings": []},
            {"titles": [{"target": "1.2", "values": ["Второй пункт"], "quote": "Второй пункт"}], "subheadings": []},
            {"titles": [{"target": "1.1", "values": ["Другое имя"], "quote": "Первый пункт"}], "subheadings": []},
        ],
    )
    targets = [row["target"] for row in merged["titles"]]
    assert targets == ["1.1", "1.2"]
    assert merged["conflicts_merge"]


def test_fragment_stays_inside_paragraph() -> None:
    cleaned = [
        {"id": "p001", "kind": "item", "text": "Насос стенда подаёт масло."},
        {"id": "p002", "kind": "body", "text": "После этого насос стенда останавливают."},
        {"id": "p003", "kind": "item", "text": "Другой пункт про бак."},
    ]
    rows = term_fragments("насос стенда", cleaned, 400)
    assert rows
    assert all("Другой пункт" not in row["text"] for row in rows)
    assert len(rows) <= 2


def test_work_list_scans_paragraphs(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    cleaned = [
        {"id": "p001", "kind": "item", "text": "Проверить насос стенда."},
        {"id": "p002", "kind": "item", "text": "Насос стенда выключен."},
    ]
    rows = build_work(
        doc,
        [{"canonical": "насос стенда", "id": "p001", "quote": "насос стенда", "abbr": [], "same_in_doc": []}],
        cleaned,
    )
    assert rows[0]["paragraphs"] == ["p001", "p002"]
    assert "quote" not in rows[0]


def test_pairs_are_not_all_against_all() -> None:
    rows = [
        {"canonical": "насос стенда", "abbr": [], "paragraphs": ["p001"]},
        {"canonical": "насос линии", "abbr": [], "paragraphs": ["p002"]},
        {"canonical": "бак масла", "abbr": [], "paragraphs": ["p009"]},
    ]
    pairs = candidate_pairs(rows)
    names = {(row["left"], row["right"]) for row in pairs}
    assert ("насос линии", "насос стенда") in names
    assert ("бак масла", "насос стенда") not in names


def test_part_run_merges_without_network(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    write_docx(source, ["1. Раздел", "1.1. Первый пункт стенда.", "1.2. Второй пункт стенда."])
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text(
        "id: sample\nsource: sample.docx\nprofile: general\nsection_style: numbered\nprotected: []\n",
        encoding="utf-8",
    )
    (doc / "rules.yaml").write_text("[]\n", encoding="utf-8")
    (doc / "chunking.yaml").write_text("{}\n", encoding="utf-8")
    cleaned = [
        {"id": "p001", "number": "1", "kind": "heading", "text": "1. Раздел"},
        {"id": "p002", "number": "1.1", "kind": "item", "text": "1.1. Первый пункт стенда."},
        {"id": "p003", "number": "1.2", "kind": "item", "text": "1.2. Второй пункт стенда."},
    ]
    (doc / "out").mkdir()
    (doc / "out" / "cleaned.json").write_text(json.dumps(cleaned, ensure_ascii=False), encoding="utf-8")
    from trag_prep.parts import plan_parts as make_parts
    import yaml

    plan = {
        "P1": make_parts(cleaned, prompt="P1", limit=20),
        "P2": [],
        "P3": [],
        "P4": [],
        "P5": [],
        "P6": [],
        "P7": [],
    }
    (doc / "parts").mkdir()
    (doc / "parts" / "plan.yaml").write_text(yaml.safe_dump(plan, allow_unicode=True), encoding="utf-8")
    answers = {
        "P1-001": '{"titles":[{"target":"1.1","values":["Первый пункт"],"quote":"Первый пункт стенда"}],"subheadings":[]}',
        "P1-002": '{"titles":[{"target":"1.2","values":["Второй пункт"],"quote":"Второй пункт стенда"}],"subheadings":[]}',
    }

    def caller(text: str) -> dict:
        part = "P1-001" if "P1-001" in text else "P1-002"
        return {"text": answers[part], "rub": 0.01, "finish_reason": "stop", "http_status": 200}

    assert len(plan["P1"]) >= 2
    result = propose_document(doc, allow_paid=True, prompt_ids=("P1",), caller=caller, trial=False)
    assert result["ok"] is True
    summary = json.loads((doc / "out" / "propose" / "P1.txt").read_text(encoding="utf-8"))
    targets = [row["target"] for row in summary["titles"]]
    assert "1.1" in targets
    assert "1.2" in targets


def test_truncated_part_does_not_replace_summary(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text("id: sample\nprofile: general\n", encoding="utf-8")
    propose = doc / "out" / "propose"
    propose.mkdir(parents=True)
    good = '{"titles":[{"target":"1.1","values":["Первый пункт"],"quote":"Первый пункт"}],"subheadings":[]}'
    (propose / "P1.txt").write_text(good, encoding="utf-8")
    parts = doc / "out" / "parts"
    parts.mkdir(parents=True)
    (parts / "P1-001.incoming.txt").write_text('{"titles":[{"target":"1.1"', encoding="utf-8")
    assert (propose / "P1.txt").read_text(encoding="utf-8") == good


def test_pair_merge_keeps_full_name_and_moves_abbreviation(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    cleaned = [
        {"id": "p001", "text": "Подъёмник готов к работе."},
        {"id": "p002", "text": "ПД-2 стоит у стены."},
        {"id": "p003", "text": "ПД-2 выключен."},
        {"id": "p004", "text": "Осмотр подъёмника закончен."},
    ]
    save_work(
        doc,
        [
            {"canonical": "ПД-2", "abbr": ["ПД-2"], "variants": ["подъёмник"], "status": "proposed"},
            {"canonical": "Подъёмник", "abbr": [], "variants": ["ПД-2"], "status": "proposed"},
        ],
    )
    _apply_pairs(doc, [{"left": "ПД-2", "right": "Подъёмник", "same": True}], cleaned)
    rows = load_work(doc)
    assert len(rows) == 1
    assert rows[0]["canonical"] == "Подъёмник"
    assert rows[0]["abbr"] == ["ПД-2"]
    assert "ПД-2" not in (rows[0].get("variants") or [])


def test_pair_merge_keeps_more_frequent_full_name(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    cleaned = [
        {"id": "p001", "text": "Насос стенда включён."},
        {"id": "p002", "text": "Насос стенда выключен."},
        {"id": "p003", "text": "Стендовый насос ждёт проверки."},
    ]
    save_work(
        doc,
        [
            {"canonical": "стендовый насос", "abbr": [], "variants": [], "status": "proposed"},
            {"canonical": "насос стенда", "abbr": [], "variants": [], "status": "proposed"},
        ],
    )
    _apply_pairs(doc, [{"left": "стендовый насос", "right": "насос стенда", "same": True}], cleaned)
    rows = load_work(doc)
    assert len(rows) == 1
    assert rows[0]["canonical"] == "насос стенда"
    assert "стендовый насос" in (rows[0].get("variants") or [])


def test_pair_merge_keeps_fuller_name_when_counts_are_equal(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    cleaned = [
        {"id": "p001", "text": "Бак масла готов."},
        {"id": "p002", "text": "Масляный бак готов."},
    ]
    save_work(
        doc,
        [
            {"canonical": "бак масла", "abbr": [], "variants": [], "status": "proposed"},
            {"canonical": "масляный бак", "abbr": [], "variants": [], "status": "proposed"},
        ],
    )
    _apply_pairs(doc, [{"left": "бак масла", "right": "масляный бак", "same": True}], cleaned)
    rows = load_work(doc)
    assert rows[0]["canonical"] == "масляный бак"
    assert "бак масла" in (rows[0].get("variants") or [])
