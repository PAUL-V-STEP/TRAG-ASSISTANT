"""Канонизация вопроса (шаг [6])."""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from typing import Optional

from rapidfuzz import fuzz, process

from assistant_api.normalization.glossary import GlossaryTerm, all_surface_forms, load_glossary
from assistant_api.normalization.intent_rules import detect_intent
from assistant_api.normalization.period import extract_period_from_question
from assistant_api.normalization.schema import Entities, LEVELS, NODES
from assistant_api.normalization.text_clean import fold_yo, tokenize
from assistant_api.settings import get_settings

LEMMA_RULES_VERSION = "2"
OVERLAP_TYPES = {"node", "part", "operation"}

STOP = {
    "и", "в", "во", "на", "с", "со", "к", "по", "для", "от", "до", "из", "у", "о", "об",
    "а", "но", "или", "ли", "же", "бы", "как", "что", "какой", "какая", "какие", "какое",
    "каков", "какова", "этот", "эта", "это", "при", "без", "над", "под", "после", "перед",
    "автолифт", "ал", "3у-м6", "ал-3у-м6",
    "сколько", "часах", "часов", "минут", "занимает", "займет",
}

ABBR_EXACT = {"ео", "со", "то-1", "ком", "акб", "гост"}

NUMBER_UNIT = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(мин|ч|л|мл|%|°c|м/с|месяц(?:а|ев)?|час(?:ов)?)",
    re.I,
)
UNIT_SPAN = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:м/с|л/мин|°\s*[cс]|мин|ч|мл|л|%)",
    re.I,
)
ABBR_FORM = re.compile(r"^[А-ЯЁ]{2,4}(?:-\d+)?$")
FUNCTION_POS = {"PREP", "CONJ", "PRCL", "INTJ"}
# Условие названо, но исключено: «без зимней поправки», «зимняя норма не применяется».
CONDITION_EXCLUDED_BEFORE = {"без", "вне", "кроме", "не"}
CONDITION_EXCLUDED_AFTER = {"применять", "применяться", "действовать", "учитывать", "учитываться"}
CONDITION_EXCLUDED_WINDOW = 3


class MorphAnalyzerUnavailable(RuntimeError):
    """pymorphy3 обязателен: без него запуск и лемматизация запрещены."""


@lru_cache(maxsize=1)
def _morph():
    try:
        import pymorphy3
    except ImportError as exc:
        raise MorphAnalyzerUnavailable(
            "Для запуска нужен pymorphy3. Установите зависимости из requirements.lock."
        ) from exc
    try:
        return pymorphy3.MorphAnalyzer()
    except Exception as exc:
        raise MorphAnalyzerUnavailable(
            "pymorphy3 установлен, но морфологический анализатор не запустился."
        ) from exc


def require_morph():
    """Проверяет pymorphy3 при старте процесса. Отсутствие пакета — ошибка."""
    return _morph()


@lru_cache(maxsize=4096)
def lemmatize_token(token: str) -> str:
    morph = _morph()
    t = fold_yo(token).lower()
    parsed = morph.parse(t)
    if not parsed:
        return t
    return fold_yo(parsed[0].normal_form)


def tokenize_cased(text: str) -> list[str]:
    return [token for token in re.split(r"[^\w-]+", fold_yo(text), flags=re.UNICODE) if token]


