"""Тест 195: ограничения 5.12."""

from assistant_api.qa_layer.query_text import embedding_text
from assistant_api.settings import load_settings


def test_195_thresholds_weights_and_embedding_model_stay_fixed():
    settings = load_settings()
    assert settings.QA_DIRECT_MAX_DISTANCE == 0.12
    assert settings.QA_HYBRID_MAX_DISTANCE == 0.25
    assert settings.QA_MIN_MARGIN == 0.03
    assert settings.QA_LEXICAL_WEIGHT == 0.3
    assert round(1 - settings.QA_LEXICAL_WEIGHT, 1) == 0.7
    assert settings.EMBEDDING_MODEL == "openai/text-embedding-3-small"
    assert settings.QA_DIRECT_CONFIRM_MAX_DISTANCE <= settings.QA_HYBRID_MAX_DISTANCE


def test_embedding_text_replaces_glossary_variant_and_drops_polite_phrase():
    settings = load_settings()
    text = embedding_text("Подскажите пожалуйста, какой уровень гидравлического масла?", settings)
    assert "пожалуйста" not in text
    assert "подскажите" not in text
    assert "гидравлического масла" in text
    kept = embedding_text("Когда проводят ежедневное обслуживание?", settings)
    assert kept == "Когда проводят ежедневное обслуживание?"
