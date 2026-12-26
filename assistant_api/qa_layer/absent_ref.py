"""Отсылка записи Q-A к приложению, которого нет в базе знаний (ТЗ 1.4.25, 5.8.1 п. 11).

Любое изменение правила или списков слов повышает QA_REF_RULES_VERSION.
Списки нельзя расширять по вопросам H1, H2 и H3.
"""

from __future__ import annotations

import re
from functools import lru_cache

from assistant_api.normalization.canonicalizer import FUNCTION_POS, _token_pos, lemmatize_token
from assistant_api.normalization.intent_rules import detect_intent
from assistant_api.normalization.text_clean import fold_yo
from assistant_api.qa_layer.matcher import QADecision

QA_REF_RULES_VERSION = "1"
REASON = "ref_absent"

_SYNONYMS = {
    word: head
    for head, words in {
        "затяжка": (
            "затягивать", "затянуть", "подтяжка", "подтягивать", "подтянуть", "закручивать", "закрутить",
        ),
        "момент": ("усилие",),
    }.items()
    for word in words
}
_TIME = {"трудоемкость", "время", "длительность", "продолжительность", "час", "долго"}
_INTENTS = {"parameter_value", "other"}
_WORD = re.compile(r"[а-яa-z]+", re.I)
_REFERENCE = re.compile(
    r"(?:^|[.;!?]\s+)([^.;!?]+?)\s+(?:приведен|указан)[аоы]?\s+в\s+приложении\s+\d+,"
    r"\s+котор\w+\s+отсутствует\s+в\s+базе\s+знаний",
    re.I,
)


def _lemmas(text: str) -> list[str]:
    return [lemmatize_token(word) for word in _WORD.findall(fold_yo(text or ""))]


@lru_cache(maxsize=1024)
def absent_subjects(answer: str) -> tuple[frozenset[str], ...]:
    """Предметы, сведения о которых запись отсылает к отсутствующему приложению."""
    found = []
    for subject in _REFERENCE.findall(fold_yo(answer or "")):
        words = [word for word in _WORD.findall(subject) if _token_pos(word) not in FUNCTION_POS]
        lemmas = frozenset(_SYNONYMS.get(lemma, lemma) for lemma in map(lemmatize_token, words))
        if lemmas:
            found.append(lemmas)
    return tuple(found)


def asks_absent(question: str, answer: str) -> bool:
    """True — вопрос спрашивает именно то, чего в записи нет."""
    subjects = absent_subjects(answer or "")
    if not subjects:
        return False
    lemmas = _lemmas(question)
    if _TIME & set(lemmas) or detect_intent(question)[0] not in _INTENTS:
        return False
    # «В какой момент» — вопрос о времени, а не о моменте затяжки.
    words = {
        _SYNONYMS.get(lemma, lemma)
        for index, lemma in enumerate(lemmas)
        if not (lemma == "момент" and "в" in lemmas[max(0, index - 2) : index])
    }
    return any(subject <= words for subject in subjects)


def apply_absent_ref(question: str, decision: QADecision) -> QADecision:
    """Применяется один раз к итоговому решению первого или второго шага."""
    if decision.decision not in {"direct", "hybrid"} or not decision.record:
        return decision
    if not asks_absent(question, decision.record.get("answer") or ""):
        return decision
    decision.ref_replaced = {
        "decision": decision.decision, "qa_id": decision.qa_id, "reason": decision.reason,
    }
    decision.decision = "none"
    decision.qa_id = None
    decision.record = None
    decision.reason = REASON
    decision.qa_direct_basis = None
    return decision
