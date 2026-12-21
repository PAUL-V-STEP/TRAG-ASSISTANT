from __future__ import annotations

import hashlib

import pytest

from assistant_api.indexing import ChunkingError, base_chunk_id, normalize_chunk_text
from assistant_api.section_chunking import (
    chunk_canonical_sections,
    parse_canonical_sections,
)


def assemble(source: str, chunks) -> str:
    result = chunks[0].text
    previous_end = chunks[0].char_end
    for chunk in chunks[1:]:
        if chunk.char_start < previous_end:
            result += chunk.text[previous_end - chunk.char_start :]
        else:
            result += source[previous_end : chunk.char_start] + chunk.text
        previous_end = chunk.char_end
    return result


def test_heading_blocks_preamble_and_hierarchical_paths():
    source = (
        "Вводный текст.\n\n"
        "1. ОБЩИЕ СВЕДЕНИЯ\n\n"
        "1.1. НАЗНАЧЕНИЕ\n\n"
        "Тело первого раздела.\n\n"
        "ПРАВИЛА БЕЗОПАСНОСТИ\n\n"
        "Тело прописного раздела.\n\n"
        "## Дополнительные сведения\n\n"
        "Тело Markdown-раздела.\n\n"
        "2. ВТОРАЯ ГЛАВА\n\n"
        "Тело второй главы."
    )
    sections = parse_canonical_sections(source, source_path="docs/manual.txt")

    assert [section.section_kind for section in sections] == [
        "preamble",
        "section",
        "section",
        "section",
        "section",
    ]
    assert [section.section_no for section in sections] == list(range(5))
    assert sections[0].section_path == "Преамбула"
    assert sections[1].section_title == "1.1. НАЗНАЧЕНИЕ"
    assert sections[1].section_path == (
        "1. ОБЩИЕ СВЕДЕНИЯ › 1.1. НАЗНАЧЕНИЕ"
    )
    assert sections[2].section_path == (
        "1. ОБЩИЕ СВЕДЕНИЯ › 1.1. НАЗНАЧЕНИЕ › ПРАВИЛА БЕЗОПАСНОСТИ"
    )
    assert sections[3].section_path == (
        "1. ОБЩИЕ СВЕДЕНИЯ › 1.1. НАЗНАЧЕНИЕ › ## Дополнительные сведения"
    )
    assert sections[4].section_path == "2. ВТОРАЯ ГЛАВА"
    assert source[sections[1].char_start : sections[1].char_end].startswith(
        "1. ОБЩИЕ СВЕДЕНИЯ\n\n1.1. НАЗНАЧЕНИЕ"
    )


def test_context_hint_overrides_path_but_not_title_or_text():
    source = (
        "4.3.3. ТЕХНИЧЕСКОЕ ОБСЛУЖИВАНИЕ\n\n"
        "Контекст: Автолифт › 4.3 › 4.3.3\n\n"
        "Выполнить перечень работ."
    )
    section = parse_canonical_sections(source, source_path="manual.txt")[0]
    chunks = chunk_canonical_sections(source, source_path="manual.txt")

    assert section.section_path == "Автолифт › 4.3 › 4.3.3"
    assert section.section_title == "4.3.3. ТЕХНИЧЕСКОЕ ОБСЛУЖИВАНИЕ"
    assert "Контекст: Автолифт › 4.3 › 4.3.3" in chunks[0].text


def test_context_line_inside_body_does_not_override_path():
    source = (
        "1. ГЛАВА\n\n"
        "Первая строка тела\nКонтекст: Не подсказка для пути\n\n"
        "Второй абзац тела."
    )
    section = parse_canonical_sections(source, source_path="manual.txt")[0]

    assert section.section_path == "1. ГЛАВА"


def test_list_items_context_and_long_or_punctuated_numbered_lines_are_not_headings():
    long_item = "2.1 Проверить " + "очень длинное содержание. " * 6
    source = (
        "1) элемент перечня\n\n"
        "- второй элемент\n\n"
        "• третий элемент\n\n"
        "– четвёртый элемент\n\n"
        "Контекст: НЕ ЗАГОЛОВОК\n\n"
        "3.4 Пункт с запятой,\n\n"
        "5.6 Пункт с точкой с запятой;\n\n"
        + long_item
        + "\n\n"
        + "АБ\n\n"
        + "12345"
    )
    sections = parse_canonical_sections(source, source_path="manual.txt")

    assert len(long_item) > 120
    assert len(sections) == 1
    assert sections[0].section_kind == "preamble"
    assert source[sections[0].char_start : sections[0].char_end] == source


