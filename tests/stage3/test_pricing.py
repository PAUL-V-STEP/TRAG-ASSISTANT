from __future__ import annotations

import pytest

from assistant_api.errors import AccountingUnavailableError
from assistant_api.pricing import PriceBook


class FakeEncoding:
    def encode(self, text):
        return list(text)


def test_chat_reserve_uses_expected_input_max_output_and_safety(monkeypatch):
    book = PriceBook()
    monkeypatch.setattr(book, "_encoding", lambda: FakeEncoding())
    reserve = book.reserve(
        kind="generate",
        model="openai/gpt-6-luna",
        payload={
            "messages": [{"role": "user", "content": "12345"}],
            "max_completion_tokens": 500,
        },
        safety_factor=1.2,
    )
    # 4 служебных + 4 токена role=user + 5 входных; затем output 500 и запас 1.2.
    assert reserve == 0.0905


def test_large_context_uses_higher_rates():
    book = PriceBook()
    assert book._chat_rates("openai/gpt-6-luna", 271999) == (30.0, 150.0)
    assert book._chat_rates("openai/gpt-6-luna", 272000) == (60.0, 225.0)


def test_embedding_reserve_and_estimated_usage(monkeypatch):
    book = PriceBook()
    monkeypatch.setattr(book, "_encoding", lambda: FakeEncoding())
    reserve = book.reserve(
        kind="embed_index",
        model="openai/text-embedding-3-small",
        payload={"input": ["x" * 1000]},
        safety_factor=1.2,
    )
    assert reserve == 0.0062
    estimated = book.estimate_usage(
        kind="generate",
        model="openai/gpt-6-luna",
        prompt_tokens=10,
        completion_tokens=5,
        embedding_tokens=None,
    )
    assert estimated == 0.0011


def test_tiny_embedding_reserve_rounds_up_not_to_zero(monkeypatch):
    book = PriceBook()
    monkeypatch.setattr(book, "_encoding", lambda: FakeEncoding())
    reserve = book.reserve(
        kind="embed_retrieval",
        model="openai/text-embedding-3-small",
        payload={"input": ["x"]},
        safety_factor=1.2,
    )
    assert reserve == 0.0001


def test_missing_tariff_is_fail_closed(tmp_path):
    path = tmp_path / "prices.yaml"
    path.write_text("checked_utc: '2026-12-19'\nmodels: {}\n", encoding="utf-8")
    book = PriceBook(path)
    with pytest.raises(AccountingUnavailableError):
        book.reserve(
            kind="generate",
            model="unknown",
            payload={"messages": [], "max_completion_tokens": 500},
            safety_factor=1.2,
        )
