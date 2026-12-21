from __future__ import annotations

import copy
import hashlib

import pytest

from assistant_api.assembly import (
    SectionAssembler,
    assemble_section,
    join_part_texts,
    section_path_prefix,
)
from assistant_api.indexing import normalize_chunk_text


def make_case(source: str, bounds: list[tuple[int, int]], *, path: str = "П"):
    section_id = "section"
    total = len(bounds)
    section = {
        "section_id": section_id,
        "section_no": 1,
        "section_path": path,
        "char_start": bounds[0][0],
        "char_end": bounds[-1][1],
        "chars": bounds[-1][1] - bounds[0][0],
        "parts_total": total,
        "norm_sha256": hashlib.sha256(
            normalize_chunk_text(
                source[bounds[0][0] : bounds[-1][1]]
            ).encode("utf-8")
        ).hexdigest(),
    }
    rows = []
    docs = []
    for index, (start, end) in enumerate(bounds, 1):
        text = source[start:end]
        chunk_id = f"c{index}"
        metadata = {
            "section_id": section_id,
            "section_no": 1,
            "section_part_no": index,
            "section_parts_total": total,
            "section_char_start": section["char_start"],
            "section_char_end": section["char_end"],
            "section_norm_sha256": section["norm_sha256"],
            "section_path": path,
            "char_start": start,
            "char_end": end,
            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        }
        rows.append({"chunk_id": chunk_id, **metadata})
        docs.append({"chunk_id": chunk_id, "text": text, "metadata": dict(metadata)})
    pool = [
        {
            **copy.deepcopy(document),
            "distance": 0.1 * index,
            "similarity": 1 - 0.1 * index,
            "pool_rank": index,
        }
        for index, document in enumerate(docs, 1)
    ]
    return section, rows, docs, pool


def assemble(case, source, **kwargs):
    section, rows, docs, pool = case
    options = {
        "best_part_no": 1,
        "section_score": 0.75,
        "request_uuid": "request",
        "budget_left": 5000,
        "section_max_chars": 2000,
        "min_unit_chars": 0,
    }
    options.update(kwargs)
    return assemble_section(section, rows, docs, pool, source, **options)


@pytest.mark.parametrize(
    ("source", "bounds"),
    [
        ("abcdef", [(0, 3), (3, 6)]),
        ("abcdef", [(0, 5), (3, 6)]),
        ("abc \n def", [(0, 3), (6, 9)]),
    ],
    ids=["adjacency", "overlap", "whitespace-gap"],
)
def test_all_source_offset_join_cases_reproduce_whole_section(source, bounds):
    case = make_case(source, bounds)

    result = assemble(case, source)

    assert result.added
    assert result.text == source
    assert result.context_unit["mode"] == "whole"
    assert result.context_unit["partial"] is False
    assert all(result.checks.values())
    assert join_part_texts(case[2], source) == source


def test_context_unit_and_retrieved_dictionaries_match_7_6():
    source = "abcdef"
    case = make_case(source, [(0, 3), (3, 6)])
    # Часть 2 добавлена сборкой, а не найдена retrieval.
    case = (case[0], case[1], case[2], case[3][:1])

    result = assemble(case, source)

    assert result.context_unit == {
        "unit_rank": 1,
        "section_id": "section",
        "mode": "whole",
        "part_from": 1,
        "part_to": 2,
        "parts_total": 2,
        "chars": 6,
        "section_score": 0.75,
        "partial": False,
        "check_failed": None,
        "via_ref": False,
        "ref_from": None,
    }
    assert result.context_docs[0]["in_pool"] is True
    assert result.context_docs[0]["rank"] == 1
    assert result.context_docs[0]["used_in_prompt"] is True
    assert result.context_docs[1]["in_pool"] is False
    assert result.context_docs[1]["rank"] is None
    assert result.context_docs[1]["distance"] is None


