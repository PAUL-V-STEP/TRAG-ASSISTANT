from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from assistant_api.llm_client import LLMError, ProxyAPIClient
from assistant_api.settings import ConfigError, load_settings


@pytest.fixture(autouse=True)
def fake_tiktoken_without_network(monkeypatch):
    class Encoding:
        def encode(self, text):
            return list(text.encode("utf-8"))

    monkeypatch.setattr(
        "assistant_api.llm_client.tiktoken.encoding_for_model",
        lambda _: Encoding(),
    )


class FakeRawResponse:
    def __init__(self, response, status_code=200, headers=None):
        self.response = response
        self.status_code = status_code
        self.headers = headers or {}

    def parse(self):
        return self.response


class FakeEndpoint:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []
        self.with_raw_response = self

    def create(self, **payload):
        self.calls.append(payload)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, FakeRawResponse):
            return outcome
        return FakeRawResponse(outcome)


class FakeStatusError(RuntimeError):
    def __init__(self, message, status_code):
        super().__init__(message)
        self.status_code = status_code


def chat_response(content="Ответ", finish_reason="stop", usage=None):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content),
                finish_reason=finish_reason,
            )
        ],
        usage=usage
        or SimpleNamespace(
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
            cost_rub=0.25,
            completion_tokens_details=SimpleNamespace(reasoning_tokens=0),
        ),
    )


def embedding_response(count, dimensions=3):
    return SimpleNamespace(
        data=[
            SimpleNamespace(index=index, embedding=[float(index)] * dimensions)
            for index in range(count)
        ],
        usage=SimpleNamespace(prompt_tokens=count, total_tokens=count),
    )


def client_for(endpoint, *, embeddings=None, overrides=None, sleeps=None, on_attempt=None):
    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=endpoint),
        embeddings=embeddings or FakeEndpoint(),
    )
    settings = load_settings(cli_overrides=overrides or {})
    return ProxyAPIClient(
        settings,
        sdk_client=fake,
        sleep=(sleeps.append if sleeps is not None else lambda _: None),
        on_attempt=on_attempt,
    )


def test_sdk_is_single_proxyapi_client_without_sdk_retries():
    settings = load_settings(cli_overrides={"PROXYAPI_API_KEY": "test-secret"})
    with patch("assistant_api.llm_client.OpenAI") as openai_cls:
        ProxyAPIClient(settings)
    openai_cls.assert_called_once_with(
        api_key="test-secret",
        base_url="https://api.proxyapi.ru/v1",
        timeout=60.0,
        max_retries=0,
    )


def test_missing_proxyapi_key_is_configuration_error():
    with pytest.raises(ConfigError, match="PROXYAPI_API_KEY"):
        ProxyAPIClient(load_settings())


def test_chat_uses_luna_none_and_completion_token_limit():
    endpoint = FakeEndpoint(chat_response())
    result = client_for(endpoint).chat([{"role": "user", "content": "Вопрос"}])
    payload = endpoint.calls[0]
    assert payload["model"] == "openai/gpt-6-luna"
    assert payload["reasoning_effort"] == "none"
    assert payload["max_completion_tokens"] == 500
    assert payload["temperature"] == 0.3
    assert "max_tokens" not in payload
    assert "top_p" not in payload
    assert "logprobs" not in payload
    assert result.content == "Ответ"
    attempt = result.attempts[0]
    assert attempt.cost_rub == 0.25
    assert attempt.cost_source == "actual"
    assert attempt.prompt_tokens == 10
    assert attempt.completion_tokens == 5
    assert attempt.reasoning_tokens == 0


def test_normalizer_uses_shared_client_and_its_token_limit():
    endpoint = FakeEndpoint(chat_response('{"standalone": "Вопрос"}'))
    client_for(endpoint).chat(
        [{"role": "user", "content": "Вопрос"}],
        kind="normalize",
        temperature=0,
        response_format={"type": "json_object"},
    )
    payload = endpoint.calls[0]
    assert payload["model"] == "openai/gpt-6-luna"
    assert payload["max_completion_tokens"] == 200
    assert payload["reasoning_effort"] == "none"
    assert payload["timeout"] == 6.0


def test_only_application_retries_500_with_one_second_pause():
    endpoint = FakeEndpoint(FakeStatusError("temporary", 500), chat_response())
    sleeps = []
    attempts = []
    result = client_for(endpoint, sleeps=sleeps, on_attempt=attempts.append)
    assert len(result.chat([{"role": "user", "content": "Вопрос"}]).attempts) == 2
    assert sleeps == [1.0]
    assert [item.attempt_no for item in attempts] == [1, 2]
    assert attempts[0].http_status == 500
    assert attempts[1].cost_rub == 0.25


def test_attempt_log_failure_stops_without_another_paid_call():
    endpoint = FakeEndpoint(chat_response())

    def fail_log(_):
        raise RuntimeError("journal unavailable")

    with pytest.raises(LLMError) as caught:
        client_for(endpoint, on_attempt=fail_log).chat(
            [{"role": "user", "content": "Вопрос"}]
        )
    assert caught.value.error_type == "AttemptLogError"
    assert len(endpoint.calls) == 1
    assert len(caught.value.attempts) == 1


