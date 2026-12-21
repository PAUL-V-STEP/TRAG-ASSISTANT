"""Правила intent (раздел 11.2)."""

from __future__ import annotations

from assistant_api.normalization.schema import Intent
from assistant_api.normalization.text_clean import fold_yo, tokenize

INTENT_RULES_VERSION = "1"


def detect_intent(text: str) -> tuple[Intent, str]:
    raw = fold_yo(text or "")
    low = raw.lower()
    tokens = tokenize(raw)
    pairs = [" ".join(tokens[i : i + 2]) for i in range(len(tokens) - 1)]

    def has_prefix(prefixes: tuple[str, ...]) -> bool:
        return any(any(t.startswith(p) for p in prefixes) for t in tokens)

    def has_tokens(*words: str) -> bool:
        return any(w in tokens for w in words)

    def has_phrase(*phrases: str) -> bool:
        return any(p in low for p in phrases)

    qty = (
        has_tokens("сколько", "скольки")
        or has_phrase("какую температуру", "какая температура", "какое значение", "до какой", "до каких")
    )
    limit = (
        has_tokens("нельзя")
        or has_prefix(("запрещ", "превыша"))
        or has_phrase("не более", "не менее", "не меньше", "не выше", "не ниже")
        or has_tokens("выше", "ниже")
    )
    if has_phrase("дорогам общего пользования", "городские дороги"):
        return "other", "rules:road_usage"
    if has_phrase("сколько всего видов", "сколько видов"):
        return "other", "rules:count_types"
    if qty and limit:
        return "parameter_value", "rules:0"
    if has_phrase("какая температура", "какой процент", "какой класс", "предельные показатели"):
        return "parameter_value", "rules:explicit_parameter"
    if has_phrase("из чего состоит ео"):
        return "procedure", "rules:eo_composition"
    if has_phrase("можно ли выезжать"):
        return "other", "rules:purpose"
    if has_phrase("выше какой температуры нельзя", "какой нагрев"):
        return "parameter_value", "rules:heat_limit"
    if has_phrase("какие операции выполняют"):
        return "procedure", "rules:operations"
    if has_phrase("через какое время", "весной и осенью", "ежегодн"):
        return "periodicity", "rules:explicit_periodicity"

    last_word = ""
    stripped = low.rstrip(" ?!.")
    last_tokens = tokenize(stripped)
    if last_tokens:
        last_word = last_tokens[-1]
    if (
        has_prefix(("запрещ", "опасн"))
        or has_tokens("нельзя")
        or has_phrase(
            "можно ли",
            "может ли",
            "допускается ли",
            "разрешается ли",
            "кто допускается",
            "какие запреты",
            "под давлением допустима",
            "допустимо ли не делать",
            "кому разрешено обслуживать",
            "требования к персоналу",
            "ниже метки",
            "минимальный уровень гидрожидкости",
            "допустимо работать",
        )
        or last_word in {"можно", "нельзя"}
    ):
        return "safety", "rules:1"

    if has_phrase("нужно ли", "надо ли", "следует ли", "обязательно ли", "необходимо ли"):
        return "procedure", "rules:2"

    if (
        has_phrase("как часто", "периодичн", "через сколько", "раз в", "когда проводится", "когда нужно проводить")
        or has_tokens("интервал", "периодичность", "наработка")
        or has_phrase("промежуток", "с какой частотой", "когда проводят")
    ):
        return "periodicity", "rules:3"

    if (
        has_tokens("сколько", "какова", "каков", "норма", "трудоемкость", "пропорция")
        or has_prefix(("максимальн",))
        or has_phrase("какая норма", "до скольки", "какую температуру", "минимальное время", "минимальная длительность")
    ):
        if has_phrase("техническое освидетельствование", "техосвидетельствование"):
            return "periodicity", "rules:inspection_period"
        return "parameter_value", "rules:4"

    if has_phrase("какие детали", "какие запчасти", "что заменить"):
        return "parts", "rules:5"

    if has_phrase("из чего состоит"):
        return "other", "rules:composition"
    if has_phrase("для чего предназначен"):
        return "other", "rules:purpose"
    if has_phrase(
        "как приготовить",
        "какой температуры",
        "каким нормам",
        "допустимая масса",
        "какому классу",
        "классу чистоты",
        "климатических условиях",
        "диапазон температур",
        "скорости ветра",
        "допустимый процент",
        "предельный процент",
        "длительность",
        "нормы состояния",
        "требования к рабочей",
        "требование к чистоте",
        "требуемый класс",
        "до какой температуры",
        "какой норматив времени",
        "насколько теплой",
        "какой нагрев",
        "чем чистят фильтр",
        "что делают с аккумуляторами",
        "что делают с лакокрасочным",
        "содержание загрязнений",
        "как долго",
        "что проверяют у роликов",
        "что осматривают на выдвижной",
        "что проверить осенью",
        "класс чистоты",
    ):
        return "parameter_value", "rules:qa_base_parameter"

    if (
        has_tokens("как", "где")
        or has_phrase(
            "что нужно",
            "что делать",
            "в каком порядке",
            "какие работы",
            "что входит",
            "кто допускается",
            "из каких частей",
            "состоит",
            "какие уровни",
            "что проверить",
            "какой инвентарь",
            "что мыть",
            "смывать",
            "перечень работ",
            "в каком журнале",
            "почему",
            "какие средства нужны",
            "какие проверки",
            "что проверять",
            "какое обслуживание",
            "последовательность",
            "состав работ",
            "что понадобится",
            "какие материалы",
            "с чего начинать",
            "с чего мыть",
            "что промывать",
            "после мойки",
            "порядок проверки",
            "порядок замены",
            "проверка гидравлического",
            "в каком помещении",
            "по какому документу",
            "в каком документе",
            "из чего состоит ео",
            "что сделать с машиной",
            "работы по техобслуживанию",
            "черное пятно",
            "чёрное пятно",
        )
    ):
        return "procedure", "rules:6"

    if has_phrase("промежуток времени", "наработка"):
        return "periodicity", "rules:period_marker"
    if has_phrase("верхний предел", "какой уровень", "какое давление", "какой момент"):
        return "parameter_value", "rules:parameter_marker"
    if has_phrase("содержание", "контролировать", "что делают"):
        return "procedure", "rules:procedure_marker"

    return "other", "default"
