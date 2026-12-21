from __future__ import annotations

from pathlib import Path

from assistant_api.references import (
    ExtractedReference,
    PromptReference,
    ReferenceCatalog,
    ReferenceMarkerState,
    extract_references,
    format_reference_legend,
    insert_reference_markers,
    load_reference_catalog,
    make_ref_key,
    process_model_answer,
)
from assistant_api.section_chunking import DocumentSection

ROOT = Path(__file__).parents[2]


def section(
    source: str,
    *,
    number: int = 1,
    title: str = "1. РАЗДЕЛ",
    path: str = "1. Раздел",
    section_id: str = "section-1",
) -> DocumentSection:
    return DocumentSection(
        section_id=section_id,
        section_no=number,
        section_kind="section",
        section_path=path,
        section_title=title,
        char_start=0,
        char_end=len(source),
        norm_sha256="test",
    )


def test_catalog_normalization_transliterates_and_expands_abbreviations():
    catalog = load_reference_catalog(ROOT / "missing_docs.yaml")
    cyrillic = (
        'согласно «Руководству по эксплуатации автомобиля шасси '
        'Мерседес Бенц ATEGO 1518»'
    )
    latin = (
        "в соответствии с Руководством по эксплуатации автомобиля шасси "
        "Mercedes-Benz Atego 1518"
    )
    assert make_ref_key(cyrillic, catalog=catalog) == (
        "руков экспл автом шасси merce benz atego 1518"
    )
    assert make_ref_key(latin, catalog=catalog) == make_ref_key(cyrillic, catalog=catalog)
    assert make_ref_key("ТО и ИЭ автомобиля", catalog=catalog) == (
        "техни описа инстр экспл автом"
    )
    assert make_ref_key("инструкция по обслуживанию АКБ", catalog=catalog) == (
        "инстр обслу аккум батар"
    )


def test_catalog_matches_title_alias_and_never_uses_fuzzy_containment():
    catalog = load_reference_catalog(ROOT / "missing_docs.yaml")
    full = "Руководство по эксплуатации автомобиля шасси Mercedes-Benz Atego 1518"
    alias = "Руководство по эксплуатации шасси Мерседес Бенц Атего"
    title_match = catalog.match(make_ref_key(full, catalog=catalog))
    alias_match = catalog.match(make_ref_key(alias, catalog=catalog))
    assert title_match is not None
    assert title_match.doc_id == "atego-1518-re"
    assert title_match.map_source == "title"
    assert alias_match is not None
    assert alias_match.doc_id == "atego-1518-re"
    assert alias_match.map_source == "alias"
    # token_set_ratio мог бы свести эти названия, рабочее сопоставление этого не делает.
    assert catalog.match("руков экспл") is None


def test_ambiguous_key_requires_matching_override():
    catalog = ReferenceCatalog.from_mapping(
        {
            "documents": [
                {
                    "doc_id": "vehicle",
                    "title": "Руководство по эксплуатации автомобиля",
                    "aliases": ["Руководство по эксплуатации"],
                    "status": "missing",
                    "verified_by": "owner",
                },
                {
                    "doc_id": "pump",
                    "title": "Руководство по эксплуатации насосной установки",
                    "aliases": ["Руководство по эксплуатации"],
                    "status": "missing",
                    "verified_by": "owner",
                },
            ],
            "overrides": [
                {
                    "section_path_contains": "4.3.5",
                    "ref_key": "руков экспл",
                    "doc_id": "pump",
                }
            ],
        }
    )
    assert catalog.match("руков экспл", section_path="4.3.5. Замена").doc_id == "pump"
    assert catalog.match("руков экспл", section_path="4.3.5. Замена").map_source == "override"
    assert catalog.match("руков экспл", section_path="4.1.5. Шасси") is None


