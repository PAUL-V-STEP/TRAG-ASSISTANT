"""Промпты P1–P4: поставка, три уровня правки, подстановка и версии."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from trag_prep.errors import PrepError
from trag_prep.io_text import sha256_bytes, write_text
from trag_prep.profiles import PREP_ROOT, load_document, load_profile, load_yaml

SUPPLY = Path(__file__).resolve().parent / "prompts"
PROMPT_IDS = ("P1", "P2", "P3", "P4")
PROMPT_FILES = {
    "P1": "P1_titles.txt",
    "P2": "P2_edits.txt",
    "P3": "P3_synonyms.txt",
    "P4": "P4_groups.txt",
}
PROMPT_TITLES = {
    "P1": "Названия и подзаголовки",
    "P2": "Ошибки и противоречия",
    "P3": "Синонимы для вопросов",
    "P4": "Текст без параграфа",
}
KNOWN = ("doc_type", "domain", "critical_words", "do_not_merge", "generic_titles")
_VAR_RE = re.compile(r"\{(" + "|".join(KNOWN) + r")\}")
ANSWER_MARKERS = {
    "P1": '"titles"',
    "P2": '"edits"',
    "P3": '"entries"',
    "P4": '"groups"',
}


def supply_text(prompt_id: str) -> str:
    path = SUPPLY / PROMPT_FILES[_check_id(prompt_id)]
    return path.read_text(encoding="utf-8")


def prompt_values(document_dir: Path) -> dict[str, str]:
    document = load_document(document_dir)
    profile = load_profile(str(document["profile"]))
    glossary = load_yaml(document_dir / "glossary.yaml") or []
    blocked = []
    if isinstance(glossary, list):
        for row in glossary:
            blocked.extend(str(item) for item in (row.get("do_not_merge") or []))
    return {
        "doc_type": str(profile.get("doc_type") or ""),
        "domain": str(profile.get("domain") or ""),
        "critical_words": ", ".join(str(item) for item in (profile.get("critical_words") or [])),
        "do_not_merge": ", ".join(blocked),
        "generic_titles": ", ".join(str(item) for item in (profile.get("generic_titles") or [])),
    }


def fill_prompt(text: str, values: dict[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        return values.get(match.group(1), "")

    return _VAR_RE.sub(replace, text)


def missing_variables(text: str, values: dict[str, str]) -> list[str]:
    missing = []
    for name in KNOWN:
        if "{" + name + "}" in text and not str(values.get(name) or "").strip():
            missing.append(name)
    return missing


def load_prompt(document_dir: Path, prompt_id: str) -> dict[str, Any]:
    prompt_id = _check_id(prompt_id)
    name = PROMPT_FILES[prompt_id]
    document = load_document(document_dir)
    layers = [
        ("base", PREP_ROOT / "_base" / "prompts" / name),
        ("domain", PREP_ROOT / "_profiles" / str(document["profile"]) / "prompts" / name),
        ("document", document_dir / "prompts" / name),
    ]
    text = supply_text(prompt_id)
    level = "supply"
    for layer, path in layers:
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            level = layer
    values = prompt_values(document_dir)
    filled = fill_prompt(text, values)
    return {
        "id": prompt_id,
        "title": PROMPT_TITLES[prompt_id],
        "text": text,
        "filled": filled,
        "level": level,
        "changed": text != supply_text(prompt_id),
        "sha256": sha256_bytes(text.encode("utf-8")),
        "missing": missing_variables(text, values),
        "answer_format": ANSWER_MARKERS[prompt_id] in text,
        "versions": list_versions(document_dir, prompt_id),
    }


def list_prompts(document_dir: Path) -> list[dict[str, Any]]:
    return [load_prompt(document_dir, prompt_id) for prompt_id in PROMPT_IDS]


def save_prompt(document_dir: Path, prompt_id: str, text: str, level: str, comment: str = "") -> dict[str, Any]:
    prompt_id = _check_id(prompt_id)
    if level not in {"base", "domain", "document"}:
        raise PrepError("Неизвестный уровень промпта.", level, "выбрать общий, предметную область или документ")
    values = prompt_values(document_dir)
    missing = missing_variables(text, values)
    if missing:
        raise PrepError(
            "В промпте пустая переменная: " + ", ".join(missing) + ".",
            prompt_id,
            "заполнить значение или убрать переменную",
        )
    path = _level_path(document_dir, prompt_id, level)
    previous = path.read_text(encoding="utf-8") if path.is_file() else load_prompt(document_dir, prompt_id)["text"]
    _store_version(document_dir, prompt_id, previous, comment or "сохранение")
    write_text(path, text)
    return load_prompt(document_dir, prompt_id)


def restore_prompt(document_dir: Path, prompt_id: str) -> dict[str, Any]:
    prompt_id = _check_id(prompt_id)
    current = load_prompt(document_dir, prompt_id)
    _store_version(document_dir, prompt_id, current["text"], "возврат к исходному")
    for level in ("document", "domain", "base"):
        path = _level_path(document_dir, prompt_id, level)
        if path.is_file():
            path.unlink()
    return load_prompt(document_dir, prompt_id)


def restore_version(document_dir: Path, prompt_id: str, version_id: str) -> dict[str, Any]:
    prompt_id = _check_id(prompt_id)
    path = _history_dir(document_dir, prompt_id) / f"{version_id}.txt"
    if not path.is_file():
        raise PrepError("Версия промпта не найдена.", version_id, "выбрать версию из истории")
    current = load_prompt(document_dir, prompt_id)
    _store_version(document_dir, prompt_id, current["text"], "возврат версии " + version_id)
    write_text(_level_path(document_dir, prompt_id, "document"), path.read_text(encoding="utf-8"))
    return load_prompt(document_dir, prompt_id)


def list_versions(document_dir: Path, prompt_id: str) -> list[dict[str, Any]]:
    folder = _history_dir(document_dir, prompt_id)
    index = folder / "index.yaml"
    if not index.is_file():
        return []
    rows = yaml.safe_load(index.read_text(encoding="utf-8")) or []
    return rows if isinstance(rows, list) else []


def assembled_request(document_dir: Path, prompt_id: str, paragraphs: list[dict[str, Any]]) -> str:
    prompt = load_prompt(document_dir, prompt_id)
    body = json.dumps(paragraphs, ensure_ascii=False, indent=2)
    return prompt["filled"] + "\n\nАБЗАЦЫ:\n" + body


def _store_version(document_dir: Path, prompt_id: str, text: str, comment: str) -> None:
    folder = _history_dir(document_dir, prompt_id)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    write_text(folder / f"{stamp}.txt", text)
    rows = list_versions(document_dir, prompt_id)
    rows.append({"id": stamp, "time": datetime.now().isoformat(timespec="seconds"), "comment": comment})
    write_text(folder / "index.yaml", yaml.safe_dump(rows, allow_unicode=True, sort_keys=False))


def _history_dir(document_dir: Path, prompt_id: str) -> Path:
    return document_dir / "prompts" / "history" / prompt_id


def _level_path(document_dir: Path, prompt_id: str, level: str) -> Path:
    name = PROMPT_FILES[prompt_id]
    if level == "base":
        return PREP_ROOT / "_base" / "prompts" / name
    if level == "domain":
        profile = str(load_document(document_dir)["profile"])
        return PREP_ROOT / "_profiles" / profile / "prompts" / name
    return document_dir / "prompts" / name


def _check_id(prompt_id: str) -> str:
    if prompt_id not in PROMPT_FILES:
        raise PrepError("Промпт не найден.", prompt_id, "выбрать P1, P2, P3 или P4")
    return prompt_id
