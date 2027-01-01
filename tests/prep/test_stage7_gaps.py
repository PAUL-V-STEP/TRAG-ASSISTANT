"""Кандидаты противоречий, нарезка таблицы, порог и повтор недостающего."""

from __future__ import annotations

import json
from pathlib import Path

from trag_prep.chunking import split_table_text
from trag_prep.conflicts import conflict_candidates
from trag_prep.glossary import save_settings
from trag_prep.glossary_work import glossary_for_screen, save_work
from trag_prep.propose import part_request


def test_number_candidates_are_short() -> None:
    cleaned = [
        {"id": "p001", "kind": "item", "text": "Давление масла 10 бар."},
        {"id": "p002", "kind": "item", "text": "Давление масла 12 бар."},
        {"id": "p003", "kind": "item", "text": "Осмотр бака без числа."},
    ]
    rows = conflict_candidates(cleaned)
    assert rows
    assert rows[0]["kind"] == "number"
    assert len(rows[0]["items"]) == 2
    plain = conflict_candidates(
        [
            {"id": "p010", "kind": "heading", "text": "4.1. ОБЩИЕ УКАЗАНИЯ"},
            {"id": "p011", "kind": "heading", "text": "4.2. УКАЗАНИЯ МЕР"},
        ]
    )
    assert plain == []


def test_table_chunks_repeat_fields_and_keep_rows() -> None:
    text = "\n".join(
        [
            "Поля таблицы: угол: Показатель. столбцы: Норма",
            "Показатель | Норма",
            "Давление | 10",
            "Температура | 20",
            "Уровень | 30",
        ]
    )
    parts = split_table_text(text, 70)
    assert len(parts) >= 2
    assert all(part.startswith("Поля таблицы:") for part in parts)
    assert "Показатель | Норма" in parts[0]
    assert "Показатель | Норма" not in parts[1]
    assert all("|" in part for part in parts)


def test_frequency_threshold_is_not_capped(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text("id: sample\nprofile: general\nglossary: {}\n", encoding="utf-8")
    saved = save_settings(doc, {"min_uses": 12})
    assert saved["min_uses"] == 12


def test_retry_asks_only_for_missing(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text("id: sample\nprofile: general\n", encoding="utf-8")
    cleaned = [
        {"id": "p001", "number": "1.1", "kind": "item", "text": "Первый пункт стенда."},
        {"id": "p002", "number": "1.2", "kind": "item", "text": "Второй пункт стенда."},
    ]
    (doc / "out").mkdir()
    (doc / "out" / "cleaned.json").write_text(json.dumps(cleaned, ensure_ascii=False), encoding="utf-8")
    from trag_prep.parts import plan_parts
    import yaml

    plan = {"P1": plan_parts(cleaned, prompt="P1", limit=1000), "P2": [], "P2C": [], "P3A": [], "P3B": [], "P3C": [], "P4": []}
    (doc / "parts").mkdir()
    (doc / "parts" / "plan.yaml").write_text(yaml.safe_dump(plan, allow_unicode=True), encoding="utf-8")
    kept = doc / "out" / "parts"
    kept.mkdir()
    (kept / "P1-001.kept.json").write_text(
        json.dumps({"titles": [{"target": "1.1", "values": ["Первый пункт"]}], "subheadings": []}, ensure_ascii=False),
        encoding="utf-8",
    )
    text = part_request(doc, "P1", "P1-001")
    head, tail = text.split("УЖЕ ПОЛУЧЕНО", 1)
    assert "Второй пункт стенда" in head
    assert "Первый пункт стенда" not in head
    assert "Первый пункт" in tail
    assert "недостающ" not in text
    assert "чего в этом списке нет" in tail


def test_glossary_screen_reads_work_list(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text("id: sample\nprofile: general\n", encoding="utf-8")
    save_work(doc, [{"canonical": "учебный бак", "status": "proposed", "uses": 2}])
    rows, source = glossary_for_screen(doc)
    assert source == "work"
    assert rows[0]["canonical"] == "учебный бак"
