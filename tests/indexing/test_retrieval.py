from __future__ import annotations

import hashlib
import math

import numpy as np
import pytest

from assistant_api.retrieval import (
    BM25Index,
    HybridRetriever,
    build_candidate_pool,
    group_sections,
    mmr_select_sections,
    rank_parts,
)


def part(
    chunk_id: str,
    text: str,
    embedding: list[float],
    *,
    section_id: str = "s1",
    section_no: int = 1,
    part_no: int = 1,
    char_start: int = 0,
    section_path: str = "Раздел",
    embedding_text: str | None = None,
) -> dict:
    return {
        "chunk_id": chunk_id,
        "text": text,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "embedding": embedding,
        "section_id": section_id,
        "section_no": section_no,
        "section_part_no": part_no,
        "section_parts_total": 1,
        "section_path": section_path,
        "char_start": char_start,
        "char_end": char_start + len(text),
        "embedding_text": embedding_text if embedding_text is not None else text,
    }


def test_duplicate_representatives_are_independent_and_missing_scores_are_computed():
    first = part(
        "a", "тело", [1, 0], section_id="a", part_no=1, char_start=20,
        embedding_text="тело",
    )
    second = part(
        "b", "тело", [0, 1], section_id="b", part_no=2, char_start=10,
        section_path="путь", embedding_text="путь\n\nтело",
    )

    pool = build_candidate_pool(
        [first, second], "путь", [1, 0], semantic_k=1, lexical_k=1
    )

    assert {item["chunk_id"] for item in pool} == {"a", "b"}
    a = next(item for item in pool if item["chunk_id"] == "a")
    b = next(item for item in pool if item["chunk_id"] == "b")
    assert a["semantic_rank"] == 1 and a["lexical_rank"] is None
    assert b["lexical_rank"] == 1 and b["semantic_rank"] is None
    assert a["distance"] == pytest.approx(0)
    assert b["distance"] == pytest.approx(1)
    assert a["bm25_score"] == 0
    assert b["bm25_score"] > 0


def test_semantic_duplicate_ties_use_char_start_then_chunk_id():
    earlier = part("z", "same", [1, 0], char_start=5)
    later = part("a", "same", [1, 0], char_start=10)
    other = part("other", "other", [0, 1], char_start=0)

    pool = build_candidate_pool(
        [later, other, earlier], "none", [1, 0], semantic_k=1, lexical_k=1
    )

    assert "z" in {item["chunk_id"] for item in pool}
    assert "a" not in {item["chunk_id"] for item in pool}

    same_offset_a = part("a", "same", [1, 0], char_start=5)
    pool = build_candidate_pool(
        [earlier, same_offset_a], "none", [1, 0], semantic_k=1, lexical_k=1
    )
    assert [item["chunk_id"] for item in pool] == ["a"]


def test_deduplication_happens_before_top_k_not_after():
    duplicates = [
        part(f"dup-{index}", "повтор", [1, 0], char_start=index)
        for index in range(3)
    ]
    unique = part("unique", "другое", [0.9, 0.1], char_start=10)

    pool = build_candidate_pool(
        duplicates + [unique], "без совпадений", [1, 0],
        semantic_k=2, lexical_k=1,
    )

    semantic = [item for item in pool if item["semantic_rank"] is not None]
    assert len(semantic) == 2
    assert {item["chunk_id"] for item in semantic} == {"dup-0", "unique"}


def test_min_max_zero_range_is_zero_and_weights_are_applied():
    rows = [
        part("a", "один", [1, 0], char_start=0),
        part("b", "два", [1, 0], char_start=10),
    ]
    pool = build_candidate_pool(rows, "отсутствует", [1, 0])

    assert all(item["semantic_norm"] == 0 for item in pool)
    assert all(item["lexical_norm"] == 0 for item in pool)
    assert all(item["relevance"] == 0 and math.isfinite(item["relevance"]) for item in pool)

    weighted = build_candidate_pool(
        rows, "один", [1, 0], semantic_weight=0.7, lexical_weight=0.3
    )
    for item in weighted:
        assert item["relevance"] == pytest.approx(
            0.7 * item["semantic_norm"] + 0.3 * item["lexical_norm"]
        )


def test_grouping_uses_max_relevance_and_lower_part_no_on_tie():
    rows = [
        part("p3", "3", [1, 0], part_no=3),
        part("p2", "2", [1, 0], part_no=2),
        part("p1", "1", [1, 0], part_no=1),
    ]
    for index, row in enumerate(rows):
        row["relevance"] = 0.5 if index else 0.4

    grouped = group_sections(rows)

    assert len(grouped) == 1
    assert grouped[0]["section_score"] == 0.5
    assert grouped[0]["best_part_no"] == 1


