"""Тесты 199–202: обязательный pymorphy3, аббревиатуры и граница раздела RAGAS."""

from __future__ import annotations

import builtins

import pytest

from assistant_api.evaluate_ragas import _matches_expected_section
from assistant_api.indexing import index_components
from assistant_api.normalization import canonicalizer
from assistant_api.normalization.canonicalizer import canonicalize, glossary_abbreviations
from assistant_api.normalization.glossary import load_glossary
from assistant_api.normalization.input_fix import fix_input
from assistant_api.settings import load_settings


def _level(question: str) -> str | None:
    return canonicalize(question)["entities"].maintenance_level


def test_abbreviations_do_not_match_function_words_or_units():
    for question in (
        "Что делать с машиной в конце рабочего дня?",
        "Что делать с автолифтом перед выездом?",
        "со склада",
        "при ветре 25 м/с",
        "что-то",
        "то есть",
        "что входит в со",
    ):
        assert _level(question) is None, question


def test_unit_mask_does_not_join_neighboring_words():
    entities = canonicalize("Сколько моющего средства на 10 л воды?")["entities"]
    assert entities.operation != "проверка гидрожидкости на воду"
    assert canonicalize("при ветре 25 м/с")["entities"].maintenance_level is None


def test_multiword_operation_with_preposition_still_matches():
    entities = canonicalize("Какие уровни жидкостей проверить перед выездом на перрон?")["entities"]
    assert entities.operation == "подготовка к выезду"
    assert entities.maintenance_level is None


def test_abbreviations_and_level_phrases_are_recognized():
    assert _level("СО") == "СО"
    assert _level("сезонное обслуживание") == "СО"
    assert _level("весной и осенью") == "СО"
    assert _level("ЕО") == "ЕО"
    assert _level("ежедневное") == "ЕО"
    assert _level("ео") == "ЕО"
    assert _level("ТО-1") == "ТО-1"
    assert _level("то-1") == "ТО-1"


def test_abbreviation_list_and_cache_signature_exclude_index_version():
    settings = load_settings()
    abbreviations = glossary_abbreviations(load_glossary(settings))
    assert "СО" in abbreviations
    assert "ЕО" in abbreviations
    assert "ТО-1" in abbreviations
    assert settings.LEMMA_RULES_VERSION == "1"
    components = index_components(settings, "kb")
    assert "LEMMA_RULES_VERSION" not in components
    assert "lemma_rules_version" not in components


def test_missing_pymorphy3_blocks_pipeline_fix_input_and_eval(monkeypatch):
    canonicalizer._morph.cache_clear()
    canonicalizer.lemmatize_token.cache_clear()
    canonicalizer._word_is_known.cache_clear()
    canonicalizer._token_pos.cache_clear()
    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name == "pymorphy3" or name.startswith("pymorphy3."):
            raise ImportError("blocked for test")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    try:
        with pytest.raises(canonicalizer.MorphAnalyzerUnavailable, match="pymorphy3"):
            from assistant_api.rag_pipeline import RAGPipeline

            RAGPipeline()
        with pytest.raises(canonicalizer.MorphAnalyzerUnavailable, match="pymorphy3"):
            fix_input("Проверка масла")
        with pytest.raises(canonicalizer.MorphAnalyzerUnavailable, match="pymorphy3"):
            from assistant_api.evaluate_ragas import evaluate_rag_system

            evaluate_rag_system()
    finally:
        canonicalizer._morph.cache_clear()
        canonicalizer.lemmatize_token.cache_clear()
        canonicalizer._word_is_known.cache_clear()
        canonicalizer._token_pos.cache_clear()


def test_expected_section_matches_parent_and_rejects_neighbors():
    parent = {
        "section_id": "fcd9c0f74368",
        "metadata": {
            "section_path": (
                "Автолифт АЛ 3У-М6 › 4. Техническое обслуживание › "
                "4.3. Виды и периодичность технического обслуживания › "
                "4.3.1. Перечень видов технического обслуживания"
            )
        },
    }
    child = {
        "section_id": "child",
        "metadata": {
            "section_path": (
                "Автолифт АЛ 3У-М6 › 4. Техническое обслуживание › "
                "4.3. Виды и периодичность технического обслуживания › "
                "4.3.1. Перечень видов технического обслуживания › "
                "4.3.1.2. Дочерний пункт"
            )
        },
    }
    neighbor = {
        "section_id": "aaaaaaaaaaaa",
        "metadata": {
            "section_path": "Автолифт АЛ 3У-М6 › 4. Техническое обслуживание › 4.3.10. Соседний раздел"
        },
    }
    assert _matches_expected_section(parent, "4.3.1")
    assert not _matches_expected_section(parent, "4.3.2")
    assert not _matches_expected_section(neighbor, "4.3.1")
    assert _matches_expected_section(child, "4.3.1")
