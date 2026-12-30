"""Этап 3: вопросы программы без заранее выбранного ответа."""

from __future__ import annotations

import json
from pathlib import Path

from tests.prep.docx_fixture import write_docx
from trag_prep.build import build_document, clear_build
from trag_prep.progress import current_progress
from trag_prep.questions import MARK, apply_external_marks, apply_link_decisions, apply_text_edits, approved_titles, ensure_questions, find_questions, load_decisions, needs_rebuild, refresh_quotes, reject_stale_ai, save_paragraph_edit


def test_near_duplicate_and_unclosed_quote_are_found_without_answer() -> None:
    elements = [
        {
            "id": "p001",
            "kind": "item",
            "number": "1.1",
            "text": "Запрещается оставлять инструмент в кабине машины во время работы двигателя.",
        },
        {
            "id": "p002",
            "kind": "body",
            "number": None,
            "text": "Запрещается оставлять инструмент в кузове машины во время работы двигателя.",
        },
        {
            "id": "p003",
            "kind": "item",
            "number": "1.2",
            "text": 'Проверить надпись "узел без закрывающей кавычки.',
        },
    ]
    rows = find_questions(elements, [])
    conflicts = [row for row in rows if row["type"] == "conflict"]
    edits = [row for row in rows if row["type"] == "edit"]
    titles = [row for row in rows if row["type"] == "title"]
    assert conflicts
    assert all(row["answer"] is None and row["status"] == "proposed" for row in conflicts)
    assert edits
    assert titles
    assert all(row["answer"] is None and row["status"] == "proposed" for row in titles)


def test_by_term_card_points_to_found_paragraph() -> None:
    elements = [
        {"id": "p001", "kind": "heading", "text": "1. Порядок проверки"},
        {"id": "p010", "kind": "item", "text": "2.1. Работу выполняют по разделу про порядок проверки узла."},
    ]
    links = [{
        "kind": "by_term",
        "target": "1",
        "label": "Порядок проверки",
        "quote": "2.1. Работу выполняют по разделу про порядок проверки узла.",
        "chunk_id": "c2",
    }]
    rows = [row for row in find_questions(elements, links) if "названию раздела" in row["question"]]
    assert len(rows) == 1
    assert rows[0]["quotes"][0]["paragraph"] == "p010"
    assert rows[0]["quotes"][0]["text"] == elements[1]["text"]


def test_term_link_answers_confirm_drop_or_retarget() -> None:
    links = [
        {"kind": "by_term", "target": "1.2", "label": "Порядок проверки", "confirmed": False},
        {"kind": "external", "target": "ГОСТ 1-1", "confirmed": True},
    ]
    confirmed = apply_link_decisions(links, [{
        "type": "link",
        "target": "1.2",
        "options": ["Верно", "Другой раздел", "Это не ссылка"],
        "status": "approved",
        "answer": "option",
        "value": "Верно",
    }])
    assert confirmed[0]["confirmed"] is True
    dropped = apply_link_decisions(links, [{
        "type": "link",
        "target": "1.2",
        "options": ["Верно", "Другой раздел", "Это не ссылка"],
        "status": "approved",
        "answer": "option",
        "value": "Это не ссылка",
    }])
    assert [row["kind"] for row in dropped] == ["external"]
    moved = apply_link_decisions(links, [{
        "type": "link",
        "target": "1.2",
        "options": ["Верно", "Другой раздел", "Это не ссылка"],
        "status": "approved",
        "answer": "custom",
        "value": "1.3",
    }])
    assert moved[0]["target"] == "1.3"
    assert moved[0]["confirmed"] is True


def test_term_link_edit_does_not_replace_list_item() -> None:
    elements = [{"id": "p001", "text": "- строка списка.", "changes": []}]
    apply_text_edits(elements, [{
        "type": "link",
        "status": "approved",
        "answer": "edit",
        "options": ["Верно", "Другой раздел", "Это не ссылка"],
        "target": "1.2",
        "value": "другой текст",
        "quotes": [{"paragraph": "p001", "text": "- строка списка."}],
    }])
    assert elements[0]["text"] == "- строка списка."


def test_quote_follows_rebuilt_paragraph() -> None:
    rows = [{"quotes": [{"paragraph": "p001", "text": "Старый текст."}]}]
    refresh_quotes(rows, [{"id": "p001", "text": "Новый текст."}])
    assert rows[0]["quotes"][0]["text"] == "Новый текст."


def test_stale_ai_quote_follows_owner_edit_and_proposal_is_rejected() -> None:
    rows = [{
        "type": "edit",
        "target": "p001",
        "found_by": "ai",
        "status": "proposed",
        "before": "старый фрагмент",
        "value": "новый фрагмент",
        "quotes": [{"paragraph": "p001", "text": "старый фрагмент"}],
        "history": [],
    }]
    elements = [{"id": "p001", "text": "Абзац уже переписан владельцем."}]
    refresh_quotes(rows, elements)
    assert rows[0]["quotes"][0]["text"] == "Абзац уже переписан владельцем."
    reject_stale_ai(rows, elements)
    assert rows[0]["status"] == "rejected"


