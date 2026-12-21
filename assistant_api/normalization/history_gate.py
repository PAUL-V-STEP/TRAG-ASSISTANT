"""Фильтр needs_history без LLM (шаг [3])."""

from __future__ import annotations

from assistant_api.normalization.glossary import load_glossary, subject_terms, all_surface_forms
from assistant_api.normalization.text_clean import fold_yo, tokenize

FIRST = {"а", "и", "еще", "тогда", "также"}
PRONOUNS = {
    "он", "она", "оно", "они", "его", "ее", "их", "ему", "ей", "им", "ним", "ней", "них",
    "этот", "эта", "это", "эти", "этого", "этой", "этим",
    "тот", "та", "те", "там", "туда", "здесь", "тут", "аналогично",
}
PAIRS = {("такой", "же"), ("то", "же"), ("тот", "же")}
STOPWORDS = {
    "а", "и", "но", "или", "да", "не", "ни", "что", "как", "где", "когда", "сколько", "скольки",
    "какой", "какая", "какое", "какие", "каков", "какова", "каково", "ли", "это", "этот", "эта",
    "в", "во", "на", "по", "для", "от", "до", "из", "к", "ко", "с", "со", "у", "о", "об", "при",
    "за", "над", "под", "без", "про", "между", "же", "бы", "то", "еще", "ещё", "тогда", "также",
    "нужно", "надо", "следует", "можно", "нельзя", "после", "перед", "во", "если", "либо",
}
_OPERATION_PREFIXES = (
    "выполн", "провер", "промы", "смаз", "замен", "осмотр", "прогре", "контрол",
    "слить", "долить", "очист", "делать", "сдела",
)


def needs_history(text: str, history: list | None, settings=None) -> tuple[bool, int | None]:
    if not history:
        return False, 1
    tokens = tokenize(text)
    if tokens and tokens[0] in FIRST:
        return True, 2
    if any(t in PRONOUNS for t in tokens):
        return True, 3
    for i in range(len(tokens) - 1):
        if (tokens[i], tokens[i + 1]) in PAIRS:
            return True, 3
    if not _has_subject_term(text, settings) and _is_elliptical(tokens, settings):
        return True, 4
    return False, 5


def _short_token_limit(settings) -> int:
    if settings is None:
        return 4
    return int(getattr(settings, "HISTORY_GATE_SHORT_TOKENS", 4))


def _significant_tokens(tokens: list[str]) -> list[str]:
    return [token for token in tokens if token not in STOPWORDS and token not in PRONOUNS and len(token) > 1]


def _is_elliptical(tokens: list[str], settings=None) -> bool:
    significant = _significant_tokens(tokens)
    if len(significant) <= _short_token_limit(settings):
        return True
    has_operation = any(token.startswith(prefix) for token in significant for prefix in _OPERATION_PREFIXES)
    has_noun = any(
        len(token) >= 5 and not any(token.startswith(prefix) for prefix in _OPERATION_PREFIXES)
        for token in significant
    )
    return not has_noun and not has_operation


def _has_subject_term(text: str, settings=None) -> bool:
    from assistant_api.normalization.canonicalizer import lemmatize_token

    terms = subject_terms(load_glossary(settings))
    low = fold_yo(text).lower()
    toks = set(tokenize(text))
    lemmas = {lemmatize_token(t) for t in toks}
    for term in terms:
        for form in all_surface_forms(term):
            f = fold_yo(form).lower()
            if " " in f or any(ch.isdigit() for ch in f):
                if f in low:
                    return True
            else:
                fl = lemmatize_token(f)
                if f in toks or f.replace("-", "") in toks or fl in lemmas:
                    return True
                # Без внешнего морфологического анализатора учитываем
                # словоформы с суффиксом: «автолифта» → «автолифт».
                if len(f) >= 5 and any(t.startswith(f) for t in toks):
                    return True
    return False
