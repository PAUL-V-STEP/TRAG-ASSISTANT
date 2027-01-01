"""Этап 4: промпты, проверка предложений и запрет платного запроса без флага."""

from __future__ import annotations

from pathlib import Path

import pytest

from trag_prep.errors import PrepError
from trag_prep.progress import current_progress, dismiss_progress
from trag_prep.prompts import fill_prompt, load_prompt, restore_prompt, save_prompt
from trag_prep.build import build_document
from trag_prep.glossary import load_entries, nominative_term, save_entries, save_settings, write_glossary_file
from trag_prep.queries import load_p3_query_variants, load_query_rows, save_query_rows, write_query_file
from trag_prep.propose import explain_http_error, load_prep_settings, save_prep_settings
from tests.prep.docx_fixture import write_docx
from trag_prep.propose import _ai_card, _apply_proposals, propose_document
from trag_prep.questions import load_decisions, save_decisions
from trag_prep.verify import salvage_answer, verify_answer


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
    assert nominative_term("направляющие подъемного механизма") == "направляющая подъемного механизма"
    assert nominative_term("учебные ролики") == "учебный ролик"
    assert nominative_term("защитные ножницы") == "защитные ножницы"
    assert nominative_term("передние ворота") == "передние ворота"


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
    assert [row["prompt"] for row in result["reports"]] == ["P1"]
    assert result["reports"][0]["error"] == "Модель вернула пустой ответ."
    assert any(item.get("prompt") == "P1" and item.get("stage") == 1 for item in seen)
    assert any("остановка" in str(item.get("message") or "") for item in seen)
    restored = current_progress(doc)
    assert restored["status"] in {"idle", "error", "done"}
    dismissed = dismiss_progress(doc)
    assert dismissed["status"] == "idle"
    assert current_progress(doc)["status"] == "idle"


