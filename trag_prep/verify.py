"""Проверка предложений модели. Неверная цитата отклоняется."""

from __future__ import annotations

import json
import re
from typing import Any

from trag_prep.rules import critical_forms, negation_counts, numbers_of

_WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z0-9]+")
_MORPH = None


_ARRAY_KEYS = ("titles", "subheadings", "edits", "conflicts", "entries", "groups", "pairs")


def parse_answer(raw: str) -> dict[str, Any]:
    data = json.loads(_strip_fence(raw))
    if not isinstance(data, dict):
        raise ValueError("ответ не объект")
    return data


def salvage_answer(raw: str) -> dict[str, Any] | None:
    text = _strip_fence(raw)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict):
        return data
    found: dict[str, list[dict[str, Any]]] = {}
    for key in _ARRAY_KEYS:
        marker = f'"{key}"'
        position = text.find(marker)
        if position < 0:
            continue
        objects = _complete_objects(text[position:])
        if objects:
            found[key] = objects
    return found or None


def _strip_fence(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text


def _complete_objects(fragment: str) -> list[dict[str, Any]]:
    objects: list[dict[str, Any]] = []
    start = fragment.find("{")
    while start >= 0:
        obj, end = _read_object(fragment, start)
        if obj is None:
            break
        objects.append(obj)
        start = fragment.find("{", end)
    return objects


def _read_object(text: str, start: int) -> tuple[dict[str, Any] | None, int]:
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                chunk = text[start:index + 1]
                try:
                    value = json.loads(chunk)
                except json.JSONDecodeError:
                    return None, index + 1
                if isinstance(value, dict):
                    return value, index + 1
                return None, index + 1
    return None, len(text)


def verify_answer(
    prompt_id: str,
    data: dict[str, Any],
    elements: list[dict[str, Any]],
    *,
    critical_words: list[str],
    generic_titles: list[str],
) -> dict[str, Any]:
    from trag_prep.prompts import canonical_prompt_id

    prompt_id = canonical_prompt_id(prompt_id)
    by_id = {str(row.get("id")): row for row in elements}
    by_number = {str(row.get("number")): row for row in elements if row.get("number")}
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    if prompt_id == "P1":
        for row in data.get("titles") or []:
            _keep(accepted, rejected, row, _check_title(row, by_number, generic_titles))
        for row in data.get("subheadings") or []:
            _keep(accepted, rejected, row, _check_quote(row.get("quote"), by_id.get(str(row.get("before_id") or ""))))
    elif prompt_id == "P5":
        for row in data.get("conflicts") or []:
            _keep(accepted, rejected, row, _check_conflict(row, by_id))
    elif prompt_id == "P2":
        for row in data.get("edits") or []:
            _keep(accepted, rejected, row, _check_edit(row, by_id, critical_words))
        for row in data.get("conflicts") or []:
            _keep(accepted, rejected, row, _check_conflict(row, by_id))
    elif prompt_id == "P3":
        for row in data.get("entries") or []:
            element = by_id.get(str(row.get("id") or ""))
            reason = _check_quote(row.get("quote"), element)
            canonical = str(row.get("canonical") or "")
            quote = str(row.get("quote") or "")
            paragraph = str((element or {}).get("text") or "")
            if not reason and not canonical:
                reason = "нет термина"
            if not reason and not (_term_found(canonical, paragraph) or _term_found(canonical, quote)):
                reason = "термин не найден в абзаце"
            if not reason and _action_phrase(canonical):
                reason = "указание к действию"
            if not reason:
                from trag_prep.glossary import normalize_glossary_row
                row = normalize_glossary_row(row)
            _keep(accepted, rejected, row, reason)
    elif prompt_id == "P6":
        for row in data.get("pairs") or []:
            left = str(row.get("left") or "").strip()
            right = str(row.get("right") or "").strip()
            reason = ""
            if not left or not right:
                reason = "нет пары"
            elif "same" not in row:
                reason = "нет ответа по паре"
            _keep(accepted, rejected, row, reason)
    elif prompt_id == "P7":
        from trag_prep.propose import load_prep_settings

        settings = load_prep_settings()
        limit = int(settings.get("variant_chars") or 80)
        count = int(settings.get("variant_count") or 5)
        seen: dict[str, str] = {}
        for row in data.get("entries") or []:
            canonical = str(row.get("canonical") or "").strip()
            variants = [str(item).strip() for item in (row.get("query_variants") or []) if str(item).strip()]
            reason = ""
            if not canonical:
                reason = "нет термина"
            elif len(variants) > count:
                reason = "вариантов больше предела"
            elif any(len(item) > limit for item in variants):
                reason = "вариант длиннее предела"
            else:
                for item in variants:
                    owner = seen.get(item.casefold())
                    if owner and owner != canonical.casefold():
                        reason = "один вариант у двух терминов"
                        break
                    seen[item.casefold()] = canonical.casefold()
            _keep(accepted, rejected, row, reason)
    elif prompt_id == "P4":
        for row in data.get("groups") or []:
            _keep(accepted, rejected, row, _check_group(row, by_id, generic_titles))
    else:
        rejected.append({"reason": "неизвестный промпт", "row": prompt_id})
    return {"accepted": accepted, "rejected": rejected}


def _keep(accepted: list, rejected: list, row: dict[str, Any], reason: str) -> None:
    if reason:
        rejected.append({"reason": reason, "row": row})
    else:
        accepted.append(row)


def _check_title(row: dict[str, Any], by_number: dict[str, dict[str, Any]], generic: list[str]) -> str:
    element = by_number.get(str(row.get("target") or ""))
    reason = _check_quote(row.get("quote"), element)
    if reason:
        return reason
    values = [str(item) for item in (row.get("values") or []) if str(item).strip()]
    if not values:
        return "нет названия"
    for value in values:
        words = _WORD_RE.findall(value)
        generic_ok = value.strip().lower() in {item.lower() for item in generic}
        if value.endswith("."):
            return "название с точкой"
        if numbers_of(value):
            return "в названии есть число"
        if not generic_ok and not 2 <= len(words) <= 8:
            return "название не из 2–8 слов"
    return ""


def _check_edit(row: dict[str, Any], by_id: dict[str, dict[str, Any]], critical_words: list[str]) -> str:
    element = by_id.get(str(row.get("id") or ""))
    before = str(row.get("before") or "")
    after = str(row.get("after") or "")
    if element is None or before not in str(element.get("text") or ""):
        return "фрагмент «было» не найден"
    if numbers_of(before) != numbers_of(after):
        return "изменились числа"
    if critical_forms(before, critical_words) != critical_forms(after, critical_words):
        return "изменилось критичное слово"
    if negation_counts(before) != negation_counts(after):
        return "изменилось отрицание"
    return ""


def _check_conflict(row: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> str:
    quotes = [str(item) for item in (row.get("quotes") or [])]
    if len(quotes) < 2:
        return "нет двух цитат"
    texts = " ".join(str(item.get("text") or "") for item in by_id.values())
    if any(quote not in texts for quote in quotes):
        return "цитата не найдена"
    return ""


def _check_group(row: dict[str, Any], by_id: dict[str, dict[str, Any]], generic: list[str]) -> str:
    start = str(row.get("from_id") or "")
    end = str(row.get("to_id") or "")
    if start not in by_id or end not in by_id:
        return "абзац группы не найден"
    ids = list(by_id)
    if ids.index(start) > ids.index(end):
        return "абзацы группы не подряд"
    quote_host = by_id[start]
    reason = _check_quote(row.get("quote"), quote_host)
    if reason:
        return reason
    for value in row.get("values") or []:
        words = _WORD_RE.findall(str(value))
        generic_ok = str(value).strip().lower() in {item.lower() for item in generic}
        if not generic_ok and not 2 <= len(words) <= 8:
            return "название группы не из 2–8 слов"
    return ""


def _check_quote(quote: Any, element: dict[str, Any] | None) -> str:
    text = str(quote or "")
    if not text or element is None or text not in str(element.get("text") or ""):
        return "цитата не найдена"
    return ""


def _action_phrase(text: str) -> bool:
    words = _WORD_RE.findall(text)
    if not words:
        return False
    index = 1 if words[0].casefold() == "не" and len(words) > 1 else 0
    global _MORPH
    try:
        if _MORPH is None:
            import pymorphy3
            _MORPH = pymorphy3.MorphAnalyzer()
        tag = str(_MORPH.parse(words[index])[0].tag)
    except Exception:
        return False
    return "INFN" in tag or "impr" in tag


def _term_found(canonical: str, text: str) -> bool:
    if not canonical or not text:
        return False
    if canonical.casefold() in text.casefold():
        return True
    need = _lemmas(canonical)
    have = set(_lemmas(text))
    if not need:
        return False
    missing = [item for item in need if item not in have]
    if not missing:
        return True
    return len(need) >= 3 and len(missing) == 1


def _lemmas(text: str) -> list[str]:
    global _MORPH
    words = _WORD_RE.findall(text)
    try:
        if _MORPH is None:
            import pymorphy3
            _MORPH = pymorphy3.MorphAnalyzer()
        return [_MORPH.parse(word)[0].normal_form for word in words]
    except Exception:
        return [word.casefold() for word in words]
