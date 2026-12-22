"""Самостоятельность standalone и детерминированный fallback без LLM."""

from __future__ import annotations

import re

from assistant_api.normalization.canonicalizer import canonicalize
from assistant_api.normalization.history_gate import needs_history
from assistant_api.normalization.intent_rules import detect_intent
from assistant_api.normalization.schema import Entities


_LEVEL_RE = re.compile(r"(?<![\w-])(ЕО|ТО-1|СО)(?![\w-])")
_ORDER_RE = re.compile(r"\bпоряд(?:ок|к)|\bпоследовательност", re.I)
_DURATION_RE = re.compile(r"сколько\s+(?:времени|минут|часов)|как\s+долго|не\s+меньше\s+скольки", re.I)


def standalone_is_self_contained(text: str, history: list[dict], settings=None) -> bool:
    """Зависимый вопрос после переписывания не должен повторно требовать историю."""
    if not history:
        return True
    dependent, _ = needs_history(text, history, settings)
    return not dependent


def _history_entities(history: list[dict], state, settings) -> Entities:
    """Берёт slots последнего пользовательского вопроса, затем DialogState."""
    for turn in reversed(history):
        if turn.get("role") != "user":
            continue
        ent = canonicalize(turn.get("content", ""), settings=settings)["entities"]
        if any((ent.node, ent.maintenance_level, ent.operation, ent.part, ent.parameter)):
            break
    else:
        ent = Entities()
    return Entities(
        node=ent.node or state.node,
        maintenance_level=ent.maintenance_level or state.maintenance_level,
        operation=ent.operation or state.operation,
        part=ent.part or state.part,
        parameter=ent.parameter,
        condition=ent.condition,
        period=ent.period,
        numbers=list(ent.numbers),
    )


def _combined_entities(current: Entities, historical: Entities) -> Entities:
    return Entities(
        node=current.node or historical.node,
        maintenance_level=current.maintenance_level or historical.maintenance_level,
        operation=current.operation or historical.operation,
        part=current.part or historical.part,
        parameter=current.parameter or historical.parameter,
        condition=current.condition or historical.condition,
        period=current.period or historical.period,
        numbers=list(current.numbers),
    )


def _clarification(question: str) -> dict:
    return {
        "standalone": question,
        "needs_clarification": True,
        "clarification_question": question,
    }


def fallback_contextualize(question: str, history: list[dict], state, settings=None) -> dict:
    """Восстанавливает тему из slots, не возвращая зависимый исходный текст."""
    settings = settings or None
    current = canonicalize(question, settings=settings)["entities"]
    historical = _history_entities(history, state, settings)
    if not current.parameter and detect_intent(question)[0] == "procedure":
        # Вопрос о порядке работ не наследует параметр прошлого вопроса.
        historical.parameter = None
    ent = _combined_entities(current, historical)
    historical_text = " ".join(t.get("content", "") for t in history)
    if not ent.condition and re.search(r"отрицательн\w*\s+температур|мороз|зим", historical_text, re.I):
        ent.condition = "зима"

    recent_text = " ".join(t.get("content", "") for t in history[-2:])
    levels = set(_LEVEL_RE.findall(recent_text))
    if not ent.maintenance_level and len(levels) > 1:
        ordered = [x for x in ("ЕО", "ТО-1", "СО") if x in levels]
        return _clarification(
            "Уточните, для какого вида обслуживания: " + ", ".join(ordered) + "?"
        )

    condition = f" при условии «{ent.condition}»" if ent.condition else ""
    operation = ent.operation
    level = ent.maintenance_level

    if _DURATION_RE.search(question):
        if operation:
            if re.search(r"не\s+меньше|миним", question, re.I):
                topic = operation
                if ent.node and ent.node not in topic:
                    node_name = "гидросистемы" if ent.node == "гидросистема" else ent.node
                    topic = f"{topic} {node_name}"
                duration_condition = " зимой" if ent.condition == "зима" else ""
                text = f"Каково минимальное время операции «{topic}»{duration_condition}?"
            else:
                text = f"Сколько времени требуется для операции «{operation}»?"
            return {"standalone": text, "needs_clarification": False, "clarification_question": None}
        if level:
            return {
                "standalone": f"Сколько времени занимает {level}?",
                "needs_clarification": False,
                "clarification_question": None,
            }

    parameter = ent.parameter
    if parameter:
        if level:
            topic = level
        elif operation:
            topic = f"операции «{operation}»"
        elif ent.node:
            topic = f"узла «{ent.node}»"
        else:
            topic = ""
        if not topic:
            return _clarification("Уточните, к какому объекту относится вопрос.")
        if parameter == "трудоемкость":
            text = f"Какова трудоемкость {topic}{condition}?"
        elif parameter == "периодичность":
            text = f"Какова периодичность {topic}{condition}?"
        else:
            text = f"Каково значение параметра «{parameter}» для {topic}{condition}?"
        return {"standalone": text, "needs_clarification": False, "clarification_question": None}

    if operation:
        if _ORDER_RE.search(question):
            text = f"В каком порядке выполняется {operation}?"
        else:
            text = f"Как выполняется {operation}?"
        return {"standalone": text, "needs_clarification": False, "clarification_question": None}

    if level:
        return {
            "standalone": f"Что нужно делать при {level}?",
            "needs_clarification": False,
            "clarification_question": None,
        }
    if ent.node:
        return {
            "standalone": f"Что нужно проверить в узле «{ent.node}»?",
            "needs_clarification": False,
            "clarification_question": None,
        }
    return _clarification("Уточните, о каком объекте идёт речь.")
