"""Подтверждение прямого ответа моделью (ТЗ 1.4.11, 5.8.1)."""

from __future__ import annotations

import json
from pathlib import Path

from assistant_api.normalization.intent_rules import INTENT_RULES_VERSION
from assistant_api.qa_layer.matcher import QADecision

QA_CONFIRM_PROMPT_VERSION = "1"
PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "qa_confirm_ru.txt"
SCOPES = {"exact", "broader", "narrower", "other"}
INTENTS = {"procedure", "parameter_value", "periodicity", "safety", "parts", "fault_diagnosis", "other"}


def load_confirm_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def parse_confirm_reply(text: str, allowed_ids: set[str]) -> dict | None:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        raw = raw.split("\n", 1)[-1]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    qa_id = data.get("qa_id")
    scope = data.get("scope")
    intent = data.get("intent")
    if scope not in SCOPES or intent not in INTENTS:
        return None
    if qa_id != "none" and qa_id not in allowed_ids:
        return None
    return {"qa_id": qa_id, "scope": scope, "intent": intent}


def _same_group(winner: dict, other: dict) -> bool:
    left = winner.get("answer_group") or winner.get("id")
    right = other.get("answer_group") or other.get("id")
    return left == right


def apply_confirm(
    decision: QADecision,
    reply: dict | None,
    records_by_id: dict[str, dict],
    nq,
    hybrid_max: float = 0.25,
) -> QADecision:
    winner = decision.record or {}
    winner_id = winner.get("id") or decision.qa_id
    decision.confirm_qa_id = None if reply is None else reply.get("qa_id")
    decision.confirm_scope = None if reply is None else reply.get("scope")
    decision.confirm_intent = None if reply is None else reply.get("intent")
    if reply is None:
        decision.decision = "hybrid"
        decision.reason = "confirm_unavailable"
        decision.qa_direct_basis = None
        return decision

    chosen_id = reply["qa_id"]
    scope = reply["scope"]
    rules_intent = getattr(nq, "intent", "other")
    record_intent = winner.get("intent")
    intent_step_ok = rules_intent == record_intent or (
        rules_intent == "other" and reply["intent"] == record_intent
    )

    if chosen_id == "none" or scope == "other":
        decision.decision = "hybrid" if decision.d1 is not None and decision.d1 <= hybrid_max else "none"
        decision.reason = "confirm_reject"
        if decision.decision == "none":
            decision.qa_id = None
            decision.record = None
        return decision

    chosen = records_by_id.get(chosen_id)
    if chosen is None:
        decision.decision = "hybrid"
        decision.reason = "confirm_unavailable"
        return decision

    if chosen_id == winner_id or _same_group(winner, chosen):
        if scope == "exact" and intent_step_ok:
            decision.decision = "direct"
            decision.qa_id = winner_id
            decision.record = winner
            decision.reason = "confirmed"
            decision.qa_direct_basis = "confirmed"
            return decision
        if scope == "exact" and not intent_step_ok:
            decision.decision = "hybrid"
            decision.qa_id = winner_id
            decision.record = winner
            decision.reason = "confirm_intent"
            return decision
        decision.decision = "hybrid"
        decision.qa_id = winner_id
        decision.record = winner
        decision.reason = "confirm_scope"
        return decision

    if scope == "exact":
        chosen_distance = next(
            (item.get("d_eff") for item in decision.candidates if item.get("qa_id") == chosen_id),
            None,
        )
        if chosen_distance is not None and chosen_distance <= hybrid_max:
            decision.decision = "hybrid"
            decision.qa_id = chosen_id
            decision.record = chosen
            decision.reason = "confirm_switch"
            return decision
        decision.decision = "hybrid"
        decision.qa_id = winner_id
        decision.record = winner
        decision.reason = "confirm_other"
        return decision

    decision.decision = "hybrid"
    decision.qa_id = winner_id
    decision.record = winner
    decision.reason = "confirm_other"
    return decision


def confirm_messages(nq, candidates: list[dict], records_by_id: dict[str, dict], answer_limit: int) -> list[dict]:
    lines = [
        f"Исходный вопрос: {nq.raw}",
        f"Standalone: {nq.standalone}",
        "Кандидаты:",
    ]
    for item in candidates:
        record = records_by_id.get(item["qa_id"]) or {}
        answer = str(record.get("answer") or "")[:answer_limit]
        lines.append(f"- {item['qa_id']}: {record.get('question') or ''}")
        lines.append(f"  Ответ: {answer}")
    return [
        {"role": "system", "content": load_confirm_prompt()},
        {"role": "user", "content": "\n".join(lines)},
    ]


# Версия правил intent входит в подпись кеша вместе с версией промпта.
_ = INTENT_RULES_VERSION