def test_402_is_not_retried_and_is_classified_and_masked():
    endpoint = FakeEndpoint(
        FakeStatusError("Insufficient funds; key sk-testsecret", 402)
    )
    sleeps = []
    with pytest.raises(LLMError) as caught:
        client_for(endpoint, sleeps=sleeps).chat([{"role": "user", "content": "Вопрос"}])
    error = caught.value
    assert error.payment_reason == "insufficient_funds"
    assert error.error_code == "TRAG-201"
    assert len(endpoint.calls) == 1
    assert sleeps == []
    assert "sk-testsecret" not in str(error)


def test_unknown_402_uses_fail_closed_code():
    endpoint = FakeEndpoint(FakeStatusError("unrecognised provider response", 402))
    with pytest.raises(LLMError) as caught:
        client_for(endpoint).chat([{"role": "user", "content": "Вопрос"}])
    assert caught.value.payment_reason == "unknown"
    assert caught.value.error_code == "TRAG-203"


def test_timeout_uses_application_retries():
    endpoint = FakeEndpoint(TimeoutError("timeout"), TimeoutError("timeout"))
    sleeps = []
    with pytest.raises(LLMError) as caught:
        client_for(
            endpoint,
            overrides={"LLM_RETRIES": 1},
            sleeps=sleeps,
        ).chat([{"role": "user", "content": "Вопрос"}])
    assert caught.value.error_code == "TRAG-302"
    assert len(endpoint.calls) == 2
    assert sleeps == [1.0]


def test_empty_length_response_is_error_and_is_not_retried():
    endpoint = FakeEndpoint(chat_response(content="", finish_reason="length"))
    with pytest.raises(LLMError) as caught:
        client_for(endpoint).chat([{"role": "user", "content": "Вопрос"}])
    assert caught.value.error_type == "LengthLimit"
    assert len(endpoint.calls) == 1


def test_header_cost_is_actual_when_usage_cost_is_absent():
    response = chat_response(
        usage=SimpleNamespace(prompt_tokens=2, completion_tokens=1, total_tokens=3)
    )
    endpoint = FakeEndpoint(FakeRawResponse(response, headers={"x-cost-rub": "0.12345"}))
    result = client_for(endpoint).chat([{"role": "user", "content": "Вопрос"}])
    assert result.attempts[0].cost_rub == 0.1235
    assert result.attempts[0].cost_source == "actual"


def test_embeddings_do_not_pass_dimensions_and_separate_token_kind():
    endpoint = FakeEndpoint(embedding_response(2))
    result = client_for(FakeEndpoint(), embeddings=endpoint).embed(
        ["one", "two"], kind="embed_retrieval"
    )
    assert "dimensions" not in endpoint.calls[0]
    assert endpoint.calls[0]["model"] == "openai/text-embedding-3-small"
    attempt = result.attempts[0]
    assert attempt.kind == "embed_retrieval"
    assert attempt.embedding_tokens == 2
    assert attempt.prompt_tokens is None
    assert attempt.completion_tokens is None


def test_embedding_batches_respect_size_and_order():
    endpoints = [FakeEndpoint(embedding_response(2)) for _ in range(3)]
    # Отдельный endpoint с последовательными ответами: 2 + 2 + 1.
    endpoint = FakeEndpoint(
        embedding_response(2), embedding_response(2), embedding_response(1)
    )
    settings = {"EMBED_BATCH_SIZE": 2}
    result = client_for(
        FakeEndpoint(), embeddings=endpoint, overrides=settings
    ).embed_many(["a", "b", "c", "d", "e"])
    assert [len(call["input"]) for call in endpoint.calls] == [2, 2, 1]
    assert len(result.vectors) == 5
    assert len(result.attempts) == 3


def test_embedding_batches_respect_token_limit_without_network(monkeypatch):
    class FakeEncoding:
        def encode(self, text):
            return [0] * int(text)

    monkeypatch.setattr(
        "assistant_api.llm_client.tiktoken.encoding_for_model",
        lambda _: FakeEncoding(),
    )
    client = client_for(FakeEndpoint(), overrides={"EMBED_BATCH_SIZE": 100})
    batches = list(client.embedding_batches(["40000", "40000", "1"]))
    assert batches == [["40000"], ["40000", "1"]]


def test_out_of_order_embeddings_are_restored_by_index():
    response = embedding_response(2)
    response.data.reverse()
    endpoint = FakeEndpoint(response)
    result = client_for(FakeEndpoint(), embeddings=endpoint).embed(["a", "b"])
    assert [item.index for item in result.response.data] == [0, 1]


def test_invalid_embedding_indexes_are_rejected():
    response = embedding_response(2)
    response.data[1].index = 7
    endpoint = FakeEndpoint(response)
    with pytest.raises(LLMError) as caught:
        client_for(FakeEndpoint(), embeddings=endpoint).embed(["a", "b"])
    assert caught.value.error_type == "EmbeddingOrder"