def glossary_abbreviations(terms: list[GlossaryTerm]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for term in terms:
        for form in all_surface_forms(term):
            text = form.strip()
            if ABBR_FORM.fullmatch(text) and text not in seen:
                seen.add(text)
                found.append(text)
    return sorted(found)


@lru_cache(maxsize=4096)
def _word_is_known(token: str) -> bool:
    return bool(_morph().word_is_known(fold_yo(token).lower()))


@lru_cache(maxsize=4096)
def _token_pos(token: str) -> str | None:
    parsed = _morph().parse(fold_yo(token).lower())
    if not parsed:
        return None
    pos = parsed[0].tag.POS
    return str(pos) if pos else None


def _abbr_matches(token: str, abbr: str) -> bool:
    if token == abbr:
        return True
    if fold_yo(token).lower() != fold_yo(abbr).lower():
        return False
    # Строчная форма допускается только если это не слово русского языка.
    return token == fold_yo(token).lower() and not _word_is_known(token)


def _condition_excluded(lemmas: list[str], start: int, length: int) -> bool:
    """True, если вопрос прямо исключает названное условие."""
    if start > 0 and lemmas[start - 1] in CONDITION_EXCLUDED_BEFORE:
        return True
    tail = lemmas[start + length : start + length + CONDITION_EXCLUDED_WINDOW]
    return any(
        first == "не" and second in CONDITION_EXCLUDED_AFTER
        for first, second in zip(tail, tail[1:])
    )


def _mask_units(text: str) -> str:
    # Метка сохраняет разрыв между словами по сторонам единицы.
    return UNIT_SPAN.sub(" unitspan ", text)


def canonicalize(
    text: str,
    llm_entities: Entities | None = None,
    llm_intent: str | None = None,
    kb_version: str = "",
    normalizer_version: str | None = None,
    settings=None,
    lemma_mode: str = "auto",
) -> dict:
    settings = settings or get_settings()
    terms = load_glossary(settings)
    intent, src = detect_intent(text)
    if intent == "other" and llm_intent:
        intent = llm_intent
        src = "llm"
    else:
        src = "rules" if src.startswith("rules") else src

    if lemma_mode == "auto":
        lemma_mode = "v2" if str(settings.LEMMA_RULES_VERSION) == "2" else "v1"
    rules_on = lemma_mode in {"v1", "v2"}
    overlap = lemma_mode == "v2"
    lemmas_on = lemma_mode != "off"
    match_text = _mask_units(text) if rules_on else text
    cased = tokenize_cased(match_text) if rules_on else tokenize(match_text)
    tokens = [fold_yo(token).lower() for token in cased]
    lemmas = [lemmatize_token(token) if lemmas_on else token for token in tokens]
    used = [False] * len(lemmas)
    parameter_tokens = [False] * len(lemmas)
    found: list[GlossaryTerm] = []
    deferred: list[tuple[int, int, GlossaryTerm]] = []
    excluded_condition: set[int] = set()
    abbreviations = set(glossary_abbreviations(terms)) if rules_on else set()

    if rules_on:
        abbr_terms: list[tuple[str, GlossaryTerm]] = []
        for term in terms:
            for form in all_surface_forms(term):
                if form.strip() in abbreviations:
                    abbr_terms.append((form.strip(), term))
        abbr_terms.sort(key=lambda item: -len(item[0]))
        for abbr, term in abbr_terms:
            for i, token in enumerate(cased):
                if used[i]:
                    continue
                if _abbr_matches(token, abbr):
                    used[i] = True
                    found.append(term)
                    break

    surfaces: list[tuple[tuple[str, ...], GlossaryTerm]] = []
    for term in terms:
        for form in all_surface_forms(term):
            if rules_on and form.strip() in abbreviations:
                continue
            parts_src = tokenize(form)
            parts = tuple(
                (lemmatize_token(x) if lemmas_on else fold_yo(x).lower())
                for x in parts_src
                if x
            )
            if parts:
                surfaces.append((parts, term))
    surfaces.sort(key=lambda x: -len(x[0]))

    def _blocked(index: int) -> bool:
        if not rules_on:
            return False
        return _token_pos(cased[index]) in FUNCTION_POS

    def _occupied(index: int, term: GlossaryTerm) -> bool:
        if not used[index]:
            return False
        # Токен параметра остаётся доступен узлу, детали и операции.
        return not (overlap and term.type in OVERLAP_TYPES and parameter_tokens[index])

    for parts, term in surfaces:
        n = len(parts)
        for i in range(len(lemmas) - n + 1):
            span = range(i, i + n)
            if any(_occupied(j, term) for j in span):
                continue
            # Служебное слово не является самостоятельным совпадением термина.
            # Внутри многословной формы предлог не отменяет совпадение.
            if n == 1 and _blocked(i):
                continue
            if n > 1 and all(_blocked(j) for j in span):
                continue
            window = tuple(lemmas[i : i + n])
            if window != parts:
                continue
            if rules_on and term.type == "condition" and _condition_excluded(lemmas, i, n):
                excluded_condition.update(span)
                continue
            on_parameter = overlap and term.type in OVERLAP_TYPES and any(parameter_tokens[j] for j in span)
            if on_parameter:
                deferred.append((n, i, term))
                break
            for j in span:
                used[j] = True
                if term.type == "parameter":
                    parameter_tokens[j] = True
            found.append(term)
            break

    cutoff = settings.FUZZY_CUTOFF
    leftover_idx = [i for i, u in enumerate(used) if not u]
    catalog = []
    for term in terms:
        for form in all_surface_forms(term):
            if rules_on and form.strip() in abbreviations:
                continue
            if tokenize(form) and len(form) >= 5:
                catalog.append((form, term))
    for i in leftover_idx:
        if _blocked(i) or i in excluded_condition:
            continue
        tok = lemmas[i]
        if len(tok) < 5 or tok in ABBR_EXACT:
            continue
        names = [c[0] for c in catalog]
        hit = process.extractOne(tok, names, scorer=fuzz.ratio, score_cutoff=cutoff)
        if hit:
            _, _, idx = hit
            found.append(catalog[idx][1])
            used[i] = True

    if rules_on and not any(term.type == "level" for term in found):
        lemma_levels: dict[str, set[str]] = {}
        lemma_terms: dict[str, GlossaryTerm] = {}
        lemma_foreign: set[str] = set()
        for term in terms:
            for form in all_surface_forms(term):
                parts = tokenize(form)
                if not parts:
                    continue
                lemma = lemmatize_token(parts[0])
                if term.type != "level":
                    lemma_foreign.add(lemma)
                    continue
                lemma_levels.setdefault(lemma, set()).add(term.canonical)
                lemma_terms[lemma] = term
        for lemma in list(lemma_levels):
            if lemma in lemma_foreign:
                lemma_levels.pop(lemma, None)
                lemma_terms.pop(lemma, None)
        for i, lemma in enumerate(lemmas):
            if used[i] or _blocked(i) or len(lemma) < 5:
                continue
            owners = lemma_levels.get(lemma) or set()
            if len(owners) == 1:
                found.append(lemma_terms[lemma])
                used[i] = True
                break

    if overlap and deferred:
        known_nodes = set()
        for earlier in found:
            if earlier.type == "node":
                known_nodes.add(earlier.canonical)
            if earlier.node:
                known_nodes.add(earlier.node)
        deferred.sort(key=lambda item: -item[0])
        for _length, start, term in deferred:
            n = _length
            span = range(start, start + n)
            if any(used[j] and not parameter_tokens[j] for j in span):
                continue
            if any(term.type == earlier.type for earlier in found):
                continue
            if term.node and known_nodes and term.node not in known_nodes:
                continue
            for j in span:
                used[j] = True
            found.append(term)
            if term.node:
                known_nodes.add(term.node)

    ent = Entities()
    for term in found:
        if term.type == "product":
            continue
        if term.type == "node" and term.canonical.lower() in {n.lower() for n in NODES} or (
            term.node and term.node in NODES
        ):
            node_val = term.node or term.canonical
            if node_val == "кузов":
                node_val = "фургон"
            if node_val in NODES and not ent.node:
                ent.node = node_val  # type: ignore
        if term.type == "level" and term.canonical in LEVELS and not ent.maintenance_level:
            ent.maintenance_level = term.canonical  # type: ignore
        if term.type == "operation" and not ent.operation:
            ent.operation = term.canonical
        if term.type == "part" and not ent.part:
            ent.part = term.canonical
        if term.type == "parameter" and not ent.parameter:
            ent.parameter = term.canonical
        if term.type == "condition" and not ent.condition:
            ent.condition = term.canonical
        if term.node and not ent.node and term.node in NODES:
            ent.node = term.node  # type: ignore

    if llm_entities:
        for slot in ("node", "maintenance_level", "operation", "part", "parameter", "condition"):
            val = getattr(llm_entities, slot)
            if not val:
                continue
            ok = any(val == t.canonical or val in t.variants for t in terms)
            if getattr(ent, slot):
                continue
            if ok:
                setattr(ent, slot, val)

    ent.period = extract_period_from_question(text)
    numbers = []
    for m in NUMBER_UNIT.finditer(text):
        unit = m.group(2).lower().replace("°c", "°C")
        if unit.startswith("месяц"):
            unit = "месяц"
        elif unit.startswith("час"):
            unit = "ч"
        numbers.append(f"{m.group(1)} {unit}")
    ent.numbers = sorted(set(numbers))

    neg = any(t in tokenize(text) for t in ("не", "нельзя", "без", "запрещается", "запрещено"))
    neg_flag = "neg" if neg else "-"

    residual_parts = []
    covered_roots = set()
    for term in found:
        if term.type not in {"level", "topic", "parameter", "condition", "product", "node"}:
            continue
        for form in all_surface_forms(term):
            for token in tokenize(form):
                lemma = lemmatize_token(token)
                if len(lemma) >= 5:
                    covered_roots.add(lemma[:5])
    for i, lemma in enumerate(lemmas):
        if used[i]:
            continue
        if lemma in STOP or lemma.isdigit() or len(lemma) < 3:
            continue
        if len(lemma) >= 5 and lemma[:5] in covered_roots:
            continue
        residual_parts.append(lemma)
    # Topic сохраняет различие даже при заполненных operation/part/parameter.
    for term in found:
        if term.type == "topic":
            residual_parts.append(fold_yo(term.canonical).lower())
    residual = ",".join(sorted(set(residual_parts))) if residual_parts else "-"

    period = ent.period or "-"
    numbers_s = ",".join(ent.numbers) if ent.numbers else "-"
    canonical = "|".join(
        [
            intent,
            ent.node or "-",
            ent.maintenance_level or "-",
            ent.operation or "-",
            ent.part or "-",
            ent.parameter or "-",
            ent.condition or "-",
            period,
            numbers_s,
            neg_flag,
            residual,
        ]
    )
    nv = normalizer_version or settings.NORMALIZER_VERSION
    cache_key = hashlib.sha256(f"{nv}|{kb_version}|{canonical}".encode()).hexdigest()
    return {
        "intent": intent,
        "intent_source": "rules" if src != "llm" and src != "default" else src,
        "entities": ent,
        "canonical": canonical,
        "cache_key": cache_key,
        "neg_flag": neg_flag,
        # Все названные виды обслуживания: в entities остаётся только первый.
        "named_levels": sorted({t.canonical for t in found if t.type == "level" and t.canonical in LEVELS}),
        "condition_excluded": bool(excluded_condition),
    }
