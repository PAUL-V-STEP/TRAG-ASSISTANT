"""Строки поиска по пунктам ответа (ТЗ 1.4.22, 5.8.1 п. 10 и 5.12 п. 8.2).

Правила деления совпадают с проверенными диагностикой diag_punkty_dev2_1422.
Любое их изменение повышает QA_ITEM_RULES_VERSION.
"""

from __future__ import annotations

import re

QA_ITEM_RULES_VERSION = "1"
MIN_LIST = 3  # предложение делится по запятым, если частей не меньше трёх
MIN_ITEMS = 2  # запись получает строки, если пунктов больше одного
CLAUSE = re.compile(r"(?:котор\w*|если|поэтому|чтобы|что|где|когда|а|но)\b", re.I)


def items_enabled(settings) -> bool:
    return str(getattr(settings, "QA_ITEM_ROWS", "off")) != "off"


def split_list(body: str) -> list[str]:
    """Делит предложение по «;» или «,» вне скобок и дробных чисел."""
    mark = ";" if ";" in body else ","
    parts, depth, current = [], 0, ""
    for index, char in enumerate(body):
        depth += (char == "(") - (char == ")")
        decimal = char == "," and body[index + 1 : index + 2].isdigit()
        if char == mark and depth <= 0 and not decimal:
            parts.append(current)
            current = ""
        else:
            current += char
    merged = []
    for part in filter(None, (part.strip(" .;,") for part in [*parts, current])):
        # Одно слово или придаточная часть — не отдельный пункт.
        if merged and (len(part.split()) < 2 or CLAUSE.match(part)):
            merged[-1] += f", {part}"
        else:
            merged.append(part)
    return merged


def answer_items(answer: str) -> list[str]:
    """Пункты из ответа по знакам препинания, без списков записей и предметных слов."""
    items = []
    text = re.sub(r"\s*\([^()]*в базе знаний[^()]*\)", "", " ".join((answer or "").split()))
    for sentence in re.split(r"(?<=[.!?])\s+(?=[А-ЯЁA-Z])", text):
        head, colon, tail = sentence.partition(": ")
        for body in (tail, sentence) if colon else (sentence,):
            parts = split_list(body)
            if len(parts) >= MIN_LIST:
                items += parts
                break
        else:
            items.append(sentence.strip(" .;"))
    return items


def meaningful(item: str) -> bool:
    """Не менее двух слов от четырёх букв; пометка об отсутствии документа — не пункт."""
    return len(re.findall(r"[А-Яа-яЁёA-Za-z]{4,}", item)) >= 2 and "в базе знаний" not in item


def item_rows(records: list[dict], source: str, text_form: str) -> list[tuple[str, str, str]]:
    """Строки (id, qa_id, текст) всех действующих записей."""
    out = []
    for record in records:
        if record.get("status") in {"disabled", "invalid"}:
            continue
        items = answer_items(record["answer"]) if source == "answer" else list(record.get("facts") or [])
        items = list(dict.fromkeys(str(item).strip() for item in items if meaningful(str(item))))
        if len(items) < MIN_ITEMS:
            continue
        for index, item in enumerate(items):
            text = item if text_form == "item_only" else f"{record['question']} {item}"
            out.append((f"{record['id']}:item:{index}", record["id"], text))
    return out


def configured_rows(records: list[dict], settings) -> list[tuple[str, str, str]]:
    """Строки по рабочим параметрам; при QA_ITEM_ROWS=off — пусто."""
    if not items_enabled(settings):
        return []
    return item_rows(records, settings.QA_ITEM_ROWS, getattr(settings, "QA_ITEM_TEXT", "with_question"))


def enrich(records: list[dict], rows: list[tuple[str, str, str]]) -> list[dict]:
    """Копии записей, где строки пунктов участвуют в lex. В решение эти копии не попадают."""
    texts: dict[str, list[str]] = {}
    for _vid, qa_id, text in rows:
        texts.setdefault(qa_id, []).append(text)
    return [
        {**record, "paraphrases": [*(record.get("paraphrases") or []), *texts.get(record["id"], [])]}
        for record in records
    ]