def test_missing_part_fails_c1_and_uses_only_verified_pool_parts():
    source = "abcdef"
    section, rows, docs, pool = make_case(source, [(0, 2), (2, 4), (4, 6)])
    docs = [docs[0], docs[2]]
    # c3 валиден и получен, но не найден в pool: в fallback он запрещён.
    pool = [pool[0], pool[1]]

    result = assemble_section(
        section, rows, docs, pool, source,
        best_part_no=1, request_uuid="r", budget_left=5000, min_unit_chars=0,
    )

    assert result.context_unit["mode"] == "chunk"
    assert result.context_unit["partial"] is True
    assert result.context_unit["check_failed"] == "C1"
    assert result.text == "ab"
    incomplete = next(event for event in result.events if event["event"] == "section_incomplete")
    assert incomplete["code"] == "C1"
    assert incomplete["expected_parts"] == 3
    assert incomplete["actual_parts"] == 2


def test_damaged_text_is_never_sent_and_other_pool_parts_survive():
    source = "abcdef"
    section, rows, docs, pool = make_case(source, [(0, 2), (2, 4), (4, 6)])
    docs[1]["text"] = "XX"

    result = assemble_section(
        section, rows, docs, pool, source,
        best_part_no=2, request_uuid="r", budget_left=5000, min_unit_chars=0,
    )

    assert result.checks["C5"] is False
    assert result.checks["C6"] is False
    assert result.check_failed == "C5"
    assert result.context_unit["mode"] == "chunk"
    assert result.text == "ab\n\nef"
    assert "XX" not in result.text and "cd" not in result.text


@pytest.mark.parametrize(
    ("field", "value", "first_failed"),
    [
        ("section_id", "other", "C3"),
        ("section_part_no", 4, "C2"),
        ("char_start", 5, "C4"),
    ],
)
def test_damaged_metadata_is_excluded_from_chunk_fallback(field, value, first_failed):
    source = "abcdef"
    section, rows, docs, pool = make_case(source, [(0, 2), (2, 4), (4, 6)])
    docs[1]["metadata"][field] = value

    result = assemble_section(
        section, rows, docs, pool, source,
        best_part_no=2, request_uuid="r", budget_left=5000, min_unit_chars=0,
    )

    assert result.check_failed == first_failed
    assert result.context_unit["mode"] == "chunk"
    assert result.text == "ab\n\nef"


def test_c6_only_mismatch_excludes_mismatched_part_even_when_c5_passes():
    source = "abcdef"
    section, rows, docs, pool = make_case(source, [(0, 2), (2, 4), (4, 6)])
    rows[1]["text_sha256"] = "0" * 64

    result = assemble_section(
        section, rows, docs, pool, source,
        best_part_no=2, request_uuid="r", budget_left=5000, min_unit_chars=0,
    )

    assert result.checks["C5"] is True
    assert result.checks["C6"] is False
    assert result.check_failed == "C6"
    assert result.text == "ab\n\nef"
    assert not any(doc["chunk_id"] == "c2" for doc in result.context_docs)


def test_all_damaged_pool_parts_skip_section_with_integrity_event():
    source = "abcdef"
    section, rows, docs, pool = make_case(source, [(0, 2), (2, 4), (4, 6)])
    for doc in docs:
        doc["text"] = "XX"

    result = assemble_section(
        section, rows, docs, pool, source,
        best_part_no=1, request_uuid="r", budget_left=5000, min_unit_chars=0,
    )

    assert result.context_unit is None
    assert result.context_docs == []
    assert [event["event"] for event in result.events] == [
        "section_incomplete", "context_unit_skipped"
    ]
    assert result.events[-1]["reason"] == "integrity"


