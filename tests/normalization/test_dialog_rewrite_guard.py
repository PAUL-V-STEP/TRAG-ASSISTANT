"""Диалоги: название изделия в rewrite и запасной путь dg3."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.normalization.text_clean import content_numbers
from assistant_api.normalization.topic_guard import topic_changed
from assistant_api.normalization.validator import validate_rewrite
from assistant_api.settings import get_settings

ROOT = Path(__file__).resolve().parents[2]
TESTS = yaml.safe_load((ROOT / "assistant_api/data/qa/qa_tests.yaml").read_text(encoding="utf-8"))
DIALOGS = {item["id"]: item for item in TESTS["tests"] if item["type"] == "dialog"}


class _Client:
    def __init__(self, standalone: str):
        self.standalone = standalone

    def chat(self, **kwargs):
        return SimpleNamespace(
            content=json.dumps(
                {
                    "standalone": self.standalone,
                    "depends_on_history": True,
                    "topic_switch": False,
                    "needs_clarification": False,
                    "clarification_question": None,
                },
                ensure_ascii=False,
            )
        )


def _run(dialog_id: str, standalone: str):
    settings = get_settings().with_overrides(
        {
            "INPUT_FIX_ENABLED": False,
            "NORMALIZATION_ENABLED": True,
            "CONTEXTUALIZATION_ENABLED": True,
            "CANONICALIZATION_ENABLED": True,
        }
    )
    case = DIALOGS[dialog_id]
    memory = DialogMemory(settings)
    for turn in case["history"]:
        (memory.add_user if turn["role"] == "user" else memory.add_assistant)(turn["content"])
    return normalize_query(case["question"], memory, _Client(standalone), settings=settings)


@pytest.mark.parametrize(
    ("dialog_id", "standalone"),
    [
        ("dg1", "Какова трудоемкость ТО-1 автолифта АЛ 3У-М6?"),
        ("dg2", "Как проверить гидрожидкость автолифта АЛ 3У-М6 на загрязнение?"),
        ("dg3", "В каком порядке проводить санитарную обработку фургона автолифта АЛ 3У-М6?"),
        ("dg6", "Какова трудоемкость ЕО автолифта АЛ 3У-М6 зимой?"),
    ],
)
def test_correct_rewrite_with_product_name_is_accepted(dialog_id, standalone):
    nq = _run(dialog_id, standalone)
    assert nq.rewrite_source == "llm"
    assert nq.fallback_reason is None
    assert nq.standalone == standalone
    assert not nq.needs_clarification


def test_dg3_fallback_keeps_order_question():
    nq = _run("dg3", "Как часто проводится санитарная обработка фургона?")
    assert nq.rewrite_source == "fallback"
    assert nq.fallback_reason == "intent_changed"
    assert nq.standalone == "В каком порядке выполняется санитарная обработка?"
    assert not nq.needs_clarification


def test_real_numbers_are_still_guarded():
    answer = ["Трудоемкость ЕО — 25 мин."]
    leak = "Какова трудоемкость ЕО автолифта АЛ 3У-М6 зимой, если обычно 25 мин?"
    assert validate_rewrite("А зимой?", leak, answer) == (False, "answer_leak_number")
    assert topic_changed("А зимой?", leak)
    assert validate_rewrite("Что делать через 6 ч?", "Что делать с АЛ 3У-М6?") == (False, "missing_number")
    assert topic_changed("Какова трудоемкость ТО-1?", "Какова трудоемкость ЕО?")
    assert topic_changed("Сколько длится техобслуживание № 1?", "Сколько длится техобслуживание № 2?")
    assert topic_changed("Сколько длится техобслуживание № 1?", "Сколько длится техобслуживание?")
    assert not topic_changed("Сколько длится техобслуживание № 1?", "Сколько длится ТО-1?")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("автолифт АЛ 3У-М6", []),
        ("автолифт АЛ-3У-М6 и АЛ3У-М6", []),
        ("ТО-1 через 250 ч", ["250"]),
        ("техническое обслуживание № 1", []),
        ("отверстие № 1", ["1"]),
        ("не более 0,5 %", ["0,5"]),
    ],
)
def test_content_numbers(text, expected):
    assert content_numbers(text) == expected
