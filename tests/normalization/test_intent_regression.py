"""Тесты 185 и 208: намерение вопроса и защита от смены намерения."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import yaml

from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.intent_rules import detect_intent
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.normalization.topic_guard import TOPIC_GUARD_VERSION, intent_changed
from assistant_api.settings import load_settings

ROOT = Path(__file__).resolve().parents[2]


def test_185_intent_regression_and_markers():
    data = yaml.safe_load((ROOT / "tests/fixtures/slots_questions.yaml").read_text(encoding="utf-8"))
    records = data["questions"]
    questions_ok = 0
    matched = 0
    total = 0
    misses = []
    for item in records:
        texts = [item["question"], *(item.get("paraphrases") or [])]
        for index, text in enumerate(texts):
            total += 1
            got = detect_intent(text)[0]
            if got == item["intent"]:
                matched += 1
                if index == 0:
                    questions_ok += 1
            else:
                misses.append(f"{item['id']}: {text} -> {got}")
    assert questions_ok == 50, misses
    assert matched / total >= 0.95, misses
    markers = {
        "Какой промежуток времени между ТО?": "periodicity",
        "Какая наработка до обслуживания?": "periodicity",
        "Какой верхний предел давления?": "parameter_value",
        "Какое содержание работ ТО-1?": "procedure",
        "Что контролировать при осмотре?": "procedure",
        "Что делают при ТО-1?": "procedure",
        "Из чего состоит узел?": "other",
        "Какой уровень масла?": "parameter_value",
        "Какое давление в системе?": "parameter_value",
        "Какой момент затяжки?": "parameter_value",
    }
    for text, expected in markers.items():
        assert detect_intent(text)[0] == expected, text


class _PeriodicityClient:
    def chat(self, **kwargs):
        return SimpleNamespace(
            content=json.dumps(
                {
                    "standalone": "Как часто делают санитарную обработку фургона?",
                    "depends_on_history": True,
                    "topic_switch": False,
                    "needs_clarification": False,
                    "clarification_question": None,
                },
                ensure_ascii=False,
            )
        )


def test_208_intent_changed_rejects_periodicity_rewrite():
    assert TOPIC_GUARD_VERSION == "2"
    assert detect_intent("А в каком порядке её делать?")[0] == "procedure"
    assert intent_changed("А в каком порядке её делать?", "Как часто делают санитарную обработку фургона?")
    settings = load_settings()
    memory = DialogMemory(settings)
    memory.add_user("Как часто проводится санитарная обработка фургона?")
    memory.add_assistant("Рекомендуется два-три раза в неделю, при сильном загрязнении — ежедневно (п. 4.3.2).")
    nq = normalize_query("А в каком порядке её делать?", memory, _PeriodicityClient(), settings=settings)
    assert nq.fallback_reason == "intent_changed"
    assert nq.topic_guard == "intent_changed"
    assert detect_intent(nq.standalone)[0] != "periodicity"

    class OtherClient:
        def chat(self, **kwargs):
            return SimpleNamespace(
                content=json.dumps(
                    {
                        "standalone": "Как часто проводится ТО-1?",
                        "depends_on_history": True,
                        "topic_switch": False,
                        "needs_clarification": False,
                        "clarification_question": None,
                    },
                    ensure_ascii=False,
                )
            )

    assert detect_intent("Сколько всего видов ТО у автолифта?")[0] == "other"
    memory = DialogMemory(settings)
    memory.add_user("Как часто проводится ТО-1?")
    memory.add_assistant("ТО-1 проводится через 2 месяца.")
    other = normalize_query("Сколько всего видов ТО у автолифта?", memory, OtherClient(), settings=settings)
    assert other.fallback_reason != "intent_changed"