def test_extraction_classifies_absolute_internal_unresolved_external_and_nav_refs():
    source = (
        "1. ПЕРВЫЙ\n\nСм. п. 2 и табл. 7.\n\n"
        "2. ВТОРОЙ\n\n"
        "Работы согласно инструкции по обслуживанию аккумуляторных батарей "
        "(документ отсутствует в базе знаний).\n\n"
        "Где встречается: пп. 1–2."
    )
    first_end = source.index("2. ВТОРОЙ")
    first = DocumentSection(
        "first", 1, "section", "1. Первый", "1. ПЕРВЫЙ", 0, first_end, "a"
    )
    second = DocumentSection(
        "second",
        2,
        "section",
        "2. Второй",
        "2. ВТОРОЙ",
        first_end,
        len(source),
        "b",
    )
    refs = extract_references(
        source,
        [second, first],
        catalog=load_reference_catalog(ROOT / "missing_docs.yaml"),
    )
    assert [ref.kind for ref in refs] == ["internal", "unresolved", "external", "nav"]
    assert refs[0].target_section_id == "second"
    assert refs[2].doc_id == "battery-instruction"
    assert refs[2].map_source == "title"
    assert [ref.ref_no for ref in refs] == [1, 2, 3, 4]
    for ref in refs:
        assert source[ref.char_start : ref.char_end] == ref.ref_text
    assert refs[2].ref_text.startswith("согласно инструкции")
    assert refs[2].ref_text.endswith("(документ отсутствует в базе знаний)")


def test_absence_note_makes_appendix_external_and_removes_note_from_key():
    source = (
        "1. РАЗДЕЛ\n\n"
        "Подтянуть (см. Приложение 3; приложение 3 отсутствует в базе знаний) "
        "(трудоемкость — 0,5 ч)."
    )
    refs = extract_references(source, [section(source)])
    assert len(refs) == 1
    assert refs[0].kind == "external"
    assert refs[0].ref_text == "(см. Приложение 3; приложение 3 отсутствует в базе знаний)"
    assert refs[0].ref_key == "прило 3"


def test_marker_positions_respect_overlap_char_end_minus_one_and_fragment_end():
    source = "0123456789" * 5
    prefix = "[Фрагмент 1]\n"
    first = section("1. РАЗДЕЛ")
    refs = [
        # char_end == концу первой части: последний символ есть только в первой части.
        ExtractedReference(
            1, first.section_id, "external", 10, 30, source[10:30], "one"
        ),
        ExtractedReference(
            2, first.section_id, "unresolved", 40, 50, source[40:50], "two"
        ),
        ExtractedReference(
            3, first.section_id, "external", 45, 55, source[45:50], "outside"
        ),
    ]
    result = insert_reference_markers(
        prefix + source,
        [(0, 30), (20, 50)],
        refs,
        prefix_length=len(prefix),
        index_version="v1",
    )
    assert result.text == prefix + source[:30] + "[Д1]" + source[30:50] + "[Д2]"
    assert [(marker.position, marker.n) for marker in result.markers] == [
        (len(prefix) + 30, 1),
        (len(prefix) + 50, 2),
    ]
    assert len(result.state.entries) == 2


def test_same_doc_id_reuses_number_across_fragments_and_unmapped_refs_do_not_merge():
    catalog = load_reference_catalog(ROOT / "missing_docs.yaml")
    source = "Работы согласно инструкции по обслуживанию аккумуляторных батарей (документ отсутствует в базе знаний)."
    refs = extract_references(source, [section(source)], catalog=catalog)
    state = ReferenceMarkerState("v1")
    first = insert_reference_markers(source, [(0, len(source))], refs, catalog=catalog, state=state)
    second = insert_reference_markers(source, [(0, len(source))], refs, catalog=catalog, state=state)
    assert first.text == second.text
    assert [entry.n for entry in state.entries] == [1]

    unmatched = ExtractedReference(
        10, refs[0].section_id, refs[0].kind, refs[0].char_start, refs[0].char_end,
        refs[0].ref_text, refs[0].ref_key,
    )
    other = ExtractedReference(
        11, refs[0].section_id, refs[0].kind, refs[0].char_start, refs[0].char_end,
        refs[0].ref_text, refs[0].ref_key,
    )
    unmatched_state = ReferenceMarkerState("v1")
    insert_reference_markers(source, [(0, len(source))], [unmatched, other], state=unmatched_state)
    assert len(unmatched_state.entries) == 2
    assert unmatched_state.entries[0].notice_identity == "ref:v1:10"
    assert unmatched_state.entries[1].notice_identity == "ref:v1:11"


