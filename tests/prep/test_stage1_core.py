"""Этап 1: извлечение, разбор, правила, осмотр. Данные вымышленные."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.prep.docx_fixture import write_docx
from trag_prep.clean import clean_elements
from trag_prep.errors import PrepError
from trag_prep.extract import extract_docx
from trag_prep.inspect_doc import inspect_document
from trag_prep.io_text import sha256_file
from trag_prep.parse import parse_paragraphs
from trag_prep.profiles import PROJECT_ROOT, merged_rules
from trag_prep.rules import apply_rule_text, validate_rule

DOC = {
    "heading_rest_max": 80,
    "join_rules": [
        {"when": "starts_with", "values": ["(", "["]},
        {"when": "previous_open", "unless_previous_kind": ["heading", "lead_in"]},
    ],
}


def test_extract_keeps_empty_paragraphs_and_ids(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    write_docx(source, ["1. Раздел", "", "1.1. Текст пункта."])
    rows = extract_docx(source)
    assert [row["id"] for row in rows] == ["p001", "p002", "p003"]
    assert rows[1]["empty"] is True
    assert rows[0]["text"] == "1. Раздел"


def test_hash_mismatch_stops(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    write_docx(source, ["1. Раздел"])
    with pytest.raises(PrepError, match="Хеш"):
        extract_docx(source, expected_sha256="0" * 64)


def test_doc_is_rejected(tmp_path: Path) -> None:
    source = tmp_path / "sample.doc"
    source.write_bytes(b"not-a-docx")
    with pytest.raises(PrepError, match=".docx"):
        extract_docx(source)


def test_table_becomes_one_block(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    table = (
        "<w:tbl>"
        "<w:tr><w:trPr><w:tblHeader/></w:trPr>"
        "<w:tc><w:p><w:r><w:t>Показатель</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>Норма</w:t></w:r></w:p></w:tc>"
        "</w:tr>"
        "<w:tr>"
        "<w:tc><w:p><w:r><w:t>Давление</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>10</w:t></w:r></w:p></w:tc>"
        "</w:tr>"
        "</w:tbl>"
    )
    write_docx(source, ["1. Раздел"], extra_xml=table)
    from trag_prep.extract import extract_document

    result = extract_document(source)
    tables = [row for row in result["blocks"] if row["kind"] == "table"]
    assert len(tables) == 1
    assert result["tables"][0]["rows"] == 2
    assert result["tables"][0]["cols"] == 2
    assert result["tables"][0]["corner"] == "Показатель"
    assert result["tables"][0]["column_names"] == ["Норма"]
    assert "Давление" in tables[0]["text"]


def test_new_source_ids_have_four_digits(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    write_docx(source, ["1. Раздел"])
    from trag_prep.extract import extract_document

    result = extract_document(source, source_id="s01")
    assert result["blocks"][0]["id"] == "s01-p0001"


def test_revision_keeps_inserted_text(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    xml = (
        "<w:p><w:del><w:r><w:delText>старое</w:delText></w:r></w:del>"
        "<w:ins><w:r><w:t>новое</w:t></w:r></w:ins></w:p>"
    )
    write_docx(source, [], extra_xml=xml)
    rows = extract_docx(source)
    assert rows[0]["text"] == "новое"
    assert "старое" not in rows[0]["text"]


def test_drawing_and_table_are_loaded(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    drawing = (
        '<w:p><w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
        '<wp:docPr id="1" name="Рисунок" descr="Схема узла"/>'
        '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<a:graphicData><pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:blipFill><a:blip xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:embed="rId5"/>'
        "</pic:blipFill></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    )
    table = (
        "<w:tbl><w:tr>"
        "<w:tc><w:p><w:r><w:t>Ячейка стенда</w:t></w:r></w:p></w:tc>"
        "</w:tr></w:tbl>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId5" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/>'
        "</Relationships>"
    )
    write_docx(source, ["1. Раздел"], extra_xml=drawing + table, extra_files={"word/_rels/document.xml.rels": rels})
    from trag_prep.extract import extract_document

    result = extract_document(source)
    assert result["figures"][0]["filename"] == "image1.png"
    assert result["figures"][0]["caption"] == "Схема узла"
    assert any("[Рисунок 1]" in row["text"] for row in result["blocks"])
    assert any("Ячейка стенда" in row["text"] for row in result["blocks"])
    report = inspect_document(source, "general")
    assert report["drawings"] == 1
    assert report["tables"] == 1


def test_long_document_keeps_decision_id(tmp_path: Path) -> None:
    source = tmp_path / "long.docx"
    write_docx(source, [f"Строка {index}" for index in range(1, 1001)])
    from trag_prep.extract import extract_document
    from trag_prep.questions import decision_paragraph

    result = extract_document(source, source_id="s01")
    assert result["blocks"][999]["id"] == "s01-p1000"
    assert decision_paragraph({"target": "s01-p1000"}, []) == "s01-p1000"
    assert decision_paragraph({"target": "p001"}, []) == "p001"


def test_footnote_text_is_attached(tmp_path: Path) -> None:
    source = tmp_path / "note.docx"
    paragraph = '<w:p><w:r><w:t>Смотри пояснение</w:t></w:r><w:r><w:footnoteReference w:id="1"/></w:r></w:p>'
    notes = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:footnote w:id="1"><w:p><w:r><w:t>Пояснение к стенду.</w:t></w:r></w:p></w:footnote>'
        "</w:footnotes>"
    )
    write_docx(source, [], extra_xml=paragraph, extra_files={"word/footnotes.xml": notes})
    rows = extract_docx(source)
    assert "Сноска 1: Пояснение к стенду." in rows[0]["text"]


def test_parse_joins_continuation_and_keeps_source_ids() -> None:
    paragraphs = [
        {"id": "p001", "index": 1, "empty": False, "text": "1. Раздел"},
        {"id": "p002", "index": 2, "empty": False, "text": "- работа два месяца."},
        {"id": "p003", "index": 3, "empty": False, "text": "(или 10 часов)."},
        {"id": "p004", "index": 4, "empty": False, "text": "Строка без конца"},
        {"id": "p005", "index": 5, "empty": False, "text": "и продолжение строки."},
    ]
    rows = parse_paragraphs(paragraphs, DOC)
    joined = [row for row in rows if row.get("joined")]
    assert len(joined) == 2
    assert joined[0]["source_ids"] == ["p002", "p003"]
    assert joined[1]["source_ids"] == ["p004", "p005"]
    assert joined[0]["parts"] == ["- работа два месяца.", "(или 10 часов)."]
    assert joined[1]["parts"] == ["Строка без конца", "и продолжение строки."]


def test_lettered_steps_are_steps_not_list_items() -> None:
    paragraphs = [
        {"id": "p001", "index": 1, "empty": False, "text": "1. Раздел"},
        {"id": "p002", "index": 2, "empty": False, "text": "А). Сделать первое."},
        {"id": "p003", "index": 3, "empty": False, "text": "Б). Сделать второе."},
    ]
    rows = parse_paragraphs(paragraphs, DOC)
    assert [row["kind"] for row in rows] == ["heading", "step", "step"]
    assert [row["step_letter"] for row in rows[1:]] == ["А", "Б"]
    assert all(row["step_sequence_ok"] for row in rows[1:])
    listed = parse_paragraphs(
        [
            {"id": "p001", "index": 1, "empty": False, "text": "1. Раздел"},
            {"id": "p002", "index": 2, "empty": False, "text": "- первый пункт"},
            {"id": "p003", "index": 3, "empty": False, "text": "- второй пункт"},
        ],
        DOC,
    )
    assert [row["kind"] for row in listed[1:]] == ["list_item", "list_item"]
    assert all(row.get("step_letter") is None for row in listed)


def test_glued_number_is_recognized() -> None:
    paragraphs = [
        {"id": "p001", "index": 1, "empty": False, "text": "1.2.3.Текст пункта без пробела."},
    ]
    rows = parse_paragraphs(paragraphs, DOC)
    assert rows[0]["kind"] == "item"
    assert rows[0]["number"] == "1.2.3"


def test_heading_does_not_absorb_next_sentence() -> None:
    paragraphs = [
        {"id": "p001", "index": 1, "empty": False, "text": "1.2 Короткое имя"},
        {"id": "p002", "index": 2, "empty": False, "text": "Дальше идёт обычный текст."},
    ]
    rows = parse_paragraphs(paragraphs, DOC)
    assert rows[0]["kind"] == "heading"
    assert rows[1]["source_ids"] == ["p002"]


def test_mixed_quotes_become_guillemets() -> None:
    from trag_prep.quotes import normalize_quotes, quotes_unbalanced

    assert normalize_quotes('"пример”') == "«пример»"
    assert normalize_quotes("“пример”") == "«пример»"
    assert normalize_quotes("„пример“") == "«пример»"
    assert normalize_quotes("«пример\"") == "«пример»"
    assert normalize_quotes("'пример\"") == "«пример»"
    assert quotes_unbalanced('"пример”') is False
    assert quotes_unbalanced('"пример') is True


def test_shipped_rules_pass_their_tests() -> None:
    rules = merged_rules(PROJECT_ROOT / "prep" / "to-al3u", "maintenance")
    words = ["запрещается"]
    for rule in rules:
        validate_rule(rule, words)
        once = rule["tests"]["change"][0][0]
        after = apply_rule_text(rule, once)
        assert apply_rule_text(rule, after) == after


def test_rule_changing_number_is_rejected() -> None:
    rule = {
        "id": "RX",
        "mode": "simple",
        "kind": "clean",
        "find": "6 часов",
        "replace": "7 часов",
        "tests": {"change": [["6 часов", "7 часов"]], "keep": ["часов"]},
    }
    with pytest.raises(PrepError, match="число"):
        validate_rule(rule, [])


def test_rule_changing_ban_case_is_rejected() -> None:
    rule = {
        "id": "RY",
        "mode": "simple",
        "kind": "clean",
        "find": "ЗАПРЕЩАЕТСЯ",
        "replace": "запрещается",
        "tests": {"change": [["ЗАПРЕЩАЕТСЯ мыть", "запрещается мыть"]], "keep": ["мыть"]},
    }
    with pytest.raises(PrepError, match="критичное"):
        validate_rule(rule, ["запрещается"])


def test_clean_records_rule_and_keeps_protected_token() -> None:
    rules = merged_rules(PROJECT_ROOT / "prep" / "to-al3u", "maintenance")
    elements = [
        {
            "id": "p001",
            "source_ids": ["p001"],
            "indexes": [1],
            "kind": "item",
            "number": "1.1",
            "text": "1.1.Срок  7,5 часа;;",
        }
    ]
    cleaned = clean_elements(
        elements,
        rules,
        critical_words=["запрещается"],
        protected=["1.1"],
    )
    assert cleaned[0]["text"] == "1.1. Срок 7,5 ч;"
    assert {change["rule"] for change in cleaned[0]["changes"]} >= {"R01", "R02", "R05", "R10"}


def test_inspect_does_not_change_source(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    write_docx(source, ["1. Раздел", "• пункт"])
    before = sha256_file(source)
    report = inspect_document(source, "maintenance")
    assert sha256_file(source) == before
    assert report["paragraphs"] == 2
    assert report["rules_fired"]


def test_core_code_has_no_document_words() -> None:
    forbidden = ("автолифт", "то-1")
    root = PROJECT_ROOT / "trag_prep"
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        for word in forbidden:
            assert word not in text, path.name
