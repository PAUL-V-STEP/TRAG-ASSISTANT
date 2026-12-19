from __future__ import annotations

import sqlite3
from datetime import timedelta

import pytest

from assistant_api.cache import RAGCache, make_cache_key, utc_now


def settings_for(tmp_path, **overrides):
    from assistant_api.settings import load_settings

    return load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "SEMANTIC_CACHE_ENABLED": False,
            **overrides,
        }
    )


def cache_for(tmp_path, *, index="index-a", name="cache.db", embed=None, **kwargs):
    settings = kwargs.pop("settings", None) or settings_for(tmp_path)
    return RAGCache(
        db_path=str(tmp_path / name),
        settings=settings,
        index_version=index,
        embed_fn=embed,
        **kwargs,
    )


def put(cache, answer="Ответ", query="Вопрос", **kwargs):
    return cache.set(
        query,
        answer,
        standalone=kwargs.pop("standalone", query),
        canonical=kwargs.pop("canonical", "канонический вопрос"),
        intent=kwargs.pop("intent", "procedure"),
        node=kwargs.pop("node", "гидросистема"),
        maintenance_level=kwargs.pop("maintenance_level", "ТО-1"),
        **kwargs,
    )


def get(cache, query="Вопрос", **kwargs):
    return cache.get(
        query,
        standalone=kwargs.pop("standalone", query),
        canonical=kwargs.pop("canonical", "другой canonical не фильтрует semantic"),
        slots=kwargs.pop(
            "slots",
            {
                "intent": "procedure",
                "node": "гидросистема",
                "maintenance_level": "ТО-1",
            },
        ),
        **kwargs,
    )


def test_empty_index_version_is_forbidden(tmp_path):
    with pytest.raises(ValueError, match="index_version"):
        cache_for(tmp_path, index="")


def test_exact_lookup_uses_full_normalized_question(tmp_path):
    cache = cache_for(tmp_path)
    key = put(cache, standalone="Полный вопрос", cache_ref_request_uuid="request-1")
    assert key is not None
    hit = get(cache, "Другое сырое обращение", standalone="Полный вопрос")
    assert hit["answer"] == "Ответ"
    assert hit["match_type"] == "exact"
    assert hit["cache_ref_request_uuid"] == "request-1"
    assert get(cache, standalone="Другой вопрос") is None


def test_index_model_prompt_and_normalizer_signatures_do_not_overwrite(tmp_path):
    variants = [
        cache_for(tmp_path, index="index-a", generation_model="model-a", prompt_version="p1"),
        cache_for(tmp_path, index="index-b", generation_model="model-a", prompt_version="p1"),
        cache_for(tmp_path, index="index-a", generation_model="model-b", prompt_version="p1"),
        cache_for(tmp_path, index="index-a", generation_model="model-a", prompt_version="p2"),
        cache_for(tmp_path, index="index-a", generation_model="model-a", normalizer_model="n2", prompt_version="p1"),
    ]
    for number, cache in enumerate(variants):
        put(cache, answer=f"Ответ {number}")
    assert variants[0].count() == len(variants)
    for number, cache in enumerate(variants):
        assert get(cache)["answer"] == f"Ответ {number}"


def test_same_full_key_is_idempotent_not_replace_by_query_hash(tmp_path):
    cache = cache_for(tmp_path)
    first_key = put(cache, answer="Первый")
    second_key = put(cache, answer="Второй")
    assert first_key == second_key
    assert cache.count() == 1
    assert get(cache)["answer"] == "Первый"


def test_old_cache_table_is_not_read_or_migrated(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE cache (query_hash TEXT PRIMARY KEY, query TEXT, answer TEXT)"
        )
        conn.execute("INSERT INTO cache VALUES ('hash', 'Вопрос', 'Старый ответ')")
    cache = cache_for(tmp_path, name="old.db")
    assert get(cache) is None
    assert cache.count() == 0
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0] == 1


def test_only_successful_accounted_answers_are_cached(tmp_path):
    cache = cache_for(tmp_path)
    assert put(cache, status="no_context") is None
    assert put(cache, status="error") is None
    assert put(cache, cost_accounted=False) is None
    assert cache.count() == 0


def test_exact_cache_ttl(tmp_path):
    settings = settings_for(tmp_path, CACHE_TTL_S=10)
    cache = cache_for(tmp_path, settings=settings)
    put(cache)
    old = (utc_now() - timedelta(seconds=11)).isoformat()
    with sqlite3.connect(cache.db_path) as conn:
        conn.execute("UPDATE cache_v2 SET created_utc=?", (old,))
    assert get(cache) is None


def test_semantic_hit_and_dual_ttl(tmp_path):
    settings = settings_for(
        tmp_path,
        SEMANTIC_CACHE_ENABLED=True,
        CACHE_TTL_S=100,
        SEMANTIC_CACHE_TTL_S=10,
    )
    cache = cache_for(tmp_path, settings=settings, embed=lambda _, **__: [1.0, 0.0])
    put(cache, query="Исходный вопрос")
    hit = get(cache, query="Перефразированный вопрос")
    assert hit["match_type"] == "semantic"
    assert hit["answer"] == "Ответ"

    aged = (utc_now() - timedelta(seconds=50)).isoformat()
    with sqlite3.connect(cache.db_path) as conn:
        conn.execute("UPDATE cache_v2 SET created_utc=?", (aged,))
    assert get(cache, query="Исходный вопрос")["match_type"] == "exact"
    assert get(cache, query="Перефразированный вопрос") is None

    expired = (utc_now() - timedelta(seconds=101)).isoformat()
    with sqlite3.connect(cache.db_path) as conn:
        conn.execute("UPDATE cache_v2 SET created_utc=?", (expired,))
    assert get(cache, query="Исходный вопрос") is None


def test_semantic_lookup_respects_full_signature(tmp_path):
    settings = settings_for(tmp_path, SEMANTIC_CACHE_ENABLED=True)
    first = cache_for(
        tmp_path,
        settings=settings,
        embed=lambda _, **__: [1.0, 0.0],
        generation_model="model-a",
    )
    second = cache_for(
        tmp_path,
        settings=settings,
        embed=lambda _, **__: [1.0, 0.0],
        generation_model="model-b",
    )
    put(first, answer="Модель A")
    put(second, answer="Модель B")
    assert get(first, query="Другой вопрос")["answer"] == "Модель A"
    assert get(second, query="Другой вопрос")["answer"] == "Модель B"


def test_cache_key_canonicalizes_signature_field_order():
    first = make_cache_key("hash", {"b": 2, "a": "текст"})
    second = make_cache_key("hash", {"a": "текст", "b": 2})
    assert first == second
    assert make_cache_key("hash", {"a": "другой", "b": 2}) != first
