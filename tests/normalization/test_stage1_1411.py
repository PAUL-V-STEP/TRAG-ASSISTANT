"""Тесты 175–179 ТЗ 1.4.11: изоляция памяти, history-gate и защита темы."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from assistant_api.context import RequestContext
from assistant_api.llm_client import ProxyAPIClient
from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.history_gate import _has_subject_term, needs_history
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.normalization.topic_guard import topic_changed
from assistant_api.qa_layer.holdout import evaluate_holdout, load_holdout, write_holdout_report
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import PROJECT_ROOT, load_settings

HISTORY = [{"role": "user", "content": "Как часто проводится ТО-1?"}]
COMPLETE_WITHOUT_GLOSSARY = (
    "Какой порядок действий при плановой проверке перед началом смены на линии?"
)


class TopicSwapClient:
    def chat(self, **kwargs):
        return SimpleNamespace(
            content=json.dumps(
                {
                    "standalone": "Какая периодичность ТО-1 через 250 часов?",
                    "depends_on_history": True,
                    "topic_switch": True,
                    "needs_clarification": False,
                    "clarification_question": None,
                },
                ensure_ascii=False,
            )
        )


class LeakClient:
    def chat(self, **kwargs):
        return SimpleNamespace(
            content=json.dumps(
                {
                    "standalone": "Какова длительность обслуживания, если в ответе было 250?",
                    "depends_on_history": True,
                    "topic_switch": False,
                    "needs_clarification": False,
                    "clarification_question": None,
                },
                ensure_ascii=False,
            )
        )


def _settings(**overrides):
    values = {
        "INPUT_FIX_ENABLED": False,
        "NORMALIZATION_ENABLED": True,
        "CONTEXTUALIZATION_ENABLED": True,
        "CANONICALIZATION_ENABLED": True,
    }
    values.update(overrides)
    return load_settings(cli_overrides=values)


def _normalize(question, history_pairs, client=None):
    settings = _settings()
    memory = DialogMemory(settings)
    for role, content in history_pairs:
        if role == "user":
            memory.add_user(content)
        else:
            memory.add_assistant(content)
    return normalize_query(question, memory, client, settings=settings)


def test_176_complete_question_without_glossary_is_independent():
    settings = _settings()
    assert not _has_subject_term(COMPLETE_WITHOUT_GLOSSARY, settings)
    dependent, rule = needs_history(COMPLETE_WITHOUT_GLOSSARY, HISTORY, settings)
    assert dependent is False
    assert rule == 5
    assert needs_history("А для второго?", HISTORY, settings)[0] is True
    assert needs_history("Сколько по времени?", HISTORY, settings)[0] is True
    listed, listed_rule = needs_history(
        "Перечислите виды технического обслуживания автолифта.",
        HISTORY,
        settings,
    )
    assert listed is False
    assert listed_rule == 5


def test_177_fallback_keeps_original_slots():
    nq = _normalize(
        "Какая длительность ежедневного обслуживания ЕО?",
        [
            ("user", "Как часто проводится ТО-1?"),
            ("assistant", "ТО-1 проводится через 2 месяца."),
        ],
        TopicSwapClient(),
    )
    assert nq.rewrite_source == "raw"
    assert "ЕО" in nq.standalone
    assert "ТО-1" not in nq.standalone
    assert not topic_changed("Какая длительность ежедневного обслуживания ЕО?", nq.standalone)
    assert nq.depends_on_history is False

    dependent = _normalize(
        "А какая длительность ЕО?",
        [
            ("user", "Как часто проводится ТО-1?"),
            ("assistant", "ТО-1 проводится через 2 месяца."),
        ],
        TopicSwapClient(),
    )
    assert "ЕО" in dependent.standalone
    assert "ТО-1" not in dependent.standalone
    assert not topic_changed("А какая длительность ЕО?", dependent.standalone, fallback=True)


def test_178_answer_leak_keeps_independent_question():
    question = "Какая длительность обычного ежедневного обслуживания без зимней поправки?"
    nq = _normalize(
        question,
        [
            ("user", "Какая периодичность ТО-1?"),
            ("assistant", "ТО-1 выполняется через 250 часов."),
        ],
        LeakClient(),
    )
    assert nq.standalone == question
    assert nq.rewrite_source == "raw"
    assert nq.depends_on_history is False

    dependent = _normalize(
        "А сколько это занимает?",
        [
            ("user", "Какие виды ТО предусмотрены?"),
            ("assistant", "ЕО, ТО-1 и СО. Норма 250 часов."),
        ],
        LeakClient(),
    )
    assert dependent.needs_clarification is True
    assert dependent.depends_on_history is True


def test_179_h1_topic_swaps_stay_on_original_slots():
    cases = {row["id"]: row["question"] for row in load_holdout(PROJECT_ROOT / "assistant_api/data/qa/qa_holdout.yaml")}
    changed = 0
    for case_id in ("h005", "h009", "h021", "h034", "h035", "h040"):
        question = cases[case_id]
        nq = _normalize(
            question,
            [
                ("user", "Какая периодичность ТО-1?"),
                ("assistant", "ТО-1 выполняется через 250 часов или 2 месяца."),
            ],
            TopicSwapClient(),
        )
        if topic_changed(question, nq.standalone):
            changed += 1
        assert nq.standalone == question
    assert changed == 0


class _FakeRaw:
    def __init__(self, response):
        self.response = response
        self.status_code = 200
        self.headers = {}

    def parse(self):
        return self.response


class _FakeEndpoint:
    def __init__(self, factory):
        self.factory = factory
        self.calls = []
        self.with_raw_response = self

    def create(self, **payload):
        self.calls.append(payload)
        return _FakeRaw(self.factory())


class _FakePrices:
    def reserve(self, **kwargs):
        return 0.3

    def estimate_usage(self, **kwargs):
        return 0.05


def _chat_response():
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Ответ"), finish_reason="stop")],
        usage=SimpleNamespace(
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
            cost_rub=0.1,
            completion_tokens_details=SimpleNamespace(reasoning_tokens=0),
        ),
    )


def _embed_response():
    return SimpleNamespace(
        data=[SimpleNamespace(index=0, embedding=[0.1] * 1536)],
        usage=SimpleNamespace(prompt_tokens=2, total_tokens=2, cost_rub=0.01),
    )


class _FakeVectorStore:
    def __init__(self):
        self.index_version = "idx-test"
        self.client = SimpleNamespace()
        self.llm = None

    def _create_embedding(self, text, kind="embed_retrieval", request_uuid=None, origin="request"):
        result = self.llm.embed(text, kind=kind, request_uuid=request_uuid, origin=origin)
        return list(result.response.data[0].embedding)

    def search(self, query, top_k=3, request_uuid=None, origin="request"):
        self._create_embedding(query, request_uuid=request_uuid, origin=origin)
        return [{"id": "chunk-1", "chunk_id": "chunk-1", "text": "Фрагмент", "distance": 0.1, "similarity": 0.9}]

    def get_collection_stats(self):
        return {"index_version": self.index_version}


def test_175_sessions_and_holdout_memory_are_isolated(monkeypatch, tmp_path):
    store = _FakeVectorStore()

    class FakeManager:
        def __init__(self, settings, llm_client, registry):
            store.llm = llm_client

        def open_ready(self, kb_version):
            return store

    monkeypatch.setattr("assistant_api.rag_pipeline.IndexManager", FakeManager)
    monkeypatch.setattr("assistant_api.accounting.PriceBook", lambda: _FakePrices())
    source = tmp_path / "manual.txt"
    source.write_text("Локальное руководство для теста без сети. " + "x" * 60, encoding="utf-8")
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "DATA_FILE": str(source),
            "PROXYAPI_API_KEY": "sk-test-secret",
            "NORMALIZATION_ENABLED": True,
            "CONTEXTUALIZATION_ENABLED": False,
            "SEMANTIC_CACHE_ENABLED": False,
            "QA_LAYER_ENABLED": False,
        }
    )
    chat = _FakeEndpoint(_chat_response)
    embeddings = _FakeEndpoint(_embed_response)
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=chat), embeddings=embeddings)
    client = ProxyAPIClient(settings, sdk_client=sdk, price_book=_FakePrices(), sleep=lambda _: None)
    pipeline = RAGPipeline(settings=settings, llm_client=client)

    first = pipeline.query(
        "Какая длительность ежедневного обслуживания ЕО?",
        use_cache=False,
        source="eval",
        session_id="holdout:h005",
    )
    second_memory = DialogMemory(settings)
    second = pipeline.query(
        "Какие пределы температуры установлены для рабочей жидкости?",
        use_cache=False,
        context=RequestContext(
            request_no=2,
            session_id="holdout:h035",
            source="eval",
            memory=second_memory,
        ),
    )
    assert first["status"] == "ok"
    assert second["status"] == "ok"
    assert second["normalized"].depends_on_history is False
    assert second_memory.turns[0].content.startswith("Какие пределы")
    assert all("ежедневного" not in turn.content for turn in second_memory.turns)
    assert pipeline._session_memory["holdout:h005"].turns

    other = pipeline.query(
        "А для второго?",
        use_cache=False,
        source="eval",
        session_id="holdout:other",
    )
    assert other["normalized"].depends_on_history is False
    assert pipeline._session_memory["holdout:other"] is not pipeline._session_memory["holdout:h005"]

    cases = [
        {
            "id": f"h{index:03d}",
            "question": "вопрос",
            "expected_decision": "none",
            "expected_qa_id": None,
            "facts": [],
        }
        for index in range(1, 51)
    ]
    rows = [
        {"id": case["id"], "qa_decision": "none", "qa_id": None, "answer": "", "status": "ok"}
        for case in cases
    ]
    report = evaluate_holdout(cases, rows)
    assert report["memory_isolation"] == "per_item"
    report_path = tmp_path / "holdout.md"
    write_holdout_report(report, report_path, source="fixture")
    assert "memory_isolation=per_item" in report_path.read_text(encoding="utf-8")