def test_non_whitespace_gap_fails_c4_and_is_not_joined_as_a_section():
    source = "abcXXdef"
    section, rows, docs, pool = make_case(source, [(0, 3), (5, 8)])
    # section registry описывает весь source, хотя части пропускают непробельные XX.
    section["char_end"] = 8
    section["norm_sha256"] = hashlib.sha256(
        normalize_chunk_text(source).encode("utf-8")
    ).hexdigest()
    for row in rows:
        row["section_char_end"] = 8
        row["section_norm_sha256"] = section["norm_sha256"]
    for doc in docs:
        doc["metadata"]["section_char_end"] = 8
        doc["metadata"]["section_norm_sha256"] = section["norm_sha256"]

    result = assemble_section(
        section, rows, docs, pool, source,
        best_part_no=1, request_uuid="r", budget_left=5000, min_unit_chars=0,
    )

    assert result.checks["C4"] is False
    assert result.context_unit["mode"] == "chunk"
    assert "XX" not in result.text


def five_part_case():
    source = "aaaabbbbccccddddeeee"
    return source, make_case(source, [(0, 4), (4, 8), (8, 12), (12, 16), (16, 20)])


def test_window_radius_and_prefix_are_deterministic_and_logged():
    source = "aaaabbbbccccddddeeeeffffgggg"
    bounds = [(index, index + 4) for index in range(0, len(source), 4)]
    case = make_case(source, bounds)
    prefix = section_path_prefix("П")
    section_max = len(prefix) + 12

    result = assemble(
        case, source, best_part_no=5, section_max_chars=section_max
    )

    assert result.context_unit["mode"] == "window"
    assert result.context_unit["partial"] is True
    assert (result.context_unit["part_from"], result.context_unit["part_to"]) == (4, 6)
    assert result.text == prefix + "ddddeeeeffff"
    assert result.context_unit["chars"] == len(result.text)
    event = next(event for event in result.events if event["event"] == "section_windowed")
    assert event == {
        "event": "section_windowed",
        "request_uuid": "request",
        "section_id": "section",
        "via_ref": False,
        "section_chars": 28,
        "window_chars": len(result.text),
        "part_from": 4,
        "part_to": 6,
        "parts_total": 7,
        "limit_reason": "section_max",
        "budget_left": 5000,
    }


def test_window_including_first_part_has_no_extra_section_prefix():
    source, case = five_part_case()

    result = assemble(case, source, best_part_no=1, section_max_chars=12)

    assert (result.context_unit["part_from"], result.context_unit["part_to"]) == (1, 3)
    assert result.text == "aaaabbbbcccc"
    assert not result.text.startswith("Раздел:")


def test_window_growth_is_retried_after_reaching_first_part_removes_prefix():
    source = "aaaabbbbccccddddeeeeffffgggg"
    bounds = [(index, index + 4) for index in range(0, len(source), 4)]
    case = make_case(source, bounds)
    limit = len(section_path_prefix("П")) + 12

    result = assemble(case, source, best_part_no=3, section_max_chars=limit)

    # После роста назад prefix удалён; ранее не помещавшаяся часть 5 теперь
    # помещается, а часть 6 уже превышает limit.
    assert (result.context_unit["part_from"], result.context_unit["part_to"]) == (1, 5)
    assert result.text == "aaaabbbbccccddddeeee"
    assert len(result.text) <= limit


def test_best_part_longer_than_window_limit_is_skipped_without_truncation():
    source, case = five_part_case()

    result = assemble(case, source, best_part_no=2, section_max_chars=3)

    assert result.context_unit is None
    assert result.text == ""
    event = result.events[-1]
    assert event["event"] == "context_unit_skipped"
    assert event["reason"] == "budget"
    assert event["section_chars"] == 20
    assert event["best_part_chars"] == 4
    assert event["budget_left"] == 5000
    assert event["via_ref"] is False


def test_budget_can_force_window_and_limit_reason_is_budget():
    source = "aaaabbbbcccc"
    case = make_case(source, [(0, 4), (4, 8), (8, 12)])
    whole = assemble(case, source, best_part_no=2, section_max_chars=100)
    assert whole.context_unit["mode"] == "whole"

    result = assemble(
        case, source, best_part_no=1, section_max_chars=100,
        budget_left=whole.budget_chars - 1,
    )

    assert result.context_unit["mode"] == "window"
    assert result.budget_chars <= whole.budget_chars - 1
    event = next(event for event in result.events if event["event"] == "section_windowed")
    assert event["limit_reason"] == "budget"


