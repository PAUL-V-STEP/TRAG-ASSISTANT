"""LLM-переписывание зависимого вопроса (шаг [4])."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from assistant_api.normalization.schema import Entities, LEVELS
from assistant_api.settings import PROJECT_ROOT, get_settings

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "contextualize_ru.txt"
_PROMPT_FIELDS = ("state", "glossary_terms", "history", "question")
_PROMPT_FIELD_RE = re.compile(r"\{(" + "|".join(_PROMPT_FIELDS) + r")\}")


def render_contextualize_prompt(template: str, **kwargs: Any) -> str:
    """Подставляет поля промпта, не трогая JSON-пример со скобками."""
    missing = [name for name in _PROMPT_FIELDS if name not in kwargs]
    if missing:
        raise KeyError(f"нет полей промпта: {missing}")
    return _PROMPT_FIELD_RE.sub(lambda m: str(kwargs[m.group(1)]), template)


class ContextualizeResult:
    def __init__(
        self,
        data: dict,
        source: str = "llm",
        error: str | None = None,
        llm_result=None,
    ):
        self.data = data
        self.source = source
        self.error = error
        self.llm_result = llm_result


def contextualize(
    question: str,
    history: list[dict],
    state,
    glossary_terms: list[str],
    llm_client,
    settings=None,
    request_uuid: str | None = None,
    origin: str = "request",
) -> ContextualizeResult:
    settings = settings or get_settings()
    template = PROMPT_PATH.read_text(encoding="utf-8")
    hist = "\n".join(f"{t['role']}: {t['content']}" for t in history)
    prompt = render_contextualize_prompt(
        template,
        state=state.model_dump_json() if hasattr(state, "model_dump_json") else str(state),
        glossary_terms=", ".join(glossary_terms[:50]),
        history=hist or "(пусто)",
        question=question,
    )
    result = llm_client.chat(
        messages=[{"role": "user", "content": prompt}],
        kind="normalize",
        temperature=0,
        response_format={"type": "json_object"},
        request_uuid=request_uuid,
        origin=origin,
    )
    try:
        data = json.loads(result.content or "{}")
    except (TypeError, json.JSONDecodeError) as exc:
        return ContextualizeResult({}, "fallback", "invalid_json", result)
    if data.get("maintenance_level") == "ТО-2" or (
        isinstance(data.get("entities"), dict)
        and data["entities"].get("maintenance_level") == "ТО-2"
    ):
        if isinstance(data.get("entities"), dict):
            data["entities"]["maintenance_level"] = None
    return ContextualizeResult(data, "llm", llm_result=result)
