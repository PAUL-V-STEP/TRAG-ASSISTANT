"""Подтверждение прямого ответа моделью (ТЗ 1.4.11, 5.8.1)."""

from __future__ import annotations

import json
from pathlib import Path

from assistant_api.normalization.intent_rules import INTENT_RULES_VERSION
from assistant_api.qa_layer.matcher import QADecision

PROMPT_DIR = Path(__file__).resolve().parents[1] / "prompts"


def effective_prompt_version(settings=None) -> str:
    if settings is None:
        from assistant_api.settings import get_settings

        settings = get_settings()
    if getattr(settings, "QA_CONFIRM_SHOW_MATCHED", False):
        version = int(getattr(settings, "QA_CONFIRM_MATCHED_PROMPT_VERSION", 2))
        if version < 2:
            raise RuntimeError("QA_CONFIRM_MATCHED_PROMPT_VERSION должен быть не меньше 2")
        return str(version)
    return "1"


def prompt_path(settings=None) -> Path:
    return PROMPT_DIR / f"qa_confirm_ru_v{effective_prompt_version(settings)}.txt"


def require_confirm_prompt(settings=None) -> Path:
    path = prompt_path(settings)
    if not path.is_file():
        raise RuntimeError(f"нет файла промпта qa_confirm: {path.name}")
    return path


QA_CONFIRM_PROMPT_VERSION = "1"
SCOPES = {"exact", "broader", "narrower", "other"}
INTENTS = {"procedure", "parameter_value", "periodicity", "safety", "parts", "fault_diagnosis", "other"}


def load_confirm_prompt(settings=None) -> str:
    return require_confirm_prompt(settings).read_text(encoding="utf-8")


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
    band_max: float | None = None,
) -> QADecision:
    winner = decision.record or {}
    winner_id = winner.get("id") or decision.qa_id
    decision.confirm_qa_id = None if reply is None else reply.get("qa_id")
    decision.confirm_scope = None if reply is None else reply.get("scope")
    decision.confirm_intent = None if reply is None else reply.get("intent")
    wide = decision.direct_band == "wide"
    # Без подтверждения моделью мягкая запись не используется, как и запись широкой полосы.
    strict = wide or bool(getattr(decision, "slot_soft", None))
    limit = band_max if band_max is not None else hybrid_max
    if reply is None:
        decision.decision = "none" if strict else "hybrid"
        decision.reason = "confirm_unavailable"
        decision.qa_direct_basis = None
        if strict:
            decision.qa_id = None
            decision.record = None
        return decision

    chosen_id = reply["qa_id"]
    scope = reply["scope"]
    rules_intent = getattr(nq, "intent", "other")
    record_intent = winner.get("intent")
    intent_step_ok = rules_intent == record_intent or (
        rules_intent == "other" and reply["intent"] == record_intent
    )

    if chosen_id == "none" or scope == "other":
        # Отказ модели означает none при любом расстоянии (1.4.20).
        decision.decision = "none"
        decision.qa_id = None
        decision.record = None
        decision.reason = "confirm_reject"
        return decision

    chosen = records_by_id.get(chosen_id)
    if chosen is None:
        decision.decision = "none" if strict else "hybrid"
        decision.reason = "confirm_unavailable"
        if strict:
            decision.qa_id = None
            decision.record = None
        return decision

    if chosen_id == winner_id or _same_group(winner, chosen):
        direct_allowed = getattr(decision, "wide_direct_ok", True)
        if scope == "exact" and intent_step_ok and direct_allowed:
            decision.decision = "direct"
            decision.qa_id = winner_id
            decision.record = winner
            decision.reason = "confirmed_wide" if wide else "confirmed"
            decision.qa_direct_basis = "confirmed_wide" if wide else "confirmed"
            return decision
        if scope == "exact" and not direct_allowed:
            decision.decision = "hybrid"
            decision.qa_id = winner_id
            decision.record = winner
            decision.reason = getattr(decision, "wide_block_reason", None) or "slot_extra"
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
        switch_limit = limit if wide else hybrid_max
        if chosen_distance is not None and chosen_distance <= switch_limit:
            decision.decision = "hybrid"
            decision.qa_id = chosen_id
            decision.record = chosen
            decision.reason = "confirm_switch"
            return decision
        if strict:
            decision.decision = "none"
            decision.qa_id = None
            decision.record = None
            decision.reason = "confirm_other"
            return decision
        decision.decision = "hybrid"
        decision.qa_id = winner_id
        decision.record = winner
        decision.reason = "confirm_other"
        return decision

    if strict:
        decision.decision = "none"
        decision.qa_id = None
        decision.record = None
        decision.reason = "confirm_other"
        return decision
    decision.decision = "hybrid"
    decision.qa_id = winner_id
    decision.record = winner
    decision.reason = "confirm_other"
    return decision