def test_p3_does_not_add_term_that_differs_only_by_case(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    save_entries(
        doc,
        [{"canonical": "Гидросистема", "type": "term", "abbr": [], "variants": [], "status": "proposed"}],
    )
    _apply_proposals(
        doc,
        "P3",
        [{"canonical": "гидросистема", "abbr": ["ГС"], "same_in_doc": ["гидросистема машины"], "query_variants": ["гидравлика стенда"]}],
        "sha",
    )
    _apply_proposals(
        doc,
        "P7",
        [{"canonical": "гидросистема", "query_variants": ["гидравлика стенда"]}],
        "sha",
    )
    rows = load_entries(doc)
    assert [row["canonical"] for row in rows] == ["Гидросистема"]
    assert rows[0]["abbr"] == ["ГС"]
    assert rows[0]["variants"] == ["гидросистема машины"]
    assert "query_variants" not in rows[0]
    queries = load_query_rows(doc)
    assert queries[0]["canonical"] == "гидросистема"
    assert queries[0]["query_variants"] == ["гидравлика стенда"]
    assert "гидравлика стенда" not in rows[0]["variants"]


def test_glossary_save_collapses_singular_and_plural(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    save_entries(
        doc,
        [
            {"canonical": "учебные ролики", "abbr": [], "variants": [], "status": "proposed"},
            {"canonical": "учебный ролик", "abbr": [], "variants": ["ролик стенда"], "status": "proposed"},
        ],
    )
    rows = load_entries(doc)
    assert len(rows) == 1
    assert rows[0]["canonical"] == "учебный ролик"
    assert "учебные ролики" in rows[0]["variants"]
    assert "ролик стенда" in rows[0]["variants"]


def test_oblique_variant_does_not_replace_nominative_term(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    save_entries(
        doc,
        [
            {"canonical": "учебные ролики", "abbr": [], "variants": ["учебных роликов"], "status": "proposed"},
            {"canonical": "учебный ролик", "abbr": [], "variants": ["учебного ролика"], "status": "proposed"},
        ],
    )
    rows = load_entries(doc)
    assert len(rows) == 1
    assert rows[0]["canonical"] == "учебный ролик"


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


def _glossary_doc(tmp_path: Path, heading: str, body: str) -> Path:
    source = tmp_path / "sample.docx"
    write_docx(source, [heading, body])
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text(
        "\n".join(
            [
                "id: sample",
                f"source: {source.as_posix()}",
                "profile: general",
                "designation: УР стенд",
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
    (doc / "chunking.yaml").write_text("size: 200\noverlap: 40\n", encoding="utf-8")
    return doc


def test_both_mode_adds_abbreviation_in_heading_context_and_paragraph(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим УР", "1.1. Проверить учебный режим УР перед пуском.")
    save_entries(doc, [{"canonical": "учебный режим", "abbr": ["УР"], "variants": [], "status": "approved"}])
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "1 УЧЕБНЫЙ РЕЖИМ (УР)" in kb
    assert "УЧЕБНЫЙ РЕЖИМ УР (УЧЕБНЫЙ РЕЖИМ)" not in kb
    assert "Контекст: УР стенд › 1 Учебный режим (УР)" in kb
    assert "1.1. Проверить учебный режим (УР) перед пуском." in kb
    report = (doc / "out" / "preview" / "report.md").read_text(encoding="utf-8")
    assert "Сокращения:" in report


def test_abbr_mode_replaces_full_name_everywhere(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим", "1.1. Проверить учебный режим перед пуском.")
    save_entries(doc, [{"canonical": "учебный режим", "abbr": ["УР"], "variants": [], "status": "approved"}])
    save_settings(doc, {"abbr_mode": "abbr"})
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "1 УР" in kb
    assert "Контекст: УР стенд › 1 УР" in kb
    assert "1.1. Проверить УР перед пуском." in kb
    assert "учебный режим" not in kb.casefold()


def test_none_mode_writes_full_name_without_abbreviation(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим УР", "1.1. Проверить УР перед пуском.")
    save_entries(doc, [{"canonical": "учебный режим", "abbr": ["УР"], "variants": [], "status": "approved"}])
    save_settings(doc, {"abbr_mode": "none"})
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "1 УЧЕБНЫЙ РЕЖИМ" in kb
    assert "1 УЧЕБНЫЙ РЕЖИМ УР" not in kb
    assert "(УР)" not in kb
    assert "1.1. Проверить учебный режим перед пуском." in kb
    assert "Проверить УР" not in kb


def test_proposed_abbreviation_is_not_applied(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим УР", "1.1. Проверить учебный режим перед пуском.")
    save_entries(doc, [{"canonical": "учебный режим", "abbr": ["УР"], "variants": [], "status": "proposed"}])
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "1 УЧЕБНЫЙ РЕЖИМ УР" in kb
    assert "(УР)" not in kb


def test_longer_abbreviation_is_not_split(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Особый учебный режим УР-1", "1.1. Проверить особый учебный режим перед пуском.")
    save_entries(
        doc,
        [
            {"canonical": "учебный режим", "abbr": ["УР"], "variants": [], "status": "approved"},
            {"canonical": "особый учебный режим", "abbr": ["УР-1"], "variants": [], "status": "approved"},
        ],
    )
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "1 ОСОБЫЙ УЧЕБНЫЙ РЕЖИМ (УР-1)" in kb
    assert "(УР)-1" not in kb
    assert "ОСОБЫЙ УЧЕБНЫЙ РЕЖИМ (УР)" not in kb


def test_synonym_replacement_flag_is_saved(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим", "1.1. Проверить учебный режим перед пуском.")
    saved = save_settings(doc, {"replace_synonyms": True, "abbr_mode": "both"})
    assert saved["replace_synonyms"] is True
    assert saved["abbr_mode"] == "both"


def _synonym_entry(**extra: object) -> dict:
    row = {
        "canonical": "щит управления",
        "abbr": ["ЩУ"],
        "variants": ["пульт"],
        "status": "approved",
        "replace_in_text": True,
        "do_not_merge": [],
    }
    row.update(extra)
    return row


def test_synonym_replacement_stays_off_by_default(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим", "1.1. Проверить пульт перед пуском.")
    save_entries(doc, [_synonym_entry()])
    save_settings(doc, {"abbr_mode": "none"})
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "Проверить пульт перед пуском." in kb
    assert "щит управления" not in kb.casefold()


def test_synonym_replacement_needs_row_approval(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим", "1.1. Проверить пульт перед пуском.")
    save_entries(doc, [_synonym_entry(replace_in_text=False)])
    save_settings(doc, {"replace_synonyms": True, "abbr_mode": "none"})
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "Проверить пульт перед пуском." in kb


def test_synonym_replacement_keeps_case_and_number(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим", "1.1. Проверить пульта и пульты перед пуском.")
    save_entries(doc, [_synonym_entry()])
    save_settings(doc, {"replace_synonyms": True, "abbr_mode": "none"})
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "Проверить щита управления и щиты управления перед пуском." in kb
    assert "пульт" not in kb.casefold()
    report = (doc / "out" / "preview" / "report.md").read_text(encoding="utf-8")
    assert "Синонимы:" in report
    assert "вид synonym" in report


def test_proposed_synonym_is_not_replaced(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим", "1.1. Проверить пульт перед пуском.")
    save_entries(doc, [_synonym_entry(status="proposed")])
    save_settings(doc, {"replace_synonyms": True, "abbr_mode": "none"})
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "Проверить пульт перед пуском." in kb


def test_synonym_replacement_skips_quotes_protected_and_blocked(tmp_path: Path) -> None:
    doc = _glossary_doc(
        tmp_path,
        "1. Учебный режим",
        "1.1. Надпись «пульт», знак ЩУ-1 и пульт рядом. Смотри учебный стенд.",
    )
    document = (doc / "document.yaml").read_text(encoding="utf-8")
    (doc / "document.yaml").write_text(
        document.replace("protected: []", "protected:\n- ЩУ-1").replace("missing_docs: []", "missing_docs:\n- учебный стенд"),
        encoding="utf-8",
    )
    save_entries(doc, [_synonym_entry(variants=["пульт", "ЩУ-1", "учебный стенд"])])
    save_settings(doc, {"replace_synonyms": True, "abbr_mode": "none"})
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "«пульт»" in kb
    assert "ЩУ-1" in kb
    assert "учебный стенд" in kb
    assert "и щит управления рядом" in kb


def test_synonym_replacement_skips_do_not_merge(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим", "1.1. Проверить пульт перед пуском.")
    save_entries(doc, [_synonym_entry(do_not_merge=["пульт"])])
    save_settings(doc, {"replace_synonyms": True, "abbr_mode": "none"})
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "Проверить пульт перед пуском." in kb


def test_synonym_replacement_keeps_source_case_when_canonical_is_uppercase(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим", "1.1. Проверить работу датчика. Датчик готов.")
    save_entries(doc, [_synonym_entry(canonical="НАСОСНАЯ УСТАНОВКА", variants=["датчик"], abbr=[])])
    save_settings(doc, {"replace_synonyms": True, "abbr_mode": "none"})
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "Проверить работу насосной установки." in kb
    assert "Насосная установка готов." in kb
    assert "нАСОСНОЙ" not in kb
    assert "НАСОСНОЙ УСТАНОВКИ" not in kb


def test_synonym_then_abbreviation_mode(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим", "1.1. Проверить пульт перед пуском.")
    save_entries(doc, [_synonym_entry()])
    save_settings(doc, {"replace_synonyms": True, "abbr_mode": "both"})
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "Проверить щит управления (ЩУ) перед пуском." in kb


def test_query_variants_stay_out_of_glossary(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    save_entries(doc, [{"canonical": "щит управления", "abbr": [], "variants": ["пульт"], "status": "approved"}])
    save_query_rows(doc, [{"canonical": "щит управления", "query_variants": ["шкаф пуска"], "status": "proposed"}])
    rows = load_entries(doc)
    assert rows[0]["variants"] == ["пульт"]
    assert "query_variants" not in rows[0]
    assert load_query_rows(doc)[0]["query_variants"] == ["шкаф пуска"]


def test_query_load_keeps_terms_outside_glossary(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    save_entries(doc, [{"canonical": "щит управления", "abbr": [], "variants": [], "status": "approved"}])
    propose = doc / "out" / "propose"
    propose.mkdir()
    (propose / "P7.txt").write_text(
        '{"entries":[{"canonical":"щит управления","query_variants":["шкаф пуска","пульт стенда"]},{"canonical":"чужой термин","query_variants":["лишнее имя"]}]}',
        encoding="utf-8",
    )
    loaded = load_p3_query_variants(doc)
    names = [row["canonical"] for row in loaded["entries"]]
    assert loaded["loaded"] == 2
    assert loaded["total"] == 2
    assert "щит управления" in names
    assert "чужой термин" in names
    assert load_query_rows(doc) == []
    assert load_entries(doc)[0].get("query_variants") is None


def test_query_save_does_not_change_glossary(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    save_entries(doc, [{"canonical": "щит управления", "abbr": [], "variants": ["пульт"], "status": "approved"}])
    save_query_rows(
        doc,
        [
            {"canonical": "щит управления", "query_variants": ["шкаф пуска"], "status": "approved"},
            {"canonical": "чужой термин", "query_variants": ["лишнее имя"], "status": "proposed"},
        ],
    )
    rows = load_entries(doc)
    assert [row["canonical"] for row in rows] == ["щит управления"]
    assert rows[0]["variants"] == ["пульт"]
    assert len(load_query_rows(doc)) == 2


def test_approved_query_variants_go_to_separate_file(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим", "1.1. Проверить щит управления.")
    save_entries(doc, [{"canonical": "щит управления", "abbr": [], "variants": ["пульт"], "status": "approved"}])
    save_query_rows(
        doc,
        [
            {"canonical": "щит управления", "query_variants": ["шкаф пуска"], "status": "approved"},
            {"canonical": "чужой термин", "query_variants": ["лишнее имя"], "status": "proposed"},
        ],
    )
    save_settings(doc, {"use_glossary": True, "prepare_file": True, "abbr_mode": "none"})
    out = tmp_path / "out-glossary"
    out.mkdir()
    write_glossary_file(doc, out)
    write_query_file(doc, out)
    glossary = (out / "glossary.yaml").read_text(encoding="utf-8")
    queries = (out / "query_variants.yaml").read_text(encoding="utf-8")
    assert "пульт" in glossary
    assert "шкаф пуска" not in glossary
    assert "шкаф пуска" in queries
    assert "чужой термин" not in queries


def test_query_variants_do_not_replace_text(tmp_path: Path) -> None:
    doc = _glossary_doc(tmp_path, "1. Учебный режим", "1.1. Проверить шкаф пуска перед работой.")
    save_entries(doc, [_synonym_entry(variants=["пульт"])])
    save_query_rows(doc, [{"canonical": "щит управления", "query_variants": ["шкаф пуска"], "status": "approved"}])
    save_settings(doc, {"replace_synonyms": True, "abbr_mode": "none"})
    build_document(doc, preview_only=True)
    kb = (doc / "out" / "preview" / "kb.txt").read_text(encoding="utf-8")
    assert "Проверить шкаф пуска перед работой." in kb
    assert "щит управления" not in kb.casefold()


def test_timeout_setting_is_saved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = tmp_path / "settings.yaml"
    settings.write_text("temperature: 0\ndaily_limit_rub: 1000\nmax_tokens: 12000\n", encoding="utf-8")
    monkeypatch.setattr("trag_prep.propose.PREP_ROOT", tmp_path)
    saved = save_prep_settings({"timeout_s": 180})
    assert saved["timeout_s"] == 180
    assert load_prep_settings()["timeout_s"] == 180


def test_length_cutoff_is_named(tmp_path: Path) -> None:
    doc = _doc(tmp_path)
    from trag_prep.propose import _report_answer

    report = _report_answer(
        doc,
        "P3",
        '{"entries":[{"canonical":"бак"',
        [{"id": "p001", "text": "Проверить уровень масла в баке."}],
        0.1,
        True,
        finish_reason="length",
        http_status=200,
    )
    assert "оборван по длине" in report["error"]


def test_truncated_json_keeps_complete_objects() -> None:
    raw = '{"entries":[{"canonical":"Бак","id":"p001","quote":"бак"},{"canonical":"Нас'
    data = salvage_answer(raw)
    assert data is not None
    assert data["entries"] == [{"canonical": "Бак", "id": "p001", "quote": "бак"}]


def test_http_error_message_includes_code() -> None:
    happened, action = explain_http_error(429, "rate limit")
    assert "Код 429" in happened
    assert "Слишком много запросов" in happened
    assert action == "подождать и повторить"