def test_uppercase_heading_requires_three_letters_and_all_letters_uppercase():
    source = (
        "АБ\n\n"
        "Обычный текст с строчными буквами.\n\n"
        "ABC 123 — ДОПУСТИМЫЙ ЗАГОЛОВОК\n\n"
        "Тело."
    )
    sections = parse_canonical_sections(source, source_path="manual.txt")

    assert len(sections) == 2
    assert sections[0].section_kind == "preamble"
    assert sections[1].section_title == "ABC 123 — ДОПУСТИМЫЙ ЗАГОЛОВОК"


def test_short_tail_is_retained_and_section_reassembles_exactly():
    tail = "Короткий хвост."
    source = "1. ГЛАВА\n\n" + "а" * 100 + "\n\n" + tail
    chunks = chunk_canonical_sections(
        source,
        source_path="manual.txt",
        chunk_size=120,
        overlap=20,
    )

    assert len(chunks) == 2
    assert len(chunks[1].text) < 50
    assert chunks[1].text.endswith(tail)
    assert chunks[0].char_start == 0
    assert chunks[-1].char_end == len(source)
    assert assemble(source, chunks) == source
    assert [chunk.section_part_no for chunk in chunks] == [1, 2]
    assert {chunk.section_parts_total for chunk in chunks} == {2}


def test_short_sections_and_short_tail_across_section_boundary_are_not_lost():
    source = (
        "1. ПЕРВАЯ ГЛАВА\n\n"
        + "а" * 100
        + "\n\nХвост.\n\n"
        + "2. ВТОРАЯ ГЛАВА\n\nМалое тело."
    )
    chunks = chunk_canonical_sections(
        source,
        source_path="manual.txt",
        chunk_size=120,
        overlap=20,
    )

    assert len(chunks) == 3
    assert chunks[0].section_id == chunks[1].section_id
    assert chunks[2].section_id != chunks[1].section_id
    assert "2. ВТОРАЯ ГЛАВА" not in chunks[1].text
    assert "Хвост." not in chunks[2].text
    assert chunks[2].text == "2. ВТОРАЯ ГЛАВА\n\nМалое тело."
    assert [chunk.position for chunk in chunks] == [0, 1, 2]


def test_offsets_are_absolute_code_points_and_text_is_exact_original_slice():
    source = "Преамбула 😀.\n\n1. ГЛАВА\n\nТекст\tс табом и буквой é."
    chunks = chunk_canonical_sections(
        source,
        source_path="docs/manual.txt",
        chunk_size=500,
        overlap=100,
    )

    assert len(chunks) == 2
    assert chunks[1].char_start == source.index("1. ГЛАВА")
    for chunk in chunks:
        assert chunk.text == source[chunk.char_start : chunk.char_end]
        assert chunk.text_sha256 == hashlib.sha256(chunk.text.encode("utf-8")).hexdigest()


def test_duplicate_section_and_chunk_ids_get_global_ordered_suffixes():
    source = (
        "1. ПОВТОР\n\nОдинаковое тело.\n\n"
        "1. ПОВТОР\n\n\nОдинаковое тело."
    )
    chunks = chunk_canonical_sections(source, source_path="manual.txt")

    assert len(chunks) == 2
    first_base = base_chunk_id("manual.txt", chunks[0].text)
    assert chunks[0].chunk_id == first_base
    assert chunks[1].chunk_id == first_base + "-2"
    assert chunks[0].section_id != chunks[1].section_id
    assert chunks[1].section_id == chunks[0].section_id + "-2"
    assert chunks[0].text_sha256 != chunks[1].text_sha256
    assert chunks[0].section_norm_sha256 == chunks[1].section_norm_sha256


