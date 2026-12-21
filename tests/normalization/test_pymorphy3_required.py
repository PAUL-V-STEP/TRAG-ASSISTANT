"""pymorphy3 обязателен: без пакета запуск и лемматизация завершаются ошибкой."""

from __future__ import annotations

import builtins

import pytest

from assistant_api.normalization import canonicalizer


def test_lemmatize_uses_pymorphy3_normal_form():
    assert canonicalizer.lemmatize_token("масла") == "масло"
    assert canonicalizer.require_morph() is not None


def test_missing_pymorphy3_is_startup_error(monkeypatch):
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
            canonicalizer.require_morph()
    finally:
        canonicalizer._morph.cache_clear()
        canonicalizer.lemmatize_token.cache_clear()
        canonicalizer._word_is_known.cache_clear()
        canonicalizer._token_pos.cache_clear()
