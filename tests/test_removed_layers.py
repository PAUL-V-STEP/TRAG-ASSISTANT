"""ТЗ 1.6.0: в рабочем коде нет слоя Q-A и реестра норм; ответ только из кеша или RAG."""

import re
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "baseline"))
from test_baseline_160 import make_pipeline

from assistant_api.settings import PROJECT_ROOT, SPECS

QUESTION = "Как часто проводится ТО-1?"


def test_code_has_no_removed_layers():
    pattern = re.compile(r"qa_layer|assistant_api[./]norms|QARuntime|qa_confirm_ru|\bqa_tool\b")
    for folder in ("assistant_api", "scripts"):
        for path in (PROJECT_ROOT / folder).rglob("*.py"):
            assert not pattern.search(path.read_text(encoding="utf-8")), path
    assert not (PROJECT_ROOT / "assistant_api/qa_layer").exists()
    assert not (PROJECT_ROOT / "assistant_api/norms").exists()
    assert not [spec.name for spec in SPECS if spec.name.startswith(("QA_", "NORMS_"))]


def test_answer_goes_through_cache_or_rag_without_extra_calls(tmp_path, monkeypatch):
    pipeline = make_pipeline(tmp_path, monkeypatch)
    llm = pipeline.llm_client
    llm.kinds.clear()
    first = pipeline.query(QUESTION)
    assert set(llm.kinds) <= {"normalize", "embed_cache", "embed_retrieval", "generate"}
    assert llm.kinds.count("generate") == 1
    llm.kinds.clear()
    second = pipeline.query(QUESTION)
    assert llm.kinds == []
    assert second["from_cache"] and second["answer"] == first["answer"]
    assert not [key for key in {**first, **second} if key.startswith("qa_")]
    with sqlite3.connect(pipeline.settings.resolve_path("REQUEST_LOG_DB")) as conn:
        rows = conn.execute("SELECT answer_source, qa_id FROM requests ORDER BY id").fetchall()
        assert rows == [("rag", None), ("cache_exact", None)]
        assert conn.execute("SELECT COUNT(*) FROM qa_candidates").fetchone()[0] == 0


@pytest.mark.parametrize("allowed", [False, True])
def test_failed_rewrite_of_dependent_question_is_not_cached(tmp_path, monkeypatch, allowed):
    pipeline = make_pipeline(tmp_path, monkeypatch, CACHE_STORE_FALLBACK=allowed)
    stored = []
    original = pipeline.cache.set
    monkeypatch.setattr(pipeline.cache, "set", lambda query, *args, **kw: (stored.append(query), original(query, *args, **kw)))
    pipeline.query(QUESTION)
    result = pipeline.query("А сколько это занимает времени?")
    nq = result["normalized"]
    assert nq.rewrite_source == "fallback" and nq.depends_on_history
    if not result.get("clarification"):
        assert len(stored) == (2 if allowed else 1)
