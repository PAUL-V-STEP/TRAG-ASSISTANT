"""Вопросы, которые программа находит без модели. Ответы заранее не выбираются."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from trag_prep.io_text import write_text
from trag_prep.quotes import quotes_unbalanced

_WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z0-9]+")
_SENTENCE_RE = re.compile(r"[^.!?]+[.!?]?")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")


def decisions_path(document_dir: Path) -> Path:
    return document_dir / "decisions.yaml"


def load_decisions(document_dir: Path) -> list[dict[str, Any]]:
    path = decisions_path(document_dir)
    if not path.is_file():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    rows = data if isinstance(data, list) else []
    if assign_missing_ids(rows):
        save_decisions(document_dir, rows)
    return rows


def assign_missing_ids(rows: list[dict[str, Any]]) -> bool:
    changed = False
    next_id = _next_id(rows)
    for row in rows:
        if row.get("id"):
            continue
        row["id"] = f"C-{next_id:03d}"
        next_id += 1
        changed = True
    return changed


def save_decisions(document_dir: Path, rows: list[dict[str, Any]]) -> None:
    write_text(decisions_path(document_dir), yaml.safe_dump(rows, allow_unicode=True, sort_keys=False))


def stale_path(document_dir: Path) -> Path:
    return document_dir / "out" / "needs_rebuild"


def mark_needs_rebuild(document_dir: Path) -> None:
    path = stale_path(document_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, "1")


def clear_needs_rebuild(document_dir: Path) -> None:
    path = stale_path(document_dir)
    if path.is_file():
        path.unlink()


def needs_rebuild(document_dir: Path) -> bool:
    return stale_path(document_dir).is_file()


def save_paragraph_edit(document_dir: Path, paragraph: str, text: str, elements: list[dict[str, Any]]) -> dict[str, Any]:
    edited = str(text or "")
    if not edited.strip():
        raise ValueError("empty")
    element = next((row for row in elements if str(row.get("id")) == paragraph), None)
    if element is None:
        raise KeyError(paragraph)
    current = str(element.get("text") or "")
    rows = load_decisions(document_dir)
    existing = next(
        (
            row
            for row in rows
            if row.get("found_by") == "owner"
            and row.get("answer") == "edit"
            and row.get("status") == "approved"
            and decision_paragraph(row, elements) == paragraph
        ),
        None,
    )
    if edited == current and existing is None:
        return {"ok": True, "changed": False}
    if existing is None:
        existing = {
            "id": f"C-{_next_id(rows):03d}",
            "type": "edit",
            "target": paragraph,
            "question": "Текст абзаца изменён владельцем.",
            "quotes": [{"paragraph": paragraph, "text": current}],
            "found_by": "owner",
            "status": "approved",
            "answer": "edit",
            "history": [],
            "options": [],
        }
        rows.append(existing)
    else:
        existing.setdefault("history", []).append(
            {"answer": existing.get("answer"), "value": existing.get("value"), "status": existing.get("status")}
        )
    existing["value"] = edited
    existing["reason"] = existing.get("reason") or ""
    save_decisions(document_dir, rows)
    mark_needs_rebuild(document_dir)
    return {"ok": True, "changed": True, "id": existing["id"]}


def open_count(rows: list[dict[str, Any]]) -> int:
    return sum(
        1
        for row in rows
        if row.get("status") in {"proposed", "deferred"}
    )


def ensure_questions(
    document_dir: Path,
    elements: list[dict[str, Any]],
    links: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    existing = load_decisions(document_dir)
    refresh_quotes(existing, elements)
    reject_stale_ai(existing, elements)
    found = find_questions(elements, links or [])
    found.extend(_synonym_conflicts(document_dir))
    current: dict[tuple, dict[str, Any]] = {}
    for row in found:
        current.setdefault(_stable_key(row), row)
    kept: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for row in existing:
        key = _stable_key(row)
        if _closed(row):
            kept.append(row)
            seen.add(key)
            continue
        if row.get("found_by") not in {None, "program"}:
            kept.append(row)
            seen.add(key)
            continue
        fresh = current.get(key)
        if fresh is None or key in seen:
            continue
        _apply_found(row, fresh)
        kept.append(row)
        seen.add(key)
    assign_missing_ids(kept)
    next_id = _next_id(kept)
    for row in found:
        key = _stable_key(row)
        if key in seen:
            continue
        row["id"] = f"C-{next_id:03d}"
        next_id += 1
        kept.append(row)
        seen.add(key)
    save_decisions(document_dir, kept)
    return kept


def _synonym_conflicts(document_dir: Path) -> list[dict[str, Any]]:
    from trag_prep.glossary import load_entries, synonym_conflicts

    rows = []
    for item in synonym_conflicts(load_entries(document_dir)):
        terms = item["terms"]
        variant = item["variant"]
        rows.append(
            {
                "type": "synonym_conflict",
                "target": variant,
                "question": f"Вариант «{variant}» указан у двух терминов: {terms[0]} и {terms[1]}.",
                "quotes": [],
                "found_by": "program",
                "status": "proposed",
                "answer": "",
                "history": [],
                "options": [
                    f"Оставить у «{terms[0]}»",
                    f"Оставить у «{terms[1]}»",
                    "Убрать у обоих",
                    "Объединить термины",
                ],
            }
        )
    return rows


def find_questions(elements: list[dict[str, Any]], links: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    rows.extend(_untitled(elements))
    rows.extend(_loose_text(elements))
    rows.extend(_joined(elements))
    rows.extend(_quotes(elements))
    rows.extend(_near_duplicates(elements))
    rows.extend(_number_conflicts(elements))
    rows.extend(_references(elements))
    rows.extend(_missing_docs(links))
    rows.extend(_by_term(links, elements))
    return rows


MARK = " (документ отсутствует в базе знаний)"


def apply_text_edits(elements: list[dict[str, Any]], decisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {str(element.get("id")): element for element in elements}
    for row in decisions:
        if row.get("status") != "approved" or row.get("answer") != "edit":
            continue
        if _term_link(row):
            continue
        paragraph = decision_paragraph(row, elements)
        text = row.get("value")
        if not paragraph or text is None or paragraph not in by_id:
            continue
        element = by_id[paragraph]
        edited = str(text)
        current = str(element.get("text") or "")
        fragment = str(row.get("before") or "")
        if fragment:
            if fragment not in current:
                continue
            edited = current.replace(fragment, edited, 1)
        elif row.get("found_by") == "ai":
            continue
        if current == edited:
            element["owner_edit"] = True
            continue
        label = "ai" if row.get("found_by") == "ai" else "owner"
        element.setdefault("changes", []).append(
            {"rule": label, "kind": "edit", "before": current, "after": edited}
        )
        element["text"] = edited
        element["owner_edit"] = True
    return elements


def decision_paragraph(row: dict[str, Any], elements: list[dict[str, Any]]) -> str:
    for quote in row.get("quotes") or []:
        paragraph = str(quote.get("paragraph") or "")
        if paragraph:
            return paragraph
    target = str(row.get("target") or "")
    from trag_prep.extract import is_paragraph_id

    if is_paragraph_id(target):
        return target
    needle = ""
    quotes = row.get("quotes") or []
    if quotes:
        needle = str(quotes[0].get("text") or "")
    if not needle:
        return ""
    for element in elements:
        if needle in str(element.get("text") or ""):
            return str(element.get("id") or "")
    return ""


def apply_link_decisions(links: list[dict[str, Any]], decisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Подтверждает, снимает или переназначает ссылку, найденную по названию раздела."""
    chosen = {
        str(row.get("target") or ""): row
        for row in decisions
        if _term_link(row) and row.get("status") == "approved" and row.get("target")
    }
    applied: list[dict[str, Any]] = []
    for link in links:
        if link.get("kind") != "by_term":
            applied.append(link)
            continue
        row = chosen.get(str(link.get("target") or ""))
        if row is None:
            applied.append(link)
            continue
        value = str(row.get("value") or "")
        if value == "Это не ссылка" or row.get("answer") == "reject":
            continue
        updated = dict(link)
        if row.get("answer") == "custom" and value and value not in {"Верно", "Другой раздел", "Это не ссылка"}:
            updated["target"] = value
        updated["confirmed"] = True
        applied.append(updated)
    return applied


