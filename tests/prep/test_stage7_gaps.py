"""Кандидаты противоречий, нарезка таблицы, порог и повтор недостающего."""

from __future__ import annotations

import json
from pathlib import Path

from trag_prep.chunking import split_table_text
from trag_prep.conflicts import conflict_candidates
from trag_prep.glossary import save_settings
from trag_prep.glossary_work import glossary_for_screen, save_work
from trag_prep.prompts import PROMPT_IDS, list_prompts, migrate_saved_prompts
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

    plan = {"P1": plan_parts(cleaned, prompt="P1", limit=1000), "P2": [], "P3": [], "P4": [], "P5": [], "P6": [], "P7": []}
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


def test_prompt_menu_follows_call_order(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text("id: sample\nprofile: general\n", encoding="utf-8")
    assert PROMPT_IDS == ("P1", "P2", "P3", "P4", "P5", "P6", "P7")
    assert [row["id"] for row in list_prompts(doc)] == list(PROMPT_IDS)


def test_saved_answers_move_to_new_prompt_names(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    propose = doc / "out" / "propose"
    parts = doc / "out" / "parts"
    propose.mkdir(parents=True)
    parts.mkdir(parents=True)
    (propose / "P3.txt").write_text('{"entries":[]}', encoding="utf-8")
    (propose / "P3A.txt").write_text('{"entries":[{"canonical":"бак"}]}', encoding="utf-8")
    (propose / "P2C.txt").write_text('{"conflicts":[]}', encoding="utf-8")
    (parts / "P3A-001.txt").write_text("{}", encoding="utf-8")
    (parts / "P3A-001.json").write_text('{"prompt":"P3A","part":"P3A-001"}', encoding="utf-8")
    migrate_saved_prompts(doc)
    assert (propose / "P3_synonyms.txt").is_file()
    assert (propose / "P3.txt").read_text(encoding="utf-8") == '{"entries":[{"canonical":"бак"}]}'
    assert (propose / "P5.txt").is_file()
    assert not (propose / "P3A.txt").exists()
    assert (parts / "P3-001.txt").is_file()
    meta = (parts / "P3-001.json").read_text(encoding="utf-8")
    assert '"prompt": "P3"' in meta
    assert '"part": "P3-001"' in meta


def test_ai_chain_builds_p6_and_p7_after_terms(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text(
        "id: sample\nsource: sample.docx\nprofile: general\nsection_style: numbered\nprotected: []\n",
        encoding="utf-8",
    )
    (doc / "rules.yaml").write_text("[]\n", encoding="utf-8")
    (doc / "chunking.yaml").write_text("{}\n", encoding="utf-8")
    cleaned = [
        {"id": "p001", "number": "1.1", "kind": "item", "text": "Проверить насос стенда."},
        {"id": "p002", "number": "1.2", "kind": "item", "text": "Проверить насос линии."},
    ]
    (doc / "out").mkdir()
    (doc / "out" / "cleaned.json").write_text(json.dumps(cleaned, ensure_ascii=False), encoding="utf-8")
    from trag_prep.parts import plan_parts
    from trag_prep.propose import propose_document
    import yaml

    plan = {
        "P1": [],
        "P2": [],
        "P3": plan_parts(cleaned, prompt="P3", limit=1000),
        "P4": [],
        "P5": [],
        "P6": [],
        "P7": [],
    }
    (doc / "parts").mkdir()
    (doc / "parts" / "plan.yaml").write_text(yaml.safe_dump(plan, allow_unicode=True), encoding="utf-8")
    called: list[str] = []

    def caller(text: str) -> dict:
        if "вариантов вопроса" in text:
            called.append("P7")
            answer = '{"entries":[{"canonical":"насос стенда","query_variants":["как проверить насос стенда"]},{"canonical":"насос линии","query_variants":["как проверить насос линии"]}]}'
        elif "пары названий" in text:
            called.append("P6")
            answer = '{"pairs":[{"left":"насос линии","right":"насос стенда","same":false,"note":""}]}'
        elif "собираешь термины" in text:
            called.append("P3")
            answer = (
                '{"entries":['
                '{"canonical":"насос стенда","id":"p001","quote":"насос стенда","abbr":[],"same_in_doc":[]},'
                '{"canonical":"насос линии","id":"p002","quote":"насос линии","abbr":[],"same_in_doc":[]}'
                "]}"
            )
        else:
            called.append("other")
            answer = "{}"
        return {"text": answer, "rub": 0.01, "finish_reason": "stop", "http_status": 200}

    result = propose_document(doc, allow_paid=True, prompt_ids=("P3", "P4", "P5", "P6", "P7"), caller=caller)
    assert result["ok"] is True
    assert "P3" in called
    assert "P6" in called
    assert "P7" in called
    assert (doc / "glossary_work.yaml").is_file()
    assert (doc / "out" / "propose" / "P6.txt").is_file()
    assert (doc / "out" / "propose" / "P7.txt").is_file()
    assert not any(row.get("error") for row in result["reports"])


def test_glossary_screen_reads_work_list(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text("id: sample\nprofile: general\n", encoding="utf-8")
    save_work(doc, [{"canonical": "учебный бак", "status": "proposed", "uses": 2}])
    rows, source = glossary_for_screen(doc)
    assert source == "work"
    assert rows[0]["canonical"] == "учебный бак"
