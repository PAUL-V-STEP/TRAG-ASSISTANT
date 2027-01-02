"""Глоссарий документа: настройки и записи. В текст попадают только approved."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from trag_prep.io_text import write_text
from trag_prep.profiles import load_document, load_profile, load_yaml, profile_dir

ABBR_MODES = ("none", "abbr", "both")
DEFAULTS = {
    "use_glossary": True,
    "prepare_file": True,
    "abbr_mode": "both",
    "replace_synonyms": False,
}


def load_settings(document_dir: Path) -> dict[str, Any]:
    document = load_document(document_dir)
    profile = load_profile(str(document["profile"]))
    merged = dict(DEFAULTS)
    for source in (profile.get("glossary") or {}, document.get("glossary") or {}):
        if isinstance(source, dict):
            merged.update(source)
    merged["abbr_mode"] = _abbr_mode(merged.get("abbr_mode"))
    merged.pop("add_section", None)
    return merged


def _abbr_mode(value: Any) -> str:
    mode = str(value or "both")
    return mode if mode in ABBR_MODES else "both"


_WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z0-9-]+")
_TOKEN_CHAR_RE = re.compile(r"[0-9A-Za-zА-Яа-яЁё-]")
_ADJ_POS = {"ADJF", "PRTF"}
_MORPH = None


def term_key(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def lemma_key(value: Any) -> str:
    return _lemma_key(str(value or ""))


@lru_cache(maxsize=None)
def _lemma_key(value: str) -> str:
    parts: list[str] = []
    for word in _WORD_RE.findall(value):
        for piece in word.split("-"):
            if not piece:
                continue
            if re.search(r"[A-Za-z0-9]", piece):
                parts.append(piece.casefold())
                continue
            parts.append(_morph().parse(piece)[0].normal_form.casefold().replace("ё", "е"))
    return " ".join(parts)


def nominative_term(text: str) -> str:
    return singular_term(_nominative_case(text))


def singular_term(text: str, hints: list[Any] | None = None) -> str:
    source = str(text or "").strip()
    hinted = _singular_hint(source, hints or [])
    if hinted:
        return hinted
    words = _WORD_RE.findall(source)
    if not words:
        return source
    noun_i = _head_noun_index(words)
    if noun_i is not None:
        return _singular_noun_head(source, words, noun_i)
    return _singular_adj_head(source, words, hints or [])


def _nominative_case(text: str) -> str:
    source = str(text or "").strip()
    words = _WORD_RE.findall(source)
    if not words:
        return source
    noun_i = _head_noun_index(words)
    if noun_i is None:
        return source
    nouns = _noun_parses(words[noun_i])
    adjs = [(word, _adj_parses(word)) for word in words[:noun_i] if not _skip_word(word) and _adj_parses(word)]
    if adjs and any("nomn" in parse.tag for parse in adjs[0][1]) and not any(_agrees(parse, nouns[0]) for parse in adjs[0][1]):
        return source
    nomn_nouns = [parse for parse in nouns if "nomn" in parse.tag]
    if nouns[0].tag.case == "nomn" and all(any("nomn" in parse.tag and _agrees(parse, nouns[0]) for parse in parses) for _, parses in adjs):
        return source
    if nomn_nouns and nouns[0].tag.case == "nomn" and not adjs:
        return source
    plural = next((parse for parse in nouns if "nomn" in parse.tag and parse.tag.number == "plur"), None)
    if plural and _same_word(plural.word, _head_piece(words[noun_i])) and not _mass_noun(plural, noun_i + 1 < len(words)):
        if not adjs or all(any("nomn" in parse.tag and parse.tag.number == "plur" for parse in parses) for _, parses in adjs):
            return source
    noun = nouns[0]
    number = noun.tag.number or "sing"
    gender = noun.tag.gender
    replacement = {words[noun_i]: _shaped(words[noun_i], _replace_head_piece(words[noun_i], _inflect_nom(noun, number)))}
    for word, parses in adjs:
        chosen = next((parse for parse in parses if _agrees(parse, noun)), parses[0])
        replacement[word] = _shaped(word, _inflect_nom(chosen, number, gender))
    return _WORD_RE.sub(lambda match: replacement.get(match.group(0), match.group(0)), source)


def normalize_glossary_row(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    original = str(item.get("canonical") or "").strip()
    hints = [original, *(item.get("variants") or [])]
    normal = singular_term(_nominative_case(original), hints)
    item["canonical"] = normal or original
    variants = list(item.get("variants") or [])
    if original and term_key(original) != term_key(item["canonical"]) and original not in variants:
        variants.append(original)
    item["variants"] = variants
    return item


def _head_noun_index(words: list[str]) -> int | None:
    noun_i = next(
        (
            index
            for index, word in enumerate(words)
            if not _skip_word(word) and _noun_parses(word) and not _adj_parses(word)
        ),
        None,
    )
    if noun_i is None or noun_i == 0:
        return noun_i
    head_adj = any("nomn" in parse.tag and parse.tag.number == "plur" for parse in _adj_parses(words[0]))
    noun_nomn = any("nomn" in parse.tag for parse in _noun_parses(words[noun_i]))
    if head_adj and not noun_nomn:
        return None
    return noun_i


def _plural_head(text: str) -> bool:
    words = _WORD_RE.findall(str(text or ""))
    noun_i = _head_noun_index(words)
    if noun_i is not None:
        return any("nomn" in parse.tag and parse.tag.number == "plur" and _same_word(parse.word, _head_piece(words[noun_i])) for parse in _noun_parses(words[noun_i]))
    if not words:
        return False
    return any("nomn" in parse.tag and parse.tag.number == "plur" for parse in _adj_parses(words[0]))


def _head_piece(word: str) -> str:
    return word.split("-")[-1]


def _singular_hint(source: str, hints: list[Any]) -> str:
    if not _plural_head(source):
        return ""
    source_key = lemma_key(source)
    for hint in hints:
        text = str(hint or "").strip()
        if text and lemma_key(text) == source_key and _singular_nominative(text) and term_key(text) != term_key(source):
            return text
    return ""


def _singular_nominative(text: str) -> bool:
    words = _WORD_RE.findall(str(text or ""))
    noun_i = _head_noun_index(words)
    if noun_i is not None:
        parse = _best_surface_parse(_head_piece(words[noun_i]), "NOUN")
        return bool(parse and "nomn" in parse.tag and parse.tag.number == "sing")
    if not words:
        return False
    parse = _best_surface_parse(words[0], "ADJF")
    return bool(parse and "nomn" in parse.tag and parse.tag.number == "sing")


def _best_surface_parse(word: str, pos: str) -> Any | None:
    piece = _head_piece(word)
    parses = [
        parse
        for parse in _morph().parse(piece)
        if parse.tag.POS == pos and _same_word(parse.word, piece)
    ]
    return parses[0] if parses else None


def _singular_noun_head(source: str, words: list[str], noun_i: int) -> str:
    piece = _head_piece(words[noun_i])
    nouns = _noun_parses(words[noun_i])
    if any("Pltm" in parse.tag for parse in nouns):
        return source
    plural = next((parse for parse in nouns if "nomn" in parse.tag and parse.tag.number == "plur" and _same_word(parse.word, piece)), None)
    if plural is None:
        return source
    singular = plural.inflect({"nomn", "sing"})
    if singular is None or _same_word(singular.word, piece):
        return source
    gender = singular.tag.gender or plural.tag.gender
    replacement = {words[noun_i]: _shaped(words[noun_i], _replace_head_piece(words[noun_i], singular.word))}
    for word in words[:noun_i]:
        parses = _adj_parses(word)
        if not parses or _skip_word(word):
            continue
        if not any("nomn" in parse.tag and parse.tag.number == "plur" for parse in parses):
            continue
        chosen = next((parse for parse in parses if parse.tag.number == "plur"), parses[0])
        replacement[word] = _shaped(word, _inflect_nom(chosen, "sing", gender))
    return _WORD_RE.sub(lambda match: replacement.get(match.group(0), match.group(0)), source)


def _replace_head_piece(word: str, piece: str) -> str:
    if "-" not in word:
        return piece
    head, _, _tail = word.rpartition("-")
    return f"{head}-{piece}"


def _singular_adj_head(source: str, words: list[str], hints: list[Any]) -> str:
    head = words[0]
    parses = [parse for parse in _adj_parses(head) if "nomn" in parse.tag and parse.tag.number == "plur"]
    if not parses:
        return source
    gender = _hint_gender(source, hints) or "femn"
    chosen = parses[0]
    singular = _inflect_nom(chosen, "sing", gender)
    if not singular or _same_word(singular, head):
        return source
    replacement = {head: _shaped(head, singular)}
    return _WORD_RE.sub(lambda match: replacement.get(match.group(0), match.group(0)), source)


def _hint_gender(source: str, hints: list[Any]) -> str | None:
    source_key = lemma_key(source)
    for hint in hints:
        text = str(hint or "").strip()
        words = _WORD_RE.findall(text)
        if not words or lemma_key(text) != source_key:
            continue
        for parse in _adj_parses(words[0]):
            if "nomn" in parse.tag and parse.tag.number == "sing" and parse.tag.gender:
                return parse.tag.gender
    return None


def _morph():
    global _MORPH
    if _MORPH is None:
        import pymorphy3
        _MORPH = pymorphy3.MorphAnalyzer()
    return _MORPH


def _skip_word(word: str) -> bool:
    return bool(re.search(r"[A-Za-z0-9]", word) or (word.isupper() and len(word) <= 6))


def _noun_parses(word: str) -> list[Any]:
    piece = _head_piece(word)
    rows = [parse for parse in _morph().parse(piece) if parse.tag.POS == "NOUN" and "Surn" not in parse.tag]
    plural_only = [
        parse
        for parse in rows
        if "Pltm" in parse.tag and "nomn" in parse.tag and _same_word(parse.word, piece)
    ]
    if plural_only:
        return plural_only
    plain = [parse for parse in rows if "Pltm" not in parse.tag]
    return plain or rows


def _adj_parses(word: str) -> list[Any]:
    return [parse for parse in _morph().parse(_head_piece(word)) if parse.tag.POS in _ADJ_POS]


def _agrees(left: Any, right: Any) -> bool:
    if left.tag.number != right.tag.number:
        return False
    if left.tag.number == "plur":
        return True
    return not left.tag.gender or not right.tag.gender or left.tag.gender == right.tag.gender


def _inflect_nom(parse: Any, number: str, gender: str | None = None) -> str:
    grams = {"nomn", number}
    if gender and number != "plur" and parse.tag.POS in _ADJ_POS:
        grams.add(gender)
    inflected = parse.inflect(grams)
    return inflected.word if inflected else parse.normal_form


def _same_word(left: str, right: str) -> bool:
    return left.casefold().replace("ё", "е") == right.casefold().replace("ё", "е")


def _mass_noun(parse: Any, has_tail: bool) -> bool:
    lemma = parse.normal_form.replace("ё", "е")
    if lemma in {"гидрожидкость", "жидкость", "система", "коробка"}:
        return True
    return parse.tag.gender == "neut" and not has_tail


def _shaped(source: str, value: str) -> str:
    text = value
    if "ё" not in source and "Ё" not in source:
        text = text.replace("ё", "е").replace("Ё", "Е")
    if source.isupper():
        return text.upper()
    if source[:1].isupper():
        return text[:1].upper() + text[1:]
    return text


def _merge_list(current: list[Any], incoming: list[Any]) -> list[Any]:
    result = list(current or [])
    seen = {term_key(item) for item in result if term_key(item)}
    for item in incoming or []:
        key = term_key(item)
        if key and key not in seen:
            result.append(item)
            seen.add(key)
    return result


def looks_like_abbreviation(name: Any, row: dict[str, Any] | None = None) -> bool:
    text = " ".join(str(name or "").split())
    if not text:
        return False
    if row and term_key(text) in {term_key(item) for item in (row.get("abbr") or [])}:
        return True
    compact = text.replace(" ", "").replace("-", "")
    if len(compact) < 2 or len(text.replace(" ", "")) > 12:
        return False
    letters = [char for char in compact if char.isalpha()]
    if not letters or any(char.islower() for char in letters):
        return False
    return all(char.isalnum() or char == "-" for char in text.replace(" ", ""))


def name_repetitions(name: Any, cleaned: list[dict[str, Any]]) -> int:
    needle = lemma_key(name) or term_key(name)
    width = len(_WORD_RE.findall(str(name or "")))
    if not needle or width <= 0:
        return 0
    total = 0
    for row in cleaned:
        tokens = _WORD_RE.findall(str(row.get("text") or ""))
        for index in range(0, len(tokens) - width + 1):
            piece = " ".join(tokens[index : index + width])
            if (lemma_key(piece) or term_key(piece)) == needle:
                total += 1
    return total


def choose_pair_base(
    left: dict[str, Any],
    right: dict[str, Any],
    cleaned: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    left_abbr = looks_like_abbreviation(left.get("canonical"), left)
    right_abbr = looks_like_abbreviation(right.get("canonical"), right)
    if left_abbr != right_abbr:
        return (right, left) if left_abbr else (left, right)
    left_count = name_repetitions(left.get("canonical"), cleaned)
    right_count = name_repetitions(right.get("canonical"), cleaned)
    if left_count != right_count:
        return (left, right) if left_count > right_count else (right, left)
    left_name = str(left.get("canonical") or "")
    right_name = str(right.get("canonical") or "")
    if len(left_name) != len(right_name):
        return (left, right) if len(left_name) > len(right_name) else (right, left)
    return left, right


def merge_same_terms(keep: dict[str, Any], drop: dict[str, Any]) -> dict[str, Any]:
    keep_name = str(keep.get("canonical") or "").strip()
    drop_name = str(drop.get("canonical") or "").strip()
    keep["abbr"] = _merge_list(keep.get("abbr") or [], drop.get("abbr") or [])
    keep["variants"] = _merge_list(keep.get("variants") or [], drop.get("variants") or [])
    keep["do_not_merge"] = _merge_list(keep.get("do_not_merge") or [], drop.get("do_not_merge") or [])
    if drop_name and term_key(drop_name) != term_key(keep_name):
        if looks_like_abbreviation(drop_name, drop) or looks_like_abbreviation(drop_name, keep):
            keep["abbr"] = _merge_list(keep.get("abbr") or [], [drop_name])
            keep["variants"] = [item for item in (keep.get("variants") or []) if term_key(item) != term_key(drop_name)]
        else:
            keep["variants"] = _merge_list(keep.get("variants") or [], [drop_name])
    keep["variants"] = [item for item in (keep.get("variants") or []) if term_key(item) != term_key(keep_name)]
    if keep.get("status") != "approved" and drop.get("status") == "approved":
        keep["status"] = "approved"
    if not keep.get("node") and drop.get("node"):
        keep["node"] = drop.get("node")
    if drop.get("replace_in_text"):
        keep["replace_in_text"] = True
    if drop.get("filter_keep"):
        keep["filter_keep"] = True
    return keep


def merge_entry(current: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    current["abbr"] = _merge_list(current.get("abbr") or [], incoming.get("abbr") or [])
    current["variants"] = _merge_list(current.get("variants") or [], incoming.get("variants") or [])
    current["do_not_merge"] = _merge_list(current.get("do_not_merge") or [], incoming.get("do_not_merge") or [])
    incoming_name = str(incoming.get("canonical") or "").strip()
    current_name = str(current.get("canonical") or "").strip()
    if incoming_name and term_key(incoming_name) != term_key(current_name):
        if _plural_head(current_name) and not _plural_head(incoming_name):
            current["variants"] = _merge_list(current.get("variants") or [], [current_name])
            current["canonical"] = incoming_name
        else:
            current["variants"] = _merge_list(current.get("variants") or [], [incoming_name])
    if current.get("status") != "approved" and incoming.get("status") == "approved":
        current["status"] = "approved"
    if not current.get("node") and incoming.get("node"):
        current["node"] = incoming.get("node")
    if incoming.get("replace_in_text"):
        current["replace_in_text"] = True
    if incoming.get("filter_keep"):
        current["filter_keep"] = True
    return current


def merge_entries(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    for row in rows:
        item = normalize_glossary_row(row)
        name = str(item.get("canonical") or "").strip()
        if not name:
            continue
        key = lemma_key(name) or term_key(name)
        if key in index:
            merge_entry(index[key], item)
            continue
        item["canonical"] = name
        item["abbr"] = list(item.get("abbr") or [])
        item["variants"] = list(item.get("variants") or [])
        item.pop("query_variants", None)
        item.pop("query_status", None)
        item["do_not_merge"] = list(item.get("do_not_merge") or [])
        merged.append(item)
        index[key] = item
    return merged


def load_entries(document_dir: Path) -> list[dict[str, Any]]:
    document = load_document(document_dir)
    rows = []
    for path in (profile_dir(str(document["profile"])) / "glossary.yaml", document_dir / "glossary.yaml"):
        data = load_yaml(path) or []
        if isinstance(data, list):
            rows.extend(data)
    return merge_entries(rows)


def save_entries(document_dir: Path, rows: list[dict[str, Any]]) -> None:
    write_text(document_dir / "glossary.yaml", yaml.safe_dump(merge_entries(rows), allow_unicode=True, sort_keys=False))


def save_settings(document_dir: Path, settings: dict[str, Any]) -> dict[str, Any]:
    document = load_document(document_dir)
    current = dict(document.get("glossary") or {})
    for key in ("use_glossary", "prepare_file", "replace_synonyms"):
        if key in settings:
            current[key] = bool(settings[key])
    current.pop("add_section", None)
    if "abbr_mode" in settings:
        current["abbr_mode"] = _abbr_mode(settings.get("abbr_mode"))
    if "min_uses" in settings:
        current["min_uses"] = max(0, int(settings.get("min_uses") or 0))
    for key in ("keep_if_abbr", "keep_if_variants", "apply_filter"):
        if key in settings:
            current[key] = bool(settings[key])
    document["glossary"] = current
    write_text(document_dir / "document.yaml", yaml.safe_dump(document, allow_unicode=True, sort_keys=False))
    return load_settings(document_dir)


def approved_entries(document_dir: Path) -> list[dict[str, Any]]:
    settings = load_settings(document_dir)
    if not settings.get("use_glossary"):
        return []
    return [row for row in load_entries(document_dir) if row.get("status") == "approved"]


def abbreviation_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in entries:
        canonical = " ".join(str(row.get("canonical") or "").split())
        if not canonical:
            continue
        abbrs: list[str] = []
        for raw in row.get("abbr") or []:
            abbr = " ".join(str(raw or "").split())
            key = term_key(abbr)
            if not abbr or key == term_key(canonical) or key in seen:
                continue
            seen.add(key)
            abbrs.append(abbr)
        if not abbrs:
            continue
        blocked = {term_key(item) for item in (row.get("do_not_merge") or []) if term_key(item)}
        names = [canonical]
        for raw in row.get("variants") or []:
            name = " ".join(str(raw or "").split())
            key = term_key(name)
            if name and key not in {term_key(item) for item in names} and key not in blocked:
                names.append(name)
        rows.append({"canonical": canonical, "abbrs": abbrs, "names": names, "blocked": blocked})
    rows.sort(key=lambda item: max(len(value) for value in item["names"] + item["abbrs"]), reverse=True)
    return rows


def apply_abbreviations_in_text(
    text: str,
    entries: list[dict[str, Any]],
    mode: str,
    *,
    upper: bool = False,
) -> str:
    if not text or not entries:
        return text
    spans = [(match.start(), match.end(), match.group()) for match in _WORD_RE.finditer(text)]
    if not spans:
        return text
    matches: list[tuple[int, int, str]] = []
    index = 0
    while index < len(spans):
        matched = _match_abbreviation_form(text, spans, index, entries)
        if matched is None:
            index += 1
            continue
        start, end, _found, consumed, _entry, _kind, _abbr = matched
        replacement = _abbreviation_replacement(text[start:end], matched_entry=matched, mode=mode, upper=upper)
        matches.append((start, end, replacement))
        index += consumed
    for start, end, replacement in reversed(matches):
        text = text[:start] + replacement + text[end:]
    return text


def apply_glossary_abbreviations(sections: list[dict[str, Any]], document_dir: Path) -> list[str]:
    settings = load_settings(document_dir)
    if not settings.get("use_glossary"):
        return []
    entries = abbreviation_entries(approved_entries(document_dir))
    if not entries:
        return []
    mode = _abbr_mode(settings.get("abbr_mode"))
    document = load_document(document_dir)
    designation = str(document.get("designation") or document.get("title") or "")
    notes: list[str] = []
    for section in sections:
        section["blocks"] = [dict(block) for block in (section.get("blocks") or [])]
        heading = str(section.get("heading") or "")
        changed = apply_abbreviations_in_text(heading, entries, mode, upper=True)
        if changed != heading:
            section["heading"] = changed
            notes.append(f"- {section.get('number') or 'заголовок'}: сокращения в заголовке")
        context = str(section.get("context") or "")
        if context:
            changed_context = _apply_context_abbreviations(context, designation, entries, mode)
            if changed_context != context:
                section["context"] = changed_context
                notes.append(f"- {section.get('number') or 'заголовок'}: сокращения в строке «Контекст:»")
        for block in section.get("blocks") or []:
            body = str(block.get("text") or "")
            changed_body = apply_abbreviations_in_text(body, entries, mode)
            if changed_body != body:
                block["text"] = changed_body
                _note_glossary_step(block, "abbreviation", body, changed_body)
                notes.append(f"- {block.get('id') or section.get('number') or 'абзац'}: сокращения в тексте абзаца")
    return notes


def record_glossary_texts(elements: list[dict[str, Any]], sections: list[dict[str, Any]]) -> None:
    by_id: dict[str, dict[str, Any]] = {}
    for section in sections:
        for block in section.get("blocks") or []:
            if block.get("id"):
                by_id[str(block["id"])] = block
    for element in elements:
        block = by_id.get(str(element.get("id") or ""))
        if block is None:
            continue
        current = str(element.get("text") or "")
        steps = list(block.get("glossary_steps") or [])
        if not steps:
            new = str(block.get("text") or "")
            if new == current:
                continue
            steps = [("abbreviation", current, new)]
        changed = False
        for kind, before, after in steps:
            if after == before:
                continue
            element.setdefault("changes", []).append(
                {"rule": "glossary", "kind": kind, "before": current, "after": after}
            )
            current = after
            changed = True
        if not changed:
            continue
        element["text"] = current
        element["glossary_edit"] = True


def apply_glossary_expansion(sections: list[dict[str, Any]], document_dir: Path) -> list[str]:
    notes: list[str] = []
    synonym_notes = apply_glossary_synonyms(sections, document_dir)
    abbreviation_notes = apply_glossary_abbreviations(sections, document_dir)
    if synonym_notes:
        notes.extend(["Синонимы:", *synonym_notes])
    if abbreviation_notes:
        if notes:
            notes.append("")
        notes.extend(["Сокращения:", *abbreviation_notes])
    return notes


def apply_glossary_synonyms(sections: list[dict[str, Any]], document_dir: Path) -> list[str]:
    settings = load_settings(document_dir)
    if not settings.get("use_glossary") or not settings.get("replace_synonyms"):
        return []
    entries = synonym_entries(approved_entries(document_dir))
    if not entries:
        return []
    document = load_document(document_dir)
    guards = _synonym_guards(document, approved_entries(document_dir))
    designation = str(document.get("designation") or document.get("title") or "")
    notes: list[str] = []
    for section in sections:
        section["blocks"] = [dict(block) for block in (section.get("blocks") or [])]
        heading = str(section.get("heading") or "")
        changed, heading_notes = replace_synonyms_in_text(heading, entries, guards, upper=True)
        if changed != heading:
            section["heading"] = changed
            notes.extend(f"- {section.get('number') or 'заголовок'}: {item}" for item in heading_notes)
        context = str(section.get("context") or "")
        if context:
            changed_context, context_notes = _replace_context_synonyms(context, designation, entries, guards)
            if changed_context != context:
                section["context"] = changed_context
                notes.extend(f"- {section.get('number') or 'заголовок'}: {item}" for item in context_notes)
        for block in section.get("blocks") or []:
            body = str(block.get("text") or "")
            changed_body, body_notes = replace_synonyms_in_text(body, entries, guards)
            if changed_body != body:
                block["text"] = changed_body
                _note_glossary_step(block, "synonym", body, changed_body)
                label = block.get("id") or section.get("number") or "абзац"
                notes.extend(f"- {label}: {item}" for item in body_notes)
    return notes


def apply_synonym_conflict(document_dir: Path, row: dict[str, Any], choice: str) -> None:
    variant = str(row.get("target") or "")
    key = lemma_key(variant) or term_key(variant)
    entries = load_entries(document_dir)
    terms = []
    for item in synonym_conflicts(entries):
        if (lemma_key(item["variant"]) or term_key(item["variant"])) == key:
            terms = item["terms"]
            break
    if not terms:
        return
    keep = ""
    if choice.startswith("Оставить у «") and choice.endswith("»"):
        keep = choice[len("Оставить у «"):-1]
    if choice == "Объединить термины" and len(terms) >= 2:
        first = next((item for item in entries if item.get("canonical") == terms[0]), None)
        second = next((item for item in entries if item.get("canonical") == terms[1]), None)
        if first and second:
            merge_entry(first, second)
            entries = [item for item in entries if item is not second]
            keep = terms[0]
    for item in entries:
        variants = []
        for raw in item.get("variants") or []:
            item_key = lemma_key(str(raw)) or term_key(str(raw))
            if item_key != key:
                variants.append(raw)
                continue
            if keep and item.get("canonical") == keep:
                variants.append(raw)
        item["variants"] = variants
    save_entries(document_dir, entries)


def synonym_conflicts(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    owners: dict[str, list[str]] = {}
    labels: dict[str, str] = {}
    for row in entries:
        if not row.get("replace_in_text"):
            continue
        canonical = " ".join(str(row.get("canonical") or "").split())
        if not canonical:
            continue
        for raw in row.get("variants") or []:
            variant = " ".join(str(raw or "").split())
            key = lemma_key(variant) or term_key(variant)
            if not variant or not key:
                continue
            labels.setdefault(key, variant)
            names = owners.setdefault(key, [])
            if canonical not in names:
                names.append(canonical)
    return [
        {"variant": labels[key], "terms": names}
        for key, names in owners.items()
        if len(names) > 1
    ]


def synonym_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    claimed: dict[str, str] = {}
    conflict: set[str] = set()
    rows: list[dict[str, Any]] = []
    for row in entries:
        if not row.get("replace_in_text"):
            continue
        canonical = " ".join(str(row.get("canonical") or "").split())
        if not canonical:
            continue
        canonical_key = lemma_key(canonical) or term_key(canonical)
        variants: list[str] = []
        seen: set[str] = set()
        for raw in row.get("variants") or []:
            variant = " ".join(str(raw or "").split())
            key = lemma_key(variant) or term_key(variant)
            if not variant or not key or key == canonical_key or key in seen:
                continue
            seen.add(key)
            variants.append(variant)
            owner = claimed.get(key)
            if owner and owner != canonical_key:
                conflict.add(key)
            else:
                claimed[key] = canonical_key
        if not variants:
            continue
        blocked = {lemma_key(item) or term_key(item) for item in (row.get("do_not_merge") or []) if term_key(item)}
        rows.append({"canonical": canonical, "variants": variants, "blocked": blocked})
    ready: list[dict[str, Any]] = []
    for row in rows:
        variants = [
            variant
            for variant in row["variants"]
            if (lemma_key(variant) or term_key(variant)) not in conflict
        ]
        if variants:
            ready.append({**row, "variants": variants})
    ready.sort(key=lambda item: max(len(_WORD_RE.findall(value)) for value in item["variants"]), reverse=True)
    return ready


def replace_synonyms_in_text(
    text: str,
    entries: list[dict[str, Any]],
    guards: dict[str, Any],
    *,
    upper: bool = False,
) -> tuple[str, list[str]]:
    if not text or not entries:
        return text, []
    spans = [(match.start(), match.end(), match.group()) for match in _WORD_RE.finditer(text)]
    if not spans:
        return text, []
    blocked_spans = _blocked_spans(text, guards)
    matches: list[tuple[int, int, str, str]] = []
    notes: list[str] = []
    index = 0
    while index < len(spans):
        matched = _match_synonym(text, spans, index, entries, blocked_spans)
        if matched is None:
            index += 1
            continue
        start, end, found, consumed, entry = matched
        replacement = _synonym_replacement(found, entry["canonical"], upper=upper)
        if not replacement or term_key(replacement) == term_key(found):
            index += consumed
            continue
        matches.append((start, end, replacement, found))
        notes.append(f"«{found}» → «{replacement}»")
        index += consumed
    for start, end, replacement, _found in reversed(matches):
        text = text[:start] + replacement + text[end:]
    return text, notes


def _note_glossary_step(block: dict[str, Any], kind: str, before: str, after: str) -> None:
    block.setdefault("glossary_steps", []).append((kind, before, after))


def _synonym_guards(document: dict[str, Any], entries: list[dict[str, Any]]) -> dict[str, Any]:
    phrases = [
        str(document.get("designation") or ""),
        str(document.get("title") or ""),
        *[str(item) for item in (document.get("missing_docs") or [])],
        *[str(item) for item in (document.get("protected") or [])],
    ]
    blocked = set()
    for row in entries:
        for item in row.get("do_not_merge") or []:
            key = lemma_key(item) or term_key(item)
            if key:
                blocked.add(key)
    return {"phrases": [item for item in phrases if item.strip()], "blocked": blocked}


def _blocked_spans(text: str, guards: dict[str, Any]) -> list[tuple[int, int]]:
    spans = _quoted_spans(text)
    folded = text.casefold()
    for phrase in guards.get("phrases") or []:
        needle = str(phrase).casefold()
        if not needle:
            continue
        start = 0
        while True:
            pos = folded.find(needle, start)
            if pos < 0:
                break
            spans.append((pos, pos + len(needle)))
            start = pos + max(1, len(needle))
    return spans


def _quoted_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start: int | None = None
    for index, char in enumerate(text):
        if char == "«":
            start = index
        elif char == "»" and start is not None:
            spans.append((start, index + 1))
            start = None
    return spans


def _overlaps(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(start < span_end and end > span_start for span_start, span_end in spans)


def _match_synonym(
    text: str,
    spans: list[tuple[int, int, str]],
    index: int,
    entries: list[dict[str, Any]],
    blocked_spans: list[tuple[int, int]],
) -> tuple[int, int, str, int, dict[str, Any]] | None:
    best: tuple[int, int, str, int, dict[str, Any]] | None = None
    for entry in entries:
        for variant in entry["variants"]:
            width = len(_WORD_RE.findall(variant))
            if width <= 0 or index + width > len(spans):
                continue
            window = spans[index:index + width]
            start, end = window[0][0], window[-1][1]
            if _overlaps(start, end, blocked_spans):
                continue
            found = text[start:end]
            found_key = lemma_key(found) or term_key(found)
            variant_key = lemma_key(variant) or term_key(variant)
            if not found_key or found_key != variant_key:
                continue
            if found_key in entry["blocked"]:
                continue
            candidate = (start, end, found, width, entry)
            if best is None or (end - start) > (best[1] - best[0]):
                best = candidate
    return best


def _synonym_replacement(found: str, canonical: str, *, upper: bool) -> str:
    if re.search(r"[A-Za-z0-9]", found):
        replacement = canonical
    else:
        grams = _phrase_case_number(found)
        if grams is None:
            return ""
        replacement = _inflect_phrase(canonical, grams[0], grams[1])
        if not replacement:
            return ""
    replacement = _recase_phrase(found, replacement)
    return replacement.upper() if upper else replacement


def _phrase_case_number(text: str) -> tuple[str, str] | None:
    words = _WORD_RE.findall(text)
    if not words:
        return None
    noun_i = _head_noun_index(words)
    if noun_i is not None:
        parse = _best_surface_parse(words[noun_i], "NOUN")
        if parse is not None and parse.tag.case and parse.tag.number:
            return str(parse.tag.case), str(parse.tag.number)
    parse = _morph().parse(_head_piece(words[-1]))[0]
    if parse.tag.case and parse.tag.number:
        return str(parse.tag.case), str(parse.tag.number)
    return None


def _inflect_phrase(phrase: str, case: str, number: str) -> str:
    words = _WORD_RE.findall(phrase)
    if not words:
        return ""
    noun_i = _head_noun_index(words)
    if noun_i is None:
        parse = _morph().parse(_head_piece(words[0]))[0]
        inflected = parse.inflect({case, number})
        if inflected is None:
            return ""
        return _shaped(words[0], inflected.word) if len(words) == 1 else ""
    nouns = _noun_parses(words[noun_i])
    if not nouns:
        return ""
    noun = next((parse for parse in nouns if "nomn" in parse.tag), nouns[0])
    inflected = noun.inflect({case, number})
    if inflected is None:
        return ""
    gender = noun.tag.gender
    replacement = {words[noun_i]: _shaped(words[noun_i], _replace_head_piece(words[noun_i], inflected.word))}
    for word in words[:noun_i]:
        parses = _adj_parses(word)
        if not parses or _skip_word(word):
            continue
        grams = {case, number}
        if gender and number != "plur":
            grams.add(gender)
        adjective = parses[0].inflect(grams)
        if adjective is None:
            return ""
        replacement[word] = _shaped(word, adjective.word)
    return _WORD_RE.sub(lambda match: replacement.get(match.group(0), match.group(0)), phrase)


def _recase_phrase(found: str, replacement: str) -> str:
    if not replacement:
        return replacement
    letters = [char for char in replacement if char.isalpha()]
    if letters and all(char.isupper() for char in letters):
        replacement = replacement.lower()
    if found.isupper():
        return replacement.upper()
    if found[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement[:1].lower() + replacement[1:]


def _replace_context_synonyms(
    context: str,
    designation: str,
    entries: list[dict[str, Any]],
    guards: dict[str, Any],
) -> tuple[str, list[str]]:
    prefix = "Контекст: "
    body = context[len(prefix):] if context.startswith(prefix) else context
    if designation and (body == designation or body.startswith(designation + " › ")):
        rest = body[len(designation):]
        changed, notes = replace_synonyms_in_text(rest, entries, guards)
        return prefix + designation + changed, notes
    changed, notes = replace_synonyms_in_text(body, entries, guards)
    return (prefix if context.startswith(prefix) else "") + changed, notes


def _apply_context_abbreviations(
    context: str,
    designation: str,
    entries: list[dict[str, Any]],
    mode: str,
) -> str:
    prefix = "Контекст: "
    body = context[len(prefix):] if context.startswith(prefix) else context
    if designation and (body == designation or body.startswith(designation + " › ")):
        rest = body[len(designation):]
        return prefix + designation + apply_abbreviations_in_text(rest, entries, mode)
    return (prefix if context.startswith(prefix) else "") + apply_abbreviations_in_text(body, entries, mode)


def _match_abbreviation_form(
    text: str,
    spans: list[tuple[int, int, str]],
    index: int,
    entries: list[dict[str, Any]],
) -> tuple[int, int, str, int, dict[str, Any], str, str] | None:
    best: tuple[int, int, str, int, dict[str, Any], str, str] | None = None
    for entry in entries:
        for name in entry["names"]:
            width = len(_WORD_RE.findall(name))
            if width <= 0 or index + width > len(spans):
                continue
            window = spans[index:index + width]
            found = text[window[0][0]:window[-1][1]]
            if term_key(found) in entry["blocked"]:
                continue
            if not _same_name(found, name):
                continue
            abbr, trailer_end = _abbr_trailer(text, window[-1][1], entry)
            end = trailer_end if trailer_end is not None else window[-1][1]
            consumed = _tokens_until(spans, index, end)
            candidate = (window[0][0], end, found, consumed, entry, "name", abbr)
            if best is None or (end - window[0][0]) > (best[1] - best[0]):
                best = candidate
        for abbr in entry["abbrs"]:
            width = len(_WORD_RE.findall(abbr))
            if width <= 0 or index + width > len(spans):
                continue
            window = spans[index:index + width]
            found = text[window[0][0]:window[-1][1]]
            if term_key(found) != term_key(abbr):
                continue
            trailer_end = _name_trailer(text, window[-1][1], entry)
            end = trailer_end if trailer_end is not None else window[-1][1]
            consumed = _tokens_until(spans, index, end)
            candidate = (window[0][0], end, found, consumed, entry, "abbr", abbr)
            if best is None or (end - window[0][0]) > (best[1] - best[0]):
                best = candidate
    return best


def _abbreviation_replacement(
    found: str,
    *,
    matched_entry: tuple[int, int, str, int, dict[str, Any], str, str],
    mode: str,
    upper: bool,
) -> str:
    _start, _end, name_or_abbr, _consumed, entry, kind, abbr = matched_entry
    canonical = str(entry["canonical"])
    shown_abbr = abbr.upper() if upper else abbr
    if mode == "none":
        if kind == "name" and "(" not in found and not _contains_abbr(found, entry):
            return found
        return _cased_name(canonical, name_or_abbr if kind == "name" else found, upper=upper)
    if mode == "abbr":
        return shown_abbr
    if kind == "name":
        return f"{name_or_abbr} ({shown_abbr})"
    full = _cased_name(canonical, found, upper=upper)
    return f"{full} ({shown_abbr})"


def _same_name(found: str, name: str) -> bool:
    if term_key(found) == term_key(name):
        return True
    found_key = lemma_key(found)
    name_key = lemma_key(name)
    return bool(found_key) and found_key == name_key


def _abbr_trailer(text: str, pos: int, entry: dict[str, Any]) -> tuple[str, int | None]:
    primary = entry["abbrs"][0]
    rest = text[pos:]
    for abbr in entry["abbrs"]:
        pattern = re.compile(r"\s*(?:\(\s*" + re.escape(abbr) + r"\s*\)|" + re.escape(abbr) + r")", re.IGNORECASE)
        match = pattern.match(rest)
        if not match:
            continue
        end = pos + match.end()
        after = text[end] if end < len(text) else ""
        if after and _TOKEN_CHAR_RE.match(after):
            continue
        return abbr, end
    return primary, None


def _name_trailer(text: str, pos: int, entry: dict[str, Any]) -> int | None:
    rest = text[pos:]
    names = sorted(entry["names"], key=len, reverse=True)
    for name in names:
        pattern = re.compile(r"\s*\(\s*" + re.escape(name) + r"\s*\)", re.IGNORECASE)
        match = pattern.match(rest)
        if match:
            return pos + match.end()
    return None


def _tokens_until(spans: list[tuple[int, int, str]], index: int, end: int) -> int:
    consumed = 1
    while index + consumed < len(spans) and spans[index + consumed][0] < end:
        consumed += 1
    return consumed


def _contains_abbr(found: str, entry: dict[str, Any]) -> bool:
    keys = {term_key(item) for item in _WORD_RE.findall(found)}
    return any(term_key(abbr) in keys for abbr in entry["abbrs"])


def _cased_name(canonical: str, sample: str, *, upper: bool) -> str:
    if upper:
        return canonical.upper()
    return canonical


def write_glossary_file(document_dir: Path, out_dir: Path) -> None:
    settings = load_settings(document_dir)
    if not settings.get("use_glossary") or not settings.get("prepare_file"):
        write_text(out_dir / "glossary.yaml", "[]\n")
        return
    rows = []
    for row in approved_entries(document_dir):
        rows.append(
            {
                "canonical": row.get("canonical"),
                "type": row.get("type"),
                "node": row.get("node"),
                "abbr": row.get("abbr") or [],
                "variants": row.get("variants") or [],
                "replace_in_text": bool(row.get("replace_in_text")),
                "do_not_merge": row.get("do_not_merge") or [],
            }
        )
    write_text(out_dir / "glossary.yaml", yaml.safe_dump(rows, allow_unicode=True, sort_keys=False) if rows else "[]\n")
