"""Тест 206: сверка фактов, FACT_MATCH_VERSION=2."""

from assistant_api.evaluation.facts import fact_found, facts_strict


def test_206_fact_match_v2():
    assert fact_found("гидрожидкость", "Уровень гидрожидкости проверяют.")
    assert fact_found("ёлка", "елка")
    assert fact_found("−40 °C", "Допускается -40°С.")
    assert fact_found("5,2 ч", "Норма 5.2 ч.")
    assert not fact_found("2 ч", "Норма 3 ч.")
    assert not fact_found("5,2 ч", "Норма 5,2.")
    assert not fact_found("гидрожидкость бак", "Гидрожидкость в норме. Бак пуст.")
    assert facts_strict(["гидрожидкость"], "гидрожидкости") is False
    assert fact_found("гидрожидкость", "гидрожидкости")
