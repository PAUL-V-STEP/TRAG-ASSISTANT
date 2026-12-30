"""Проверки потерь К-01–К-12."""

from __future__ import annotations

import re
from typing import Any

from trag_prep.errors import PrepError
from trag_prep.rules import critical_forms, negation_counts, numbers_of

_BAN_RE = re.compile(r"запрещ\w*", re.IGNORECASE)


def run_checks(
    *,
    paragraphs: list[dict[str, Any]],
    elements: list[dict[str, Any]],
    kb_text: str,
    kb_text_again: str,
    chunks: list[dict[str, Any]],
    chunks_again: list[dict[str, Any]],
    links: list[dict[str, Any]],
    critical_words: list[str],
) -> list[str]:
    problems: list[str] = []
    nonempty = [row for row in paragraphs if not row["empty"]]
    covered = {sid for element in elements for sid in element["source_ids"]}
    missing = [row["id"] for row in nonempty if row["id"] not in covered]
    if missing:
        problems.append("К-01: нет абзацев " + ", ".join(missing))
    for element in elements:
        if not element["text"]:
            continue
        if element["kind"] == "heading":
            marker = str(element.get("number") or "")
            if marker and marker not in kb_text:
                problems.append(f"К-01: текст {element['id']} не попал в сборку")
        elif element["text"] not in kb_text:
            problems.append(f"К-01: текст {element['id']} не попал в сборку")
        if element.get("owner_edit") or element.get("glossary_edit"):
            continue
        if numbers_of(element.get("text_before", element["text"])) != numbers_of(element["text"]):
            problems.append(f"К-02: изменились числа в {element['id']}")
        before_ban = [match.group(0) for match in _BAN_RE.finditer(element.get("text_before", ""))]
        after_ban = [match.group(0) for match in _BAN_RE.finditer(element["text"])]
        if before_ban != after_ban:
            problems.append(f"К-03: изменился запрет в {element['id']}")
        if critical_forms(element.get("text_before", ""), critical_words) != critical_forms(element["text"], critical_words):
            problems.append(f"К-03: изменилось критичное слово в {element['id']}")
        if negation_counts(element.get("text_before", element["text"])) != negation_counts(element["text"]):
            problems.append(f"К-03: изменилось отрицание в {element['id']}")
    order_before = [element["id"] for element in elements]
    cursor = 0
    for element in elements:
        if not element["text"]:
            continue
        needle = str(element.get("number") or element["text"]) if element["kind"] == "heading" else element["text"]
        pos = kb_text.find(needle, cursor)
        if pos < 0:
            problems.append("К-04: нарушен порядок элементов")
            break
        cursor = pos + len(needle)
    if order_before != [element["id"] for element in elements]:
        problems.append("К-04: нарушен порядок разбора")
    for element in elements:
        rebuilt = element.get("text_before", element["text"])
        for change in element.get("changes") or []:
            if change["before"] != rebuilt:
                problems.append(f"К-05: журнал не сходится в {element['id']}")
                break
            rebuilt = change["after"]
        if rebuilt != element["text"]:
            problems.append(f"К-05: есть изменение вне журнала в {element['id']}")
    if kb_text != kb_text_again:
        problems.append("К-06: повторная сборка дала другой текст")
    if "\r" in kb_text or kb_text.startswith("\ufeff"):
        problems.append("К-06: неверная кодировка или конец строки")
    if not chunks:
        problems.append("К-07: нарезка не дала чанков")
    from trag_prep.chunking import covers_text

    if not covers_text(kb_text, chunks):
        problems.append("К-07: нарезка не покрывает весь текст")
    for chunk in chunks:
        if not chunk.get("sections") and not chunk.get("source_ids"):
            problems.append(f"К-08: у чанка {chunk['position']} нет раздела")
        if not chunk.get("source_ids"):
            problems.append(f"К-10: чанк {chunk['position']} не связан с исходником")
    known_ids = {chunk["chunk_id"] for chunk in chunks}
    for chunk in chunks:
        for key in ("prev", "next"):
            value = chunk.get(key)
            if value and value not in known_ids:
                problems.append("К-11: соседний чанк не найден")
    for link in links:
        if link["kind"] == "broken":
            problems.append("К-09: внутренняя ссылка не найдена")
        if link["chunk_id"] not in known_ids:
            problems.append("К-11: ссылка указывает на чужой чанк")
    if [chunk["text"] for chunk in chunks] != [chunk["text"] for chunk in chunks_again]:
        problems.append("К-12: повторная нарезка дала другие чанки")
    if problems:
        raise PrepError(problems[0], "проверка сборки", "исправить правило или решение и собрать снова")
    return problems