def _term_link(row: dict[str, Any]) -> bool:
    return row.get("type") == "link" and "Верно" in (row.get("options") or [])


def apply_external_marks(elements: list[dict[str, Any]], decisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    targets = [
        str(row.get("target") or "")
        for row in decisions
        if row.get("status") == "approved" and row.get("answer") == "external" and row.get("target")
    ]
    for element in elements:
        text = element.get("text") or ""
        marked = text
        for target in sorted(set(targets), key=len, reverse=True):
            marked = _mark_target(marked, target)
        if marked == text:
            continue
        element.setdefault("changes", []).append(
            {"rule": "T-20", "kind": "mark", "before": text, "after": marked}
        )
        element["text"] = marked
    return elements


def _mark_target(text: str, target: str) -> str:
    if not target:
        return text
    pattern = re.compile(re.escape(target), re.IGNORECASE)
    parts: list[str] = []
    cursor = 0
    for match in pattern.finditer(text):
        parts.append(text[cursor:match.end()])
        tail = text[match.end():]
        if not tail.startswith(MARK):
            parts.append(MARK)
        cursor = match.end()
    parts.append(text[cursor:])
    return "".join(parts)


def approved_titles(rows: list[dict[str, Any]]) -> dict[str, str]:
    titles: dict[str, str] = {}
    for row in rows:
        if row.get("type") != "title" or row.get("status") != "approved":
            continue
        if row.get("answer") in {"keep", "defer"}:
            continue
        value = str(row.get("value") or "").strip()
        if not value or _title_repeats_paragraph(row, value):
            continue
        titles[str(row.get("target"))] = value
    return titles


def _title_repeats_paragraph(row: dict[str, Any], value: str) -> bool:
    quotes = [str(item.get("text") or "").strip() for item in row.get("quotes") or []]
    folded = " ".join(value.casefold().split())
    return any(folded and folded == " ".join(quote.casefold().split()) for quote in quotes)


def _untitled(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for element in elements:
        if element.get("kind") not in {"item", "lead_in"} or not element.get("number"):
            continue
        rows.append(
            _card(
                "title",
                str(element["number"]),
                "У пункта нет краткого названия. Как его назвать?",
                element,
            )
        )
    return rows


def _loose_text(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for element in elements:
        if element.get("unrecognized"):
            rows.append(
                _card(
                    "group",
                    element["id"],
                    "Текст не входит ни в один параграф. Куда его поместить?",
                    element,
                )
            )
    return rows


def _joined(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for element in elements:
        if element.get("joined"):
            card = _card(
                "line",
                str(element.get("number") or element["id"]),
                "Строка продолжения присоединена к предыдущей. Оставить склейку?",
                element,
            )
            card["parts"] = list(element.get("parts") or [])
            rows.append(card)
    return rows


def _quotes(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for element in elements:
        text = element.get("text") or ""
        if quotes_unbalanced(text):
            rows.append(
                _card(
                    "edit",
                    str(element.get("number") or element["id"]),
                    "В абзаце несогласованные или незакрытые кавычки. Как оставить текст?",
                    element,
                )
            )
    return rows


def _near_duplicates(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sentences: list[tuple[dict[str, Any], str, set[str]]] = []
    for element in elements:
        for sentence in _SENTENCE_RE.findall(element.get("text") or ""):
            clean = sentence.strip()
            words = set(_WORD_RE.findall(clean.lower()))
            if len(clean) >= 40 and len(words) >= 6:
                sentences.append((element, clean, words))
    rows = []
    seen: set[tuple[str, str]] = set()
    for index, (left_el, left, left_words) in enumerate(sentences):
        for right_el, right, right_words in sentences[index + 1 :]:
            if left == right:
                continue
            union = left_words | right_words
            if not union:
                continue
            score = len(left_words & right_words) / len(union)
            diff = left_words ^ right_words
            if score < 0.72 or not (1 <= len(diff) <= 6):
                continue
            key = tuple(sorted((left, right)))
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "type": "conflict",
                    "target": str(left_el.get("number") or left_el["id"]),
                    "question": "Две почти одинаковые фразы отличаются отдельными словами. Как верно?",
                    "quotes": [
                        {"paragraph": left_el["id"], "text": left},
                        {"paragraph": right_el["id"], "text": right},
                    ],
                    "found_by": "program",
                    "answer": None,
                    "value": None,
                    "reason": None,
                    "status": "proposed",
                    "history": [],
                    "options": [],
                }
            )
    return rows


def _number_conflicts(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    prepared = []
    for element in elements:
        text = element.get("text") or ""
        words = tuple(sorted(set(_WORD_RE.findall(_NUMBER_RE.sub(" ", text).lower()))))
        numbers = tuple(_NUMBER_RE.findall(text))
        if len(words) >= 5 and numbers:
            prepared.append((element, words, numbers, text))
    for index, (left_el, left_words, left_nums, left_text) in enumerate(prepared):
        for right_el, right_words, right_nums, right_text in prepared[index + 1 :]:
            if left_words == right_words and left_nums != right_nums:
                rows.append(
                    {
                        "type": "conflict",
                        "target": str(left_el.get("number") or left_el["id"]),
                        "question": "В похожих фразах указаны разные числа. Как верно?",
                        "quotes": [
                            {"paragraph": left_el["id"], "text": left_text},
                            {"paragraph": right_el["id"], "text": right_text},
                        ],
                        "found_by": "program",
                        "answer": None,
                        "value": None,
                        "reason": None,
                        "status": "proposed",
                        "history": [],
                        "options": [],
                    }
                )
    return rows


def _references(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    pattern = re.compile(r"см\.\s*п\.\s*[А-ЯA-Z]", re.IGNORECASE)
    for element in elements:
        text = element.get("text") or ""
        if pattern.search(text):
            rows.append(
                _card(
                    "link",
                    str(element.get("number") or element["id"]),
                    "Отсылка к шагу непонятна вне документа. Заменить её дословным фрагментом?",
                    element,
                )
            )
    return rows


def _missing_docs(links: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    seen: set[str] = set()
    for link in links:
        if link.get("kind") != "external" or not link.get("missing"):
            continue
        target = str(link.get("target"))
        if target in seen:
            continue
        seen.add(target)
        rows.append(
            {
                "type": "link",
                "target": target,
                "question": "Документа нет в базе. Добавить пометку об отсутствии?",
                "quotes": [{"paragraph": "", "text": target}],
                "found_by": "program",
                "answer": None,
                "value": None,
                "reason": None,
                "status": "proposed",
                "history": [],
                "options": [],
            }
        )
    return rows


def _by_term(links: list[dict[str, Any]], elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    seen: set[str] = set()
    for link in links:
        if link.get("kind") != "by_term":
            continue
        target = str(link.get("target"))
        if target in seen:
            continue
        seen.add(target)
        quote = str(link.get("quote") or link.get("label") or "")
        paragraph, text = _quote_place(elements, quote)
        rows.append(
            {
                "type": "link",
                "target": target,
                "question": "Ссылка найдена по названию раздела. Она верна?",
                "quotes": [{"paragraph": paragraph, "text": text or quote}],
                "found_by": "program",
                "answer": None,
                "value": None,
                "reason": None,
                "status": "proposed",
                "history": [],
                "options": ["Верно", "Другой раздел", "Это не ссылка"],
            }
        )
    return rows


def _quote_place(elements: list[dict[str, Any]], quote: str) -> tuple[str, str]:
    if not quote:
        return "", ""
    for element in elements:
        text = str(element.get("text") or "")
        if element.get("kind") == "heading":
            continue
        if quote in text or text in quote:
            return str(element.get("id") or ""), text
    for element in elements:
        text = str(element.get("text") or "")
        if quote in text:
            return str(element.get("id") or ""), text
    return "", quote


def _card(kind: str, target: str, question: str, element: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": kind,
        "target": target,
        "question": question,
        "quotes": [{"paragraph": element["id"], "text": element.get("text") or ""}],
        "found_by": "program",
        "answer": None,
        "value": None,
        "reason": None,
        "status": "proposed",
        "history": [],
        "options": [],
    }


def reject_stale_ai(rows: list[dict[str, Any]], elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Снимает открытое предложение ИИ, если фрагмент уже исчез из текущего абзаца."""
    texts = {str(element.get("id")): str(element.get("text") or "") for element in elements}
    for row in rows:
        if row.get("found_by") != "ai" or row.get("status") not in {"proposed", "deferred"}:
            continue
        fragment = str(row.get("before") or "")
        paragraph = decision_paragraph(row, elements)
        current = texts.get(paragraph, "")
        if fragment and current and fragment not in current:
            row.setdefault("history", []).append(
                {"answer": row.get("answer"), "value": row.get("value"), "status": row.get("status")}
            )
            row["status"] = "rejected"
            row["note"] = "Абзац уже изменён. Предложение относилось к прежнему тексту."
    return rows


def refresh_quotes(rows: list[dict[str, Any]], elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {str(element.get("id")): element for element in elements}
    texts = {element_id: str(element.get("text") or "") for element_id, element in by_id.items()}
    for row in rows:
        for quote in row.get("quotes") or []:
            paragraph = str(quote.get("paragraph") or "")
            fragment = str(row.get("before") or "")
            if fragment and paragraph and paragraph in texts:
                current = texts[paragraph]
                after = str(row.get("value") or "")
                if fragment in current:
                    quote["text"] = fragment
                elif after and after in current:
                    quote["text"] = after
                else:
                    quote["text"] = current
                continue
            if paragraph and paragraph in texts:
                quote["text"] = texts[paragraph]
                continue
            old = str(quote.get("text") or "")
            found = next((element_id for element_id, text in texts.items() if old and old in text), "")
            if found:
                quote["paragraph"] = found
                quote["text"] = texts[found]
                if row.get("target") == paragraph:
                    row["target"] = found
        _refresh_parts(row, by_id)
    return rows


def _refresh_parts(row: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> None:
    if row.get("type") != "line":
        return
    paragraph = ""
    quotes = row.get("quotes") or []
    if quotes:
        paragraph = str(quotes[0].get("paragraph") or "")
    element = by_id.get(paragraph) or by_id.get(str(row.get("target") or ""))
    if element and element.get("joined") and element.get("parts"):
        row["parts"] = list(element["parts"])
        return
    row.pop("parts", None)


def _apply_found(row: dict[str, Any], fresh: dict[str, Any]) -> None:
    row["target"] = fresh.get("target")
    row["question"] = fresh.get("question")
    row["quotes"] = fresh.get("quotes") or []
    if fresh.get("options"):
        row["options"] = fresh["options"]
    if fresh.get("parts"):
        row["parts"] = list(fresh["parts"])
    else:
        row.pop("parts", None)


def _closed(row: dict[str, Any]) -> bool:
    return row.get("status") in {"approved", "rejected"}


def _stable_key(row: dict[str, Any]) -> tuple:
    quotes = row.get("quotes") or []
    paragraphs = tuple(str(item.get("paragraph") or "") for item in quotes)
    if row.get("type") == "line":
        paragraph = next((item for item in paragraphs if item), str(row.get("target") or ""))
        return (row.get("type"), row.get("question"), paragraph)
    if row.get("type") == "link" and row.get("target"):
        return (row.get("type"), row.get("question"), str(row.get("target")))
    if any(paragraphs):
        return (row.get("type"), row.get("question"), paragraphs)
    texts = tuple(str(item.get("text") or "") for item in quotes)
    return (row.get("type"), row.get("question"), str(row.get("target") or ""), texts)


def _next_id(rows: list[dict[str, Any]]) -> int:
    numbers = []
    for row in rows:
        match = re.search(r"(\d+)$", str(row.get("id") or ""))
        if match:
            numbers.append(int(match.group(1)))
    return (max(numbers) + 1) if numbers else 1