def test_in_kb_never_produces_marker_legend_or_fallback_notice():
    catalog = ReferenceCatalog.from_mapping(
        {
            "documents": [
                {
                    "doc_id": "present",
                    "title": "Инструкция по обслуживанию аккумуляторных батарей",
                    "status": "in_kb",
                    "verified_by": "owner",
                    "target_section_id": "battery",
                }
            ]
        }
    )
    source = (
        "1. РАЗДЕЛ\n\nСогласно инструкции по обслуживанию аккумуляторных батарей "
        "(документ отсутствует в базе знаний) выполнить работы."
    )
    refs = extract_references(source, [section(source)], catalog=catalog)
    assert refs[0].doc_id == "present"
    assert refs[0].target_section_id == "battery"
    marked = insert_reference_markers(source, [(0, len(source))], refs, catalog=catalog)
    assert marked.text == source
    assert marked.state.entries == []
    assert format_reference_legend(marked.state.entries) == ""
    processed = process_model_answer(refs[0].ref_text, marked.state)
    assert processed.notices == ()


def test_answer_processing_removes_invalid_and_deduplicates_in_first_marker_order():
    entries = [
        PromptReference(1, "doc:one", "one", "Первый", "ссылка один"),
        PromptReference(2, "doc:two", "two", "Второй", "ссылка два"),
        PromptReference(3, "doc:three", "three", "Третий", "ссылка три"),
    ]
    result = process_model_answer(
        "Сначала второй[Д2], затем первый[Д1], повтор[Д2], ошибка[Д99].",
        entries,
    )
    assert "[Д" not in result.answer
    assert result.invalid_markers == (99,)
    assert [notice.n for notice in result.notices] == [2, 1]
    assert [notice.source for notice in result.notices] == ["marker", "marker"]
    assert result.ref_notices == [
        {"notice_identity": "doc:two", "doc_id": "two", "n": 2, "source": "marker"},
        {"notice_identity": "doc:one", "doc_id": "one", "n": 1, "source": "marker"},
    ]
    assert result.formatted_answer.index("Сначала") < result.formatted_answer.index("Примечание.")


def test_fallback_uses_partial_ratio_threshold_and_respects_limit():
    ref_text = (
        "согласно инструкции по обслуживанию аккумуляторных батарей "
        "(документ отсутствует в базе знаний)"
    )
    entry = PromptReference(
        1,
        "doc:battery-instruction",
        "battery-instruction",
        "Инструкция по обслуживанию аккумуляторных батарей",
        ref_text,
    )
    paraphrase = "Нужно выполнить работы " + ref_text.replace(
        "аккумуляторных", "аккумуляторные"
    )
    close = process_model_answer(paraphrase, [entry])
    unrelated = process_model_answer("ТО-1 выполняется через два месяца.", [entry])
    assert close.ref_notices[0]["source"] == "fallback"
    assert 80 <= close.notices[0].similarity < 100
    score = close.notices[0].similarity
    assert process_model_answer(
        paraphrase, [entry], fallback_ratio=score
    ).notices[0].source == "fallback"
    assert process_model_answer(
        paraphrase, [entry], fallback_ratio=score + 0.01
    ).notices == ()
    assert unrelated.notices == ()
    assert process_model_answer(ref_text, [entry], max_notices=0).notices == ()


def test_unmapped_notice_uses_original_phrase_and_legend_is_canonical_for_mapped():
    unmapped = PromptReference(1, "ref:v1:7", None, None, "см. Приложение 3")
    result = process_model_answer("Есть ссылка[Д1]", [unmapped])
    assert result.notices_text == (
        "Руководство ссылается: «см. Приложение 3». Этого документа нет в моей "
        "базе знаний; дополнительная информация может содержаться в нём."
    )
    mapped = PromptReference(1, "doc:one", "one", "Каноническое название", "исходная фраза")
    assert format_reference_legend([mapped]) == (
        "Внешние документы:\n"
        "Д1 — Каноническое название: документа нет в базе знаний."
    )
