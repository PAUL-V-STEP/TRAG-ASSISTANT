"""Глоссарий документа: настройки и записи. В текст попадают только approved."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from trag_prep.io_text import write_text
from trag_prep.profiles import load_document, load_profile, load_yaml, profile_dir

DEFAULTS = {
    "use_glossary": True,
    "prepare_file": True,
    "expand_abbr": True,
    "replace_synonyms": False,
    "add_section": False,
}


def load_settings(document_dir: Path) -> dict[str, Any]:
    document = load_document(document_dir)
    profile = load_profile(str(document["profile"]))
    merged = dict(DEFAULTS)
    for source in (profile.get("glossary") or {}, document.get("glossary") or {}):
        if isinstance(source, dict):
            merged.update(source)
    return merged


_WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z0-9-]+")
_ADJ_POS = {"ADJF", "PRTF"}
_MORPH = None


def term_key(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def nominative_term(text: str) -> str:
    source = str(text or "").strip()
    words = _WORD_RE.findall(source)
    if not words:
        return source
    noun_i = next((i for i, word in enumerate(words) if not _skip_word(word) and _noun_parses(word) and not _adj_parses(word)), None)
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
    if plural and _same_word(plural.word, words[noun_i]) and not _mass_noun(plural, noun_i + 1 < len(words)):
        if not adjs or all(any("nomn" in parse.tag and parse.tag.number == "plur" for parse in parses) for _, parses in adjs):
            return source
    noun = nouns[0]
    number = noun.tag.number or "sing"
    gender = noun.tag.gender
    replacement = {words[noun_i]: _shaped(words[noun_i], _inflect_nom(noun, number))}
    for word, parses in adjs:
        chosen = next((parse for parse in parses if _agrees(parse, noun)), parses[0])
        replacement[word] = _shaped(word, _inflect_nom(chosen, number, gender))
    return _WORD_RE.sub(lambda match: replacement.get(match.group(0), match.group(0)), source)


def normalize_glossary_row(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    original = str(item.get("canonical") or "").strip()
    normal = nominative_term(original)
    item["canonical"] = normal or original
    variants = list(item.get("variants") or [])
    if original and term_key(original) != term_key(item["canonical"]) and original not in variants:
        variants.append(original)
    item["variants"] = variants
    return item


def _morph():
    global _MORPH
    if _MORPH is None:
        import pymorphy3
        _MORPH = pymorphy3.MorphAnalyzer()
    return _MORPH


def _skip_word(word: str) -> bool:
    return bool(re.search(r"[A-Za-z0-9]", word) or (word.isupper() and len(word) <= 6))


def _noun_parses(word: str) -> list[Any]:
    rows = [parse for parse in _morph().parse(word) if parse.tag.POS == "NOUN" and "Surn" not in parse.tag]
    plain = [parse for parse in rows if "Pltm" not in parse.tag]
    return plain or rows


def _adj_parses(word: str) -> list[Any]:
    return [parse for parse in _morph().parse(word) if parse.tag.POS in _ADJ_POS]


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


def merge_entry(current: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    current["abbr"] = _merge_list(current.get("abbr") or [], incoming.get("abbr") or [])
    current["variants"] = _merge_list(current.get("variants") or [], incoming.get("variants") or [])
    current["do_not_merge"] = _merge_list(current.get("do_not_merge") or [], incoming.get("do_not_merge") or [])
    if current.get("status") != "approved" and incoming.get("status") == "approved":
        current["status"] = "approved"
    if not current.get("node") and incoming.get("node"):
        current["node"] = incoming.get("node")
    if incoming.get("replace_in_text"):
        current["replace_in_text"] = True
    return current


def merge_entries(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    for row in rows:
        name = str(row.get("canonical") or "").strip()
        if not name:
            continue
        key = term_key(name)
        if key in index:
            merge_entry(index[key], row)
            continue
        item = dict(row)
        item["canonical"] = name
        item["abbr"] = list(item.get("abbr") or [])
        item["variants"] = list(item.get("variants") or [])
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
    for key in DEFAULTS:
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
