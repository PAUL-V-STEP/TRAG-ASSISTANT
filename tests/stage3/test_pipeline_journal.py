from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import pytest

from assistant_api.llm_client import ProxyAPIClient
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import load_settings


class FakeRaw:
    def __init__(self, response):
        self.response = response
        self.status_code = 200
        self.headers = {}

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
        return FakeRaw(outcome)


class FakeStatusError(RuntimeError):
    def __init__(self, message, status_code):
        super().__init__(message)
        self.status_code = status_code


class FakePrices:
    def reserve(self, **kwargs):
        return 0.3

    def estimate_usage(self, **kwargs):
        return 0.05


def chat_response(content="Ответ"):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="stop")],
        usage=SimpleNamespace(
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
            cost_rub=0.1,
            completion_tokens_details=SimpleNamespace(reasoning_tokens=0),
        ),
    )


def embed_response():
    return SimpleNamespace(
        data=[SimpleNamespace(index=0, embedding=[0.1] * 1536)],
        usage=SimpleNamespace(prompt_tokens=2, total_tokens=2, cost_rub=0.01),
    )


class FakeVectorStore:
    def __init__(self):
        self.index_version = "idx-test"
        self.client = SimpleNamespace()
        self.llm = None
        self.searches = []

    def _create_embedding(self, text, kind="embed_retrieval", request_uuid=None, origin="request"):
        result = self.llm.embed(
            text,
            kind=kind,
            request_uuid=request_uuid,
            origin=origin,
        )
        return list(result.response.data[0].embedding)

    def search(self, query, top_k=3, request_uuid=None, origin="request"):
        self.searches.append((query, request_uuid, origin))
        self._create_embedding(query, request_uuid=request_uuid, origin=origin)
        return [{"id": "chunk-1", "chunk_id": "chunk-1", "text": "Фрагмент", "distance": 0.1, "similarity": 0.9}]

    def get_collection_stats(self):
        return {"index_version": self.index_version}


def build_pipeline(monkeypatch, tmp_path, chat, embeddings, **overrides):
    store = FakeVectorStore()

    class FakeManager:
        def __init__(self, settings, llm_client, registry):
            store.llm = llm_client

        def open_ready(self, kb_version):
            return store

    monkeypatch.setattr("assistant_api.rag_pipeline.IndexManager", FakeManager)
    monkeypatch.setattr("assistant_api.accounting.PriceBook", lambda: FakePrices())
    source = tmp_path / "manual.txt"
    source.write_text("Локальное руководство для теста без сети. " + "x" * 60, encoding="utf-8")
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "DATA_FILE": str(source),
            "PROXYAPI_API_KEY": "sk-test-secret",
            "NORMALIZATION_ENABLED": False,
            "SEMANTIC_CACHE_ENABLED": False,
            **overrides,
        }
    )
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=chat), embeddings=embeddings)
    client = ProxyAPIClient(settings, sdk_client=sdk, price_book=FakePrices(), sleep=lambda _: None)
    pipeline = RAGPipeline(settings=settings, llm_client=client)
    return pipeline, store


def test_success_is_fully_journaled_and_second_answer_uses_cache(monkeypatch, tmp_path):
    chat = FakeEndpoint(chat_response())
    embeddings = FakeEndpoint(embed_response())
    pipeline, store = build_pipeline(monkeypatch, tmp_path, chat, embeddings)
    first = pipeline.query("Самостоятельный вопрос")
    assert first["status"] == "ok"
    assert first["request_log_finalized"] is True
    request_uuid = first["request_uuid"]

    second = pipeline.query("Самостоятельный вопрос")
    assert second["status"] == "ok"
    assert second["answer_source"] == "cache_exact"
    assert second["cache_ref_request_uuid"] == request_uuid
    assert len(chat.calls) == 1
    assert len(embeddings.calls) == 1
    assert len(store.searches) == 1

    with sqlite3.connect(pipeline.request_log.db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM requests ORDER BY id").fetchall()
        assert [row["status"] for row in rows] == ["ok", "ok"]
        assert rows[0]["request_uuid"] == request_uuid
        assert rows[0]["cost_rub"] == 0.11
        assert rows[1]["answer_source"] == "cache_exact"
        assert conn.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM retrieved_chunks").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM spend_ledger").fetchone()[0] == 2
        assert conn.execute("SELECT budget_rub FROM spend_daily").fetchone()[0] == 0.11
    lines = pipeline.settings.resolve_path("PIPELINE_LOG_FILE").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert {json.loads(line)["request_uuid"] for line in lines} == {first["request_uuid"], second["request_uuid"]}


def test_budget_denial_precedes_qa_cache_and_paid_api(monkeypatch, tmp_path):
    chat = FakeEndpoint(chat_response())
    embeddings = FakeEndpoint(embed_response())
    pipeline, store = build_pipeline(
        monkeypatch,
        tmp_path,
        chat,
        embeddings,
        BUDGET_DAILY_RUB=0.2,
    )
    pipeline.cache.set = lambda *args, **kwargs: pytest.fail("cache write forbidden")
    pipeline.cache.get = lambda *args, **kwargs: pytest.fail("cache lookup forbidden")
    result = pipeline.query("Вопрос")
    assert result["status"] == "budget_limit"
    assert result["error_code"] == "TRAG-101"
    assert result["answer"].endswith(f"Номер обращения: {result['request_uuid'][:8]}.")
    assert chat.calls == []
    assert embeddings.calls == []
    assert store.searches == []
    with sqlite3.connect(pipeline.request_log.db_path) as conn:
        assert conn.execute("SELECT status, error_code FROM requests").fetchone() == ("budget_limit", "TRAG-101")