def test_exact_serialized_budget_fits_and_one_less_never_overflows():
    source = "text"
    case = make_case(source, [(0, 4)])
    extras = lambda unit, text: (7, 11)
    whole = assemble(case, source, budget_extras=extras)

    assert whole.budget_chars == len(whole.block) + 18
    exact = assemble(case, source, budget_left=whole.budget_chars, budget_extras=extras)
    skipped = assemble(case, source, budget_left=whole.budget_chars - 1, budget_extras=extras)

    assert exact.context_unit["mode"] == "whole"
    assert exact.budget_chars == whole.budget_chars
    assert skipped.context_unit["mode"] == "window"
    assert skipped.budget_chars <= whole.budget_chars - 1


def test_small_remaining_budget_stops_before_addition():
    source, case = five_part_case()

    result = assemble(case, source, budget_left=299, min_unit_chars=300)

    assert result.context_unit is None
    assert result.events[-1]["reason"] == "budget"
    assert not any(event["event"] == "section_windowed" for event in result.events)


def test_chunk_budget_skips_oversized_part_and_does_not_truncate():
    source = "abcdef"
    section, rows, docs, pool = make_case(source, [(0, 2), (2, 4), (4, 6)])
    docs = docs[:2]  # C1 -> chunk
    full = assemble_section(
        section, rows, docs, pool[:2], source,
        best_part_no=1, request_uuid="r", budget_left=5000, min_unit_chars=0,
    )
    assert full.text == "ab\n\ncd"

    limited = assemble_section(
        section, rows, docs, pool[:2], source,
        best_part_no=1, request_uuid="r", budget_left=full.budget_chars - 1,
        min_unit_chars=0,
    )

    assert limited.context_unit["mode"] == "chunk"
    assert limited.text == "ab"
    assert limited.budget_chars < full.budget_chars
    assert any(
        event["event"] == "context_unit_skipped"
        and event["reason"] == "budget"
        and event.get("section_part_no") == 2
        for event in limited.events
    )


class FakeRegistry:
    def __init__(self, section, rows):
        self.section = section
        self.rows = rows

    def sections(self, index_version):
        assert index_version == "v1"
        return [self.section]

    def chunks(self, index_version):
        assert index_version == "v1"
        return self.rows


class FakeCollection:
    def __init__(self, docs):
        self.docs = docs
        self.calls = []

    def get(self, ids, include):
        self.calls.append((ids, include))
        by_id = {doc["chunk_id"]: doc for doc in self.docs}
        selected = [by_id[chunk_id] for chunk_id in ids if chunk_id in by_id]
        return {
            "ids": [doc["chunk_id"] for doc in selected],
            "documents": [doc["text"] for doc in selected],
            "metadatas": [doc["metadata"] for doc in selected],
        }


def test_registry_chroma_adapter_fetches_all_parts_by_id_and_assembles_in_order():
    source = "abcdef"
    section, rows, docs, pool = make_case(source, [(0, 2), (2, 4), (4, 6)])
    collection = FakeCollection(list(reversed(docs)))
    assembler = SectionAssembler(
        collection, FakeRegistry(section, rows), "v1", source, min_unit_chars=0
    )
    candidate = {
        "section_id": "section", "section_score": 0.9,
        "best_part_no": 2, "pool_parts": pool[1:2],
    }

    result = assembler.assemble_selected([candidate], request_uuid="r")

    assert collection.calls == [
        (["c1", "c2", "c3"], ["documents", "metadatas"])
    ]
    assert result["context_units"][0]["mode"] == "whole"
    assert result["context_units"][0]["section_score"] == 0.9
    assert len(result["context_docs"]) == 3
    assert result["context_docs"][0]["in_pool"] is False
    assert result["context_docs"][1]["in_pool"] is True
    assert source in result["context"]
    assert result["budget_left"] == 6000 - result["results"][0].budget_chars
