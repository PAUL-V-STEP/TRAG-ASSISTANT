"""Этап 4: промпты, проверка предложений и запрет платного запроса без флага."""

from __future__ import annotations

from pathlib import Path

import pytest

from trag_prep.errors import PrepError
from trag_prep.progress import current_progress
from trag_prep.prompts import fill_prompt, load_prompt, restore_prompt, save_prompt
from trag_prep.glossary import load_entries, nominative_term, save_entries
from trag_prep.propose import _ai_card, _apply_proposals, propose_document
from trag_prep.questions import load_decisions, save_decisions
from trag_prep.verify import verify_answer


def _doc(tmp_path: Path) -> Path:
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text(
        "id: sample\nsource: sample.docx\nprofile: general\nsection_style: numbered\nprotected: []\n",
        encoding="utf-8",
    )
    (doc / "rules.yaml").write_text("[]\n", encoding="utf-8")
    (doc / "chunking.yaml").write_text("{}\n", encoding="utf-8")
    (doc / "out").mkdir()
    (doc / "out" / "cleaned.json").write_text(
        '[{"id":"p001","number":"1.1","kind":"item","text":"Проверить уровень масла в баке."}]',
        encoding="utf-8",
    )
    return doc


def test_prompt_fill_keeps_json_braces() -> None:
    text = 'Вид: {doc_type}. Ответ: {"titles":[]}'
    filled = fill_prompt(text, {"doc_type": "учебный"})
    assert filled == 'Вид: учебный. Ответ: {"titles":[]}'


def test_prompt_save_and_restore(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    save_prompt(doc, "P1", load_prompt(doc, "P1")["text"] + "\n", "document", "проба")
    assert load_prompt(doc, "P1")["changed"] is True
    restore_prompt(doc, "P1")
    assert load_prompt(doc, "P1")["changed"] is False


def test_p3_accepts_inflected_term_when_quote_is_in_paragraph() -> None:
    elements = [{"id": "p001", "text": "Проверить уровень масла в баке насоса."}]
    result = verify_answer(
        "P3",
        {"entries": [{"canonical": "Бак насоса", "id": "p001", "quote": "уровень масла в баке насоса"}]},
        elements,
        critical_words=[],
        generic_titles=[],
    )
    assert len(result["accepted"]) == 1
    assert result["rejected"] == []


def test_p3_rejects_action_phrase() -> None:
    elements = [{"id": "p001", "text": "Проверить уровень масла в баке насоса."}]
    result = verify_answer(
        "P3",
        {"entries": [{"canonical": "Проверить уровень масла", "id": "p001", "quote": "Проверить уровень масла в баке насоса"}]},
        elements,
        critical_words=[],
        generic_titles=[],
    )
    assert result["accepted"] == []
    assert result["rejected"][0]["reason"] == "указание к действию"


def test_nominative_term_lifts_inflected_glossary_phrase() -> None:
    assert nominative_term("рабочей платформы") == "рабочая платформа"
    assert nominative_term("гидросистеме") == "гидросистема"
    assert nominative_term("масла") == "масло"
    assert nominative_term("Ежедневное техническое обслуживание") == "Ежедневное техническое обслуживание"
    assert nominative_term("направляющие подъемного механизма") == "направляющие подъемного механизма"


def test_p3_stores_nominative_canonical() -> None:
    elements = [{"id": "p001", "text": "Проверить уровень масла в баке насоса."}]
    result = verify_answer(
        "P3",
        {"entries": [{"canonical": "баке насоса", "id": "p001", "quote": "уровень масла в баке насоса"}]},
        elements,
        critical_words=[],
        generic_titles=[],
    )
    assert result["accepted"][0]["canonical"] == "бак насоса"
    assert "баке насоса" in result["accepted"][0]["variants"]


def test_p3_keeps_noun_term() -> None:
    elements = [{"id": "p001", "text": "Проверить уровень масла в баке насоса."}]
    result = verify_answer(
        "P3",
        {"entries": [{"canonical": "Уровень масла", "id": "p001", "quote": "уровень масла в баке насоса"}]},
        elements,
        critical_words=[],
        generic_titles=[],
    )
    assert len(result["accepted"]) == 1
    assert result["rejected"] == []


def test_title_without_quote_is_rejected() -> None:
    elements = [{"id": "p001", "number": "1.1", "text": "Проверить уровень масла в баке."}]
    result = verify_answer(
        "P1",
        {"titles": [{"target": "1.1", "values": ["Проверка уровня масла"], "quote": "нет такой цитаты"}]},
        elements,
        critical_words=[],
        generic_titles=["введение"],
    )
    assert result["accepted"] == []
    assert result["rejected"]


def test_propose_without_paid_flag_does_not_call_model(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    called = {"n": 0}

    def caller(text: str) -> dict:
        called["n"] += 1
        return {"text": "{}", "rub": 0}

    with pytest.raises(PrepError):
        propose_document(doc, allow_paid=False, caller=caller)
    assert called["n"] == 0


def test_propose_reports_progress_and_empty_answer(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    seen = []

    def caller(text: str) -> dict:
        return {"text": "", "rub": 0}

    result = propose_document(
        doc,
        allow_paid=True,
        prompt_ids=("P1", "P2"),
        caller=caller,
        on_progress=lambda fields: seen.append(dict(fields)),
    )
    assert [row["prompt"] for row in result["reports"]] == ["P1", "P2"]
    assert all(row["error"] == "модель вернула пустой ответ" for row in result["reports"])
    assert any(item.get("prompt") == "P1" and item.get("stage") == 1 for item in seen)
    assert any(item.get("percent") == 100 for item in seen)
    restored = current_progress(doc)
    assert restored["status"] in {"idle", "error", "done"}


def test_p3_does_not_add_term_that_differs_only_by_case(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    save_entries(
        doc,
        [{"canonical": "Гидросистема", "type": "term", "abbr": [], "variants": [], "status": "proposed"}],
    )
    _apply_proposals(
        doc,
        "P3",
        [{"canonical": "гидросистема", "abbr": ["ГС"], "same_in_doc": ["гидросистема машины"]}],
        "sha",
    )
    rows = load_entries(doc)
    assert [row["canonical"] for row in rows] == ["Гидросистема"]
    assert rows[0]["abbr"] == ["ГС"]
    assert rows[0]["variants"] == ["гидросистема машины"]


def test_glossary_save_collapses_case_duplicates(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    save_entries(
        doc,
        [
            {"canonical": "Задний трап", "abbr": [], "variants": ["трап"], "status": "proposed"},
            {"canonical": "задний трап", "abbr": [], "variants": [], "status": "proposed"},
        ],
    )
    rows = load_entries(doc)
    assert len(rows) == 1
    assert rows[0]["canonical"] == "Задний трап"
    assert rows[0]["variants"] == ["трап"]


def test_ai_card_gets_id_and_can_be_loaded(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    card = _ai_card("edit", "p001", "Предложение правки.", {"id": "p001", "before": "Старый текст.", "after": "Новый текст."}, "P2", "sha")
    save_decisions(doc, [card])
    rows = load_decisions(doc)
    assert rows[0]["id"]
    assert rows[0]["before"] == "Старый текст."
    assert rows[0]["value"] == "Новый текст."