def candidate(section_no: int, score: float, embedding: list[float], section_id: str):
    best = part(
        f"{section_id}-part", section_id, embedding,
        section_id=section_id, section_no=section_no,
    )
    return {
        "section_id": section_id,
        "section_no": section_no,
        "section_score": score,
        "best_part_no": 1,
        "best_part": best,
    }


def test_mmr_first_step_and_all_tie_breaks_are_deterministic():
    candidates = [
        candidate(2, 0.8, [1, 0], "second"),
        candidate(1, 0.8, [1, 0], "first"),
        candidate(3, 0.8, [1, 0], "third"),
    ]

    selected = mmr_select_sections(candidates, context_units_k=3)

    assert [item["section_no"] for item in selected] == [1, 2, 3]
    assert selected[0]["max_similarity_to_selected"] == 0
    assert selected[0]["mmr_score"] == pytest.approx(0.75 * 0.8 - 0.25 * 0)


def test_mmr_penalizes_similarity_to_selected_best_part_embeddings():
    candidates = [
        candidate(1, 1.0, [1, 0], "best"),
        candidate(2, 0.9, [1, 0], "similar"),
        candidate(3, 0.8, [0, 1], "diverse"),
    ]

    selected = mmr_select_sections(candidates, context_units_k=2)

    assert [item["section_id"] for item in selected] == ["best", "diverse"]
    assert selected[1]["max_similarity_to_selected"] == pytest.approx(0)
    similar_score = 0.75 * 0.9 - 0.25 * 1
    diverse_score = 0.75 * 0.8
    assert diverse_score > similar_score


def test_rank_parts_returns_one_mmr_candidate_per_section_and_limits_to_three():
    rows = []
    for section_index in range(4):
        for part_no in range(1, 4):
            vector = [1.0, 0.0] if section_index == 0 else [0.0, 1.0]
            row = part(
                f"s{section_index}p{part_no}", f"текст {section_index} {part_no}",
                vector, section_id=f"s{section_index}", section_no=section_index,
                part_no=part_no, char_start=section_index * 100 + part_no,
            )
            rows.append(row)

    result = rank_parts(rows, "текст", [1, 0], context_units_k=3)

    assert len(result.pool) > 3
    assert len(result.sections) == 3
    assert len({item["section_id"] for item in result.sections}) == 3
    assert result.sections[0]["section_id"] == "s0"
    assert [item["mmr_rank"] for item in result.sections] == [1, 2, 3]


def test_bm25_uses_requested_parameters_and_yo_tokenization():
    index = BM25Index(["ёлка ёлка", "ёлка", "другое"])
    actual = index.scores("елка")
    count = 3
    df = 2
    idf = math.log(1 + (count - df + 0.5) / (df + 0.5))
    expected_first = idf * 2 * 2.5 / (2 + 1.5 * (1 - 0.75 + 0.75 * 1.5))
    assert actual[0] == pytest.approx(expected_first)
    assert actual[1] > 0
    assert actual[2] == 0


class FakeRegistry:
    def chunks(self, index_version):
        assert index_version == "v1"
        return [
            {
                "chunk_id": "one", "section_id": "s", "section_no": 1,
                "section_part_no": 1, "section_path": "Путь", "char_start": 0,
            },
            {
                "chunk_id": "two", "section_id": "s", "section_no": 1,
                "section_part_no": 2, "section_path": "Путь", "char_start": 4,
            },
        ]


class FakeCollection:
    def get(self, ids, include):
        assert ids == ["one", "two"]
        assert include == ["documents", "metadatas", "embeddings"]
        return {
            "ids": ["two", "one"],
            "documents": ["второй", "первый"],
            "metadatas": [
                {"section_part_no": 2, "section_path": "Путь"},
                {"section_part_no": 1, "section_path": "Путь"},
            ],
            "embeddings": [[0, 1], [1, 0]],
        }


def test_chroma_builder_uses_all_rows_and_adds_embedding_path_exactly_once():
    retriever = HybridRetriever.from_chroma(FakeCollection(), FakeRegistry(), "v1")

    assert retriever.embedding_texts == ["первый", "Путь\n\nвторой"]
    result = retriever.rank("путь", [1, 0])
    assert {item["chunk_id"] for item in result.pool} == {"one", "two"}


def test_invalid_or_mismatched_embeddings_fail_explicitly():
    with pytest.raises(ValueError, match="embedding"):
        build_candidate_pool(
            [dict(part("a", "a", [1, 0]), embedding=None)], "a", [1, 0]
        )
    with pytest.raises(ValueError, match="Размерность"):
        build_candidate_pool([part("a", "a", [1, 0])], "a", [1, 0, 0])
