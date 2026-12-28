"""Тесты 240–242 и 246 ТЗ 1.4.24: леммы в BM25, четыре раздела, кеш, сравнение поиска."""

from __future__ import annotations

import hashlib

import numpy as np

from assistant_api.cache import RAGCache
from assistant_api.indexing import compute_index_version, index_components
from assistant_api.normalization.text_clean import tokenize
from assistant_api.retrieval import BM25Index, HybridRetriever, bm25_tokens, rank_parts
from assistant_api.settings import load_settings


def make_part(number: int, text: str, embedding) -> dict:
    return {
        "chunk_id": f"c{number}",
        "text": text,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "embedding": embedding,
        "section_id": f"s{number}",
        "section_no": number,
        "section_part_no": 1,
        "section_parts_total": 1,
        "section_path": f"Раздел {number}",
        "char_start": 0,
        "char_end": len(text),
        "embedding_text": text,
    }


def test_240_bm25_compares_lemmas_and_keeps_numbers_and_levels():
    documents = ["Перечень видов обслуживания", "Замена масла"]
    assert BM25Index(documents, token_fn=tokenize).scores("виды")[0] == 0
    scores = BM25Index(documents).scores("виды")
    assert scores[0] > 0 and scores[1] == 0
    assert bm25_tokens("ТО-1 через 250 ч, ЕО") == tokenize("ТО-1 через 250 ч, ЕО")


def test_240_lemmas_do_not_change_index_data():
    source = make_part(1, "Перечень видов", [1.0, 0.0])
    retriever = HybridRetriever([source])
    stored = retriever.parts[0]
    assert stored["chunk_id"] == "c1"
    assert retriever.embedding_texts == ["Перечень видов"]
    assert np.array_equal(stored["embedding"], [1.0, 0.0])


def test_241_four_sections_are_selected_by_default():
    parts = [make_part(n, f"текст {n}", [1.0, n / 10]) for n in range(1, 7)]
    assert load_settings().CONTEXT_UNITS_K == 4
    assert len(rank_parts(parts, "текст", [1.0, 0.0]).sections) == 4


def test_242_retriever_settings_change_cache_signature_not_index_version(tmp_path):
    current = load_settings()
    assert current.RETRIEVER_VERSION == 3
    previous = current.with_overrides({"RETRIEVER_VERSION": 2, "CONTEXT_UNITS_K": 3})
    signatures = []
    for number, settings in enumerate((current, previous)):
        cache = RAGCache(
            db_path=str(tmp_path / f"{number}.db"),
            embed_fn=lambda text: [1.0, 0.0],
            settings=settings,
            kb_version="kb",
            index_version="idx",
            prompt_version="p",
        )
        signatures.append(cache._signature("canonical", None, None, None))
    changed = {key for key in signatures[0] if signatures[0][key] != signatures[1][key]}
    assert changed == {"retriever_version", "context_units_k"}
    assert compute_index_version(index_components(current, "kb")) == compute_index_version(
        index_components(previous, "kb")
    )