def _item_in_band(chosen: dict | None, item_distance: dict[str, float], band_max: float) -> bool:
    """Запись, названная моделью, допустима как hybrid: проверена, и её пункт в границе полосы."""
    if not chosen or chosen.get("_verified_state") != "verified":
        return False
    distance = item_distance.get(chosen["id"])
    return distance is not None and distance <= band_max


def _set(decision: QADecision, reason: str, record: dict | None = None) -> QADecision:
    decision.decision = "hybrid" if record else "none"
    decision.qa_id = record["id"] if record else None
    decision.record = record
    decision.reason = reason
    decision.qa_direct_basis = None
    return decision


def apply_item_confirm(
    decision: QADecision,
    reply: dict | None,
    records_by_id: dict[str, dict],
    item_distance: dict[str, float],
    band_max: float,
) -> QADecision:
    """Исходы второго шага (5.8.1 п. 10.4). direct здесь невозможен."""
    decision.needs_confirm = False
    decision.confirm_qa_id = None if reply is None else reply["qa_id"]
    decision.confirm_scope = None if reply is None else reply["scope"]
    decision.confirm_intent = None if reply is None else reply["intent"]
    if reply is None:
        return _set(decision, "confirm_unavailable")
    if reply["qa_id"] == "none" or reply["scope"] == "other":
        return _set(decision, "confirm_reject")
    winner = records_by_id[decision.candidates[0]["qa_id"]]
    chosen = records_by_id.get(reply["qa_id"])
    if chosen is None:
        return _set(decision, "confirm_unavailable")
    if _same_group(winner, chosen):
        return _set(decision, "confirm_item", winner)
    if _item_in_band(chosen, item_distance, band_max):
        return _set(decision, "confirm_item_switch", chosen)
    return _set(decision, "confirm_other")


def switch_by_item(
    decision: QADecision,
    records_by_id: dict[str, dict],
    item_distance: dict[str, float],
    band_max: float,
) -> QADecision:
    """5.8.1 п. 10.5: первый шаг дал none/confirm_other, но пункт выбранной записи в полосе."""
    chosen = records_by_id.get(decision.confirm_qa_id)
    if _item_in_band(chosen, item_distance, band_max):
        return _set(decision, "confirm_item_switch", chosen)
    return decision


def confirm_messages(nq, candidates: list[dict], records_by_id: dict[str, dict], answer_limit: int, settings=None) -> list[dict]:
    lines = [
        f"Исходный вопрос: {nq.raw}",
        f"Standalone: {nq.standalone}",
        "Кандидаты:",
    ]
    show = bool(getattr(settings, "QA_CONFIRM_SHOW_MATCHED", False)) if settings is not None else False
    matched_limit = int(getattr(settings, "QA_CONFIRM_MATCHED_MAX_CHARS", 300)) if settings is not None else 300
    for item in candidates:
        record = records_by_id.get(item["qa_id"]) or {}
        answer = str(record.get("answer") or "")[:answer_limit]
        lines.append(f"- {item['qa_id']}: {record.get('question') or ''}")
        if show and item.get("matched_kind") == "paraphrase" and item.get("matched_text"):
            lines.append(f"  Найдено по: {str(item['matched_text'])[:matched_limit]}")
        lines.append(f"  Ответ: {answer}")
    return [
        {"role": "system", "content": load_confirm_prompt(settings)},
        {"role": "user", "content": "\n".join(lines)},
    ]


# Версия правил intent входит в подпись кеша вместе с версией промпта.
_ = INTENT_RULES_VERSION
