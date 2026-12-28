"""Т-04–Т-06, Т-07 ТЗ 1.6.0: нарезка, контекст и текст для модели не изменились.

Эталон снят на коммите a5cec1f, до удаления слоя Q-A, с выключенным Q-A.
Векторы искусственные, сеть и платные вызовы не используются.
Пересъёмка эталона (только на заведомо верном коде): python -m tests.baseline.test_baseline_160
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from assistant_api.indexing import kb_source_path
from assistant_api.kb import load_kb_text
from assistant_api.normalization.text_clean import tokenize
from assistant_api.section_chunking import chunk_canonical_sections
from assistant_api.settings import PROJECT_ROOT, load_settings

FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "baseline_160.json"
DIALOG = ["Какова трудоёмкость ЕО летом?", "А зимой?", "А сколько это занимает?"]
REWRITES = {"А зимой?": "Какова трудоёмкость ЕО зимой?"}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def vector(text: str) -> list[float]:
    """Мешок слов в 1536 измерениях: одинаков на любой ОС."""
    values = [0.0] * 1536
    for token in tokenize(text.lower()):
        values[int(hashlib.sha256(token[:5].encode("utf-8")).hexdigest(), 16) % 1536] += 1.0
    norm = math.sqrt(sum(value * value for value in values)) or 1.0
    return [value / norm for value in values]


class FakeLLM:
    def __init__(self, settings):
        self.settings = settings
        self._accounting = object()
        self.messages = []
        self.kinds = []

    def embedding_batches(self, texts):
        yield texts

    def embed(self, texts, **kwargs):
        rows = [texts] if isinstance(texts, str) else texts
        data = [SimpleNamespace(index=i, embedding=vector(text)) for i, text in enumerate(rows)]
        self.kinds.append(kwargs.get("kind"))
        return SimpleNamespace(response=SimpleNamespace(data=data), attempts=[])

    def chat(self, *, messages, kind, **kwargs):
        self.kinds.append(kind)
        self.messages.append({"kind": kind, "messages": messages})
        content = "Проверочный ответ."
        if kind == "normalize":
            standalone = next((new for old, new in REWRITES.items() if old in messages[-1]["content"]), None)
            content = json.dumps({"standalone": standalone}, ensure_ascii=False) if standalone else "{не json"
        return SimpleNamespace(content=content, attempts=[])


class FakePrices:
    def reserve(self, **kwargs):
        return 0.01

    def estimate_usage(self, **kwargs):
        return 0.01


def chunks() -> list[dict]:
    settings = load_settings()
    text, path, _ = load_kb_text(settings)
    return [
        {"id": c.chunk_id, "start": c.char_start, "end": c.char_end, "sha256": sha(c.text), "embedding_sha256": sha(c.embedding_text)}
        for c in chunk_canonical_sections(
            text,
            source_path=kb_source_path(path),
            chunk_size=settings.CHUNK_SIZE,
            overlap=settings.CHUNK_OVERLAP,
            heading_max_chars=settings.HEADING_MAX_CHARS,
            section_context_prefix=settings.SECTION_CONTEXT_PREFIX.strip(),
        )
    ]


def make_pipeline(data_dir: Path, monkeypatch, **overrides):
    from assistant_api.rag_pipeline import RAGPipeline

    monkeypatch.setattr("assistant_api.accounting.PriceBook", lambda: FakePrices())
    monkeypatch.setattr("assistant_api.index_manager._token_count", lambda _: 1)
    settings = load_settings(
        cli_overrides={"TRAG_DATA_DIR": str(data_dir), "PROXYAPI_API_KEY": "sk-test-secret", **overrides}
    )
    return RAGPipeline(settings=settings, llm_client=FakeLLM(settings), rebuild_index=True)


def requests(data_dir: Path, monkeypatch) -> list[dict]:
    pipeline = make_pipeline(data_dir, monkeypatch, EXACT_CACHE_ENABLED=False, SEMANTIC_CACHE_ENABLED=False)
    cases = yaml.safe_load((PROJECT_ROOT / "assistant_api/data/qa/ragas_cases.yaml").read_text(encoding="utf-8"))["cases"]
    items = [(f"case:{case['id']}", case["question"]) for case in cases] + [("dialog", text) for text in DIALOG]
    rows = []
    for session, question in items:
        pipeline.llm_client.messages.clear()
        result = pipeline.query(question, use_cache=False, session_id=session)
        rows.append(
            {
                "session": session,
                "question": question,
                "status": result["status"],
                "context": [doc["chunk_id"] for doc in result.get("context_docs") or []],
                "units": [[u["section_id"], u["mode"]] for u in result.get("context_units") or []],
                "standalone": result["normalized"].standalone,
                "messages_sha256": [
                    {"kind": m["kind"], "sha256": sha(json.dumps(m["messages"], ensure_ascii=False))}
                    for m in pipeline.llm_client.messages
                ],
            }
        )
    return rows


@pytest.fixture(scope="module")
def expected():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_07_kb_version_is_fixed(expected):
    assert load_kb_text(load_settings())[2] == expected["kb_version"] == "7f27c1309807"


def test_04_chunks_match_baseline(expected):
    actual = chunks()
    assert len(actual) == 71
    assert actual == expected["chunks"]


def test_05_06_context_and_model_messages_match_baseline(expected, tmp_path, monkeypatch):
    actual = requests(tmp_path, monkeypatch)
    assert len(actual) == len(expected["requests"]) == 53
    for got, want in zip(actual, expected["requests"]):
        assert got == want


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, pytest.MonkeyPatch.context() as patch:
        payload = {
            "commit": "a5cec1f",
            "kb_version": load_kb_text(load_settings())[2],
            "chunks": chunks(),
            "requests": requests(Path(tmp), patch),
        }
    FIXTURE.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