def test_rebuild_drops_stale_open_question_and_keeps_approved(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    write_docx(source, ["1. Раздел", "1.1. Законченная строка пункта."])
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text(
        "id: sample\nsource: " + source.as_posix() + "\nprofile: general\ndesignation: Учебный документ\nsection_style: numbered\nheading_rest_max: 80\nprotected: []\njoin_rules: []\nmissing_docs: []\n",
        encoding="utf-8",
    )
    (doc / "rules.yaml").write_text("[]\n", encoding="utf-8")
    (doc / "chunking.yaml").write_text("{}\n", encoding="utf-8")
    (doc / "decisions.yaml").write_text(
        "- id: C-001\n  type: line\n  target: p002\n  question: Строка продолжения присоединена к предыдущей. Оставить склейку?\n  quotes:\n  - paragraph: p002\n    text: 1.1. Законченная строка пункта.\n  found_by: program\n  status: proposed\n  answer: null\n"
        "- id: C-002\n  type: link\n  target: ГОСТ 1-1\n  question: Документа нет в базе. Добавить пометку об отсутствии?\n  quotes:\n  - paragraph: ''\n    text: ГОСТ 1-1\n  found_by: program\n  status: approved\n  answer: keep\n",
        encoding="utf-8",
    )
    build_document(doc, preview_only=True)
    rows = load_decisions(doc)
    ids = {row["id"] for row in rows}
    assert "C-001" not in ids
    assert "C-002" in ids
    assert next(row for row in rows if row["id"] == "C-002")["status"] == "approved"


def test_join_card_keeps_source_lines(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    write_docx(source, ["1. Раздел", "Строка без конца", "и продолжение строки."])
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text(
        "id: sample\nsource: " + source.as_posix() + "\nprofile: general\ndesignation: Учебный документ\nsection_style: numbered\nheading_rest_max: 80\nprotected: []\njoin_rules:\n- when: previous_open\n  unless_previous_kind: [heading, lead_in]\nmissing_docs: []\n",
        encoding="utf-8",
    )
    (doc / "rules.yaml").write_text("[]\n", encoding="utf-8")
    (doc / "chunking.yaml").write_text("{}\n", encoding="utf-8")
    build_document(doc, preview_only=True)
    rows = [row for row in load_decisions(doc) if row.get("type") == "line"]
    assert len(rows) == 1
    assert rows[0]["parts"] == ["Строка без конца", "и продолжение строки."]
    ensure_questions(doc, [{"id": "p002", "text": "Строка без конца и продолжение строки.", "joined": True, "parts": ["Строка без конца", "и продолжение строки."]}], [])
    again = [row for row in load_decisions(doc) if row.get("type") == "line"]
    assert again[0]["id"] == rows[0]["id"]


def test_paragraph_edit_marks_rebuild_and_applies(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    write_docx(source, ["1. Раздел", "1.1. Старый текст пункта."])
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text(
        "id: sample\nsource: " + source.as_posix() + "\nprofile: general\ndesignation: Учебный документ\nsection_style: numbered\nheading_rest_max: 80\nprotected: []\njoin_rules: []\nmissing_docs: []\n",
        encoding="utf-8",
    )
    (doc / "rules.yaml").write_text("[]\n", encoding="utf-8")
    (doc / "chunking.yaml").write_text("{}\n", encoding="utf-8")
    build_document(doc, preview_only=True)
    cleaned = json.loads((doc / "out" / "cleaned.json").read_text(encoding="utf-8"))
    paragraph = next(row["id"] for row in cleaned if "Старый текст пункта." in row["text"])
    save_paragraph_edit(doc, paragraph, "1.1. Новый текст пункта.", cleaned)
    assert needs_rebuild(doc)
    rows = load_decisions(doc)
    assert any(row.get("found_by") == "owner" and row.get("value") == "1.1. Новый текст пункта." for row in rows)
    build_document(doc, preview_only=True)
    assert not needs_rebuild(doc)
    rebuilt = json.loads((doc / "out" / "cleaned.json").read_text(encoding="utf-8"))
    assert any(row["text"] == "1.1. Новый текст пункта." for row in rebuilt)


def test_kept_title_does_not_use_paragraph_text() -> None:
    paragraph = "1.1. Первый пункт содержит достаточно длинный текст без отдельного названия."
    rows = [{
        "type": "title",
        "target": "1.1",
        "status": "approved",
        "answer": "keep",
        "value": paragraph,
        "quotes": [{"paragraph": "p001", "text": paragraph}],
    }]
    assert approved_titles(rows) == {}
    rows[0]["answer"] = "edit"
    rows[0]["value"] = "Проверка узла"
    assert approved_titles(rows) == {"1.1": "Проверка узла"}


def test_clear_build_removes_internal_state_and_keeps_settings(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    write_docx(source, ["1. Раздел", "1.1. Текст пункта для проверки удаления."])
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text(
        "id: sample\nsource: " + source.as_posix() + "\nprofile: general\ndesignation: Учебный документ\nsection_style: numbered\nheading_rest_max: 80\nprotected: []\njoin_rules: []\nmissing_docs: []\n",
        encoding="utf-8",
    )
    (doc / "rules.yaml").write_text("[]\n", encoding="utf-8")
    (doc / "chunking.yaml").write_text("{}\n", encoding="utf-8")
    build_document(doc, preview_only=True)
    assert current_progress(doc)["status"] == "idle"
    (doc / "glossary.yaml").write_text("- canonical: учебный термин\n", encoding="utf-8")
    (doc / "prompts").mkdir()
    (doc / "prompts" / "P1_titles.txt").write_text("правка\n", encoding="utf-8")
    assert (doc / "out" / "cleaned.json").is_file()
    assert (doc / "decisions.yaml").is_file()
    clear_build(doc)
    assert not (doc / "out").exists()
    assert not (doc / "decisions.yaml").exists()
    assert not (doc / "glossary.yaml").exists()
    assert not (doc / "prompts").exists()
    assert (doc / "document.yaml").is_file()
    assert (doc / "rules.yaml").is_file()
    assert (doc / "chunking.yaml").is_file()
    assert source.is_file()


def test_ai_fragment_edit_keeps_rest_of_paragraph() -> None:
    elements = [{"id": "p001", "text": "- пункт: старый фрагмент и хвост.", "changes": []}]
    decisions = [{
        "status": "approved",
        "answer": "edit",
        "found_by": "ai",
        "target": "p001",
        "before": "старый фрагмент",
        "value": "новый фрагмент",
        "quotes": [{"paragraph": "p001", "text": "старый фрагмент"}],
    }]
    apply_text_edits(elements, decisions)
    assert elements[0]["text"] == "- пункт: новый фрагмент и хвост."
    assert elements[0]["changes"][-1]["rule"] == "ai"


def test_ai_edit_without_before_does_not_replace_paragraph() -> None:
    elements = [{"id": "p001", "text": "Полный текст пункта.", "changes": []}]
    decisions = [{
        "status": "approved",
        "answer": "edit",
        "found_by": "ai",
        "target": "p001",
        "value": "короткий фрагмент",
        "quotes": [{"paragraph": "p001", "text": "Полный текст пункта."}],
    }]
    apply_text_edits(elements, decisions)
    assert elements[0]["text"] == "Полный текст пункта."


def test_saved_text_edit_replaces_paragraph() -> None:
    elements = [{"id": "p001", "text": "Старый текст пункта.", "changes": []}]
    decisions = [{
        "status": "approved",
        "answer": "edit",
        "target": "p001",
        "value": "Новый текст пункта.",
        "quotes": [{"paragraph": "p001", "text": "Старый текст пункта."}],
    }]
    apply_text_edits(elements, decisions)
    assert elements[0]["text"] == "Новый текст пункта."
    assert elements[0]["owner_edit"] is True


def test_external_mark_is_added_once() -> None:
    elements = [{"id": "p001", "text": "Смотри ГОСТ 1-1 и снова ГОСТ 1-1.", "text_before": "Смотри ГОСТ 1-1 и снова ГОСТ 1-1.", "changes": []}]
    decisions = [{"status": "approved", "answer": "external", "target": "ГОСТ 1-1"}]
    apply_external_marks(elements, decisions)
    assert elements[0]["text"] == f"Смотри ГОСТ 1-1{MARK} и снова ГОСТ 1-1{MARK}."
    apply_external_marks(elements, decisions)
    assert elements[0]["text"].count(MARK) == 2


def test_approved_external_mark_enters_preview(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    write_docx(source, ["1. Раздел", "1.1. Порядок задан в ГОСТ 1-1."])
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text(
        "id: sample\nsource: " + source.as_posix() + "\nprofile: general\ndesignation: Учебный документ\nsection_style: numbered\nheading_rest_max: 80\nprotected: []\njoin_rules: []\nmissing_docs: []\n",
        encoding="utf-8",
    )
    (doc / "rules.yaml").write_text("[]\n", encoding="utf-8")
    (doc / "chunking.yaml").write_text("{}\n", encoding="utf-8")
    (doc / "decisions.yaml").write_text(
        "- id: C-001\n  type: link\n  target: ГОСТ 1-1\n  question: Документа нет в базе. Добавить пометку об отсутствии?\n  quotes:\n  - paragraph: ''\n    text: ГОСТ 1-1\n  status: approved\n  answer: external\n",
        encoding="utf-8",
    )
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert f"ГОСТ 1-1{MARK}" in kb