def test_402_has_no_fallback_and_block_survives_restart(monkeypatch, tmp_path):
    chat = FakeEndpoint(chat_response())
    embeddings = FakeEndpoint(FakeStatusError("Insufficient funds", 402))
    pipeline, store = build_pipeline(monkeypatch, tmp_path, chat, embeddings)
    first = pipeline.query("Вопрос")
    assert first["status"] == "payment_required"
    assert first["payment_reason"] == "insufficient_funds"
    assert first["error_code"] == "TRAG-201"
    assert chat.calls == []
    assert pipeline.cache.count() == 0
    assert len(store.searches) == 1

    second = pipeline.query("Другой вопрос")
    assert second["error_code"] == "TRAG-201"
    assert len(store.searches) == 1
    assert len(embeddings.calls) == 1
    # Нового платного вызова после общего запрета не было.
    assert len(embeddings.outcomes) == 0

    restarted_log = pipeline.request_log.__class__(pipeline.settings)
    restarted_log.recover(pipeline.index_registry)
    third = pipeline.query("Третий вопрос")
    assert third["error_code"] == "TRAG-201"
    assert len(chat.calls) == 0


def test_provider_500_after_retries_returns_302_and_is_not_cached(monkeypatch, tmp_path):
    chat = FakeEndpoint(chat_response())
    embeddings = FakeEndpoint(
        FakeStatusError("temporary", 500),
        FakeStatusError("temporary", 500),
    )
    pipeline, _ = build_pipeline(
        monkeypatch,
        tmp_path,
        chat,
        embeddings,
        LLM_RETRIES=1,
    )
    result = pipeline.query("Вопрос")
    assert result["status"] == "provider_unavailable"
    assert result["error_code"] == "TRAG-302"
    assert len(embeddings.calls) == 2
    assert chat.calls == []
    assert pipeline.cache.count() == 0
    with sqlite3.connect(pipeline.request_log.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM spend_ledger WHERE cost_source='unknown' AND budget_amount_rub=reserved_rub").fetchone()[0] == 2


def test_mandatory_journal_failure_blocks_all_paid_calls(monkeypatch, tmp_path):
    chat = FakeEndpoint(chat_response())
    embeddings = FakeEndpoint(embed_response())
    pipeline, store = build_pipeline(monkeypatch, tmp_path, chat, embeddings)
    monkeypatch.setattr(
        pipeline.request_log,
        "create_request",
        lambda *args: (_ for _ in ()).throw(sqlite3.OperationalError("read only")),
    )
    result = pipeline.query("Вопрос")
    assert result["error_code"] == "TRAG-401"
    assert result["request_log_finalized"] is False
    assert chat.calls == []
    assert embeddings.calls == []
    assert store.searches == []


def test_finalize_failure_retries_once_blocks_answer_and_removes_new_cache(monkeypatch, tmp_path):
    chat = FakeEndpoint(chat_response())
    embeddings = FakeEndpoint(embed_response())
    pipeline, _ = build_pipeline(monkeypatch, tmp_path, chat, embeddings)
    calls = []

    def fail_finalize(*args):
        calls.append(args)
        raise sqlite3.OperationalError("finalize unavailable")

    monkeypatch.setattr(pipeline.request_log, "finalize", fail_finalize)
    result = pipeline.query("Вопрос")
    assert result["error_code"] == "TRAG-401"
    assert result["status"] == "error"
    assert result["request_log_finalized"] is False
    assert len(calls) == 2
    assert pipeline.cache.count() == 0
    with sqlite3.connect(pipeline.request_log.db_path) as conn:
        assert conn.execute("SELECT status FROM requests").fetchone()[0] == "in_progress"
        incident = conn.execute("SELECT kind, request_uuid FROM incidents").fetchone()
        assert incident == ("finalize_failed", result["request_uuid"])


def test_trace_and_jsonl_mask_secrets(monkeypatch, tmp_path):
    chat = FakeEndpoint(chat_response())
    embeddings = FakeEndpoint(embed_response())
    pipeline, _ = build_pipeline(
        monkeypatch,
        tmp_path,
        chat,
        embeddings,
        TRACE_MODE="full",
        TRACE_OUTPUT="file",
    )
    result = pipeline.query("Вопрос со значением sk-test-secret")
    assert result["status"] == "ok"
    trace_text = pipeline.settings.resolve_path("TRACE_FILE").read_text(encoding="utf-8")
    pipeline_text = pipeline.settings.resolve_path("PIPELINE_LOG_FILE").read_text(encoding="utf-8")
    assert "sk-test-secret" not in trace_text
    assert "sk-test-secret" not in pipeline_text
    assert result["request_uuid"] in trace_text