def test_section_id_depends_on_heading_block_not_body():
    first = parse_canonical_sections(
        "1. ГЛАВА\n\nПервое тело.", source_path="manual.txt"
    )[0]
    changed = parse_canonical_sections(
        "1. ГЛАВА\n\nСовсем другое тело.", source_path="manual.txt"
    )[0]
    other_path = parse_canonical_sections(
        "1. ГЛАВА\n\nПервое тело.", source_path="other.txt"
    )[0]

    assert changed.section_id == first.section_id
    assert other_path.section_id != first.section_id
    assert len(first.section_id) == 12


def test_all_part_metadata_hashes_and_embedding_prefixes_are_consistent():
    source = "1. ГЛАВА\n\n" + "а" * 100 + "\n\nХвост."
    chunks = chunk_canonical_sections(
        source,
        source_path="manual.txt",
        chunk_size=110,
        overlap=20,
    )
    section = parse_canonical_sections(source, source_path="manual.txt")[0]

    for chunk in chunks:
        assert chunk.section_char_start == section.char_start
        assert chunk.section_char_end == section.char_end
        assert chunk.section_norm_sha256 == hashlib.sha256(
            normalize_chunk_text(source[section.char_start : section.char_end]).encode(
                "utf-8"
            )
        ).hexdigest()
        assert chunk.metadata["section_id"] == chunk.section_id
        assert chunk.metadata["embedding_text_sha256"] == hashlib.sha256(
            chunk.embedding_text.encode("utf-8")
        ).hexdigest()
    assert chunks[0].embedding_text == chunks[0].text
    assert chunks[1].embedding_text == section.section_path + "\n\n" + chunks[1].text
    assert chunks[0].chunk_id != chunks[1].chunk_id


def test_whitespace_only_source_has_no_sections_or_chunks():
    assert parse_canonical_sections(" \n\t\n", source_path="manual.txt") == []
    assert chunk_canonical_sections(" \n\t\n", source_path="manual.txt") == []


def test_outer_and_intersection_whitespace_does_not_create_empty_parts():
    source = "\n\n1. ГЛАВА\n\nТело.\n\n\n2. ГЛАВА\n\nВторое тело.\n\t"
    sections = parse_canonical_sections(source, source_path="manual.txt")
    chunks = chunk_canonical_sections(source, source_path="manual.txt")

    assert len(sections) == len(chunks) == 2
    assert sections[0].char_start == chunks[0].char_start == source.index("1. ГЛАВА")
    assert sections[-1].char_end == chunks[-1].char_end == source.rindex(".") + 1
    for index, section in enumerate(sections):
        section_chunks = [chunk for chunk in chunks if chunk.section_no == index]
        assert assemble(source, section_chunks) == source[
            section.char_start : section.char_end
        ]


def test_heading_block_without_body_is_an_error():
    for source in (
        "1. ГЛАВА",
        "1. ГЛАВА\n\n1.1. ПОДРАЗДЕЛ\n\n",
        "1. ГЛАВА\n\nКонтекст: Машина › Глава\n\n",
    ):
        with pytest.raises(ChunkingError, match="не содержит тела"):
            parse_canonical_sections(source, source_path="manual.txt")


def test_markdown_number_participates_in_hierarchy():
    source = (
        "1. ГЛАВА\n\nТело главы.\n\n"
        "## 1.2. ПОДРАЗДЕЛ\n\nТело подраздела."
    )
    sections = parse_canonical_sections(source, source_path="manual.txt")

    assert sections[1].section_path == "1. ГЛАВА › ## 1.2. ПОДРАЗДЕЛ"


def test_invalid_chunker_parameters_are_rejected():
    with pytest.raises(ValueError):
        chunk_canonical_sections(
            "Текст.", source_path="manual.txt", chunk_size=100, overlap=100
        )


def test_empty_context_prefix_disables_hints_without_disabling_headings():
    source = "1. ГЛАВА\n\nКонтекст: Не подсказка\n\nТело."
    section = parse_canonical_sections(
        source,
        source_path="manual.txt",
        section_context_prefix="",
    )[0]

    assert section.section_path == "1. ГЛАВА"
    assert "Контекст: Не подсказка" in source[section.char_start : section.char_end]
