"""Промпты P1–P7: поставка, три уровня правки, подстановка и версии."""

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
PROMPT_IDS = ("P1", "P2", "P3", "P4", "P5", "P6", "P7")
PROMPT_RENAMES = {"P3A": "P3", "P2C": "P5", "P3B": "P6", "P3C": "P7"}
PROMPT_FILES = {
    "P1": "P1_titles.txt",
    "P2": "P2_edits.txt",
    "P3": "P3_terms.txt",
    "P4": "P4_groups.txt",
    "P5": "P5_conflicts.txt",
    "P6": "P6_pairs.txt",
    "P7": "P7_queries.txt",
}
PROMPT_TITLES = {
    "P1": "Названия и подзаголовки",
    "P2": "Ошибки в части",
    "P3": "Термины по частям",
    "P4": "Текст без параграфа",
    "P5": "Противоречия по кандидатам",
    "P6": "Синонимы по парам",
    "P7": "Варианты запросов",
}
KNOWN = ("doc_type", "domain", "critical_words", "do_not_merge", "generic_titles", "variant_chars", "variant_count")
_VAR_RE = re.compile(r"\{(" + "|".join(KNOWN) + r")\}")
ANSWER_MARKERS = {
    "P1": '"titles"',
    "P2": '"edits"',
    "P3": '"entries"',
    "P4": '"groups"',
    "P5": '"conflicts"',
    "P6": '"pairs"',
    "P7": '"entries"',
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
    from trag_prep.propose import load_prep_settings

    settings = load_prep_settings()
    return {
        "doc_type": str(profile.get("doc_type") or ""),
        "domain": str(profile.get("domain") or ""),
        "critical_words": ", ".join(str(item) for item in (profile.get("critical_words") or [])),
        "do_not_merge": ", ".join(blocked),
        "generic_titles": ", ".join(str(item) for item in (profile.get("generic_titles") or [])),
        "variant_chars": str(settings.get("variant_chars") or 80),
        "variant_count": str(settings.get("variant_count") or 5),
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


def assembled_request(
    document_dir: Path,
    prompt_id: str,
    paragraphs: list[dict[str, Any]],
    *,
    part_id: str = "",
    part_index: int = 0,
    part_total: int = 0,
    context: list[dict[str, Any]] | None = None,
) -> str:
    prompt = load_prompt(document_dir, prompt_id)
    body = json.dumps(paragraphs, ensure_ascii=False, indent=2)
    header = ""
    if part_id:
        header = (
            f"\n\nЧАСТЬ {part_id} из {part_total or part_index}.\n"
            "Верни полный JSON только по своим абзацам этой части. "
            "Не продолжай прошлый ответ. Не пиши пояснений вне JSON.\n"
        )
        if context:
            header += "КОНТЕКСТ, предложения по нему не закрепляй:\n"
            header += json.dumps(context, ensure_ascii=False, indent=2) + "\n"
    return prompt["filled"] + header + "\n\nАБЗАЦЫ:\n" + body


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


def canonical_prompt_id(prompt_id: str) -> str:
    return PROMPT_RENAMES.get(prompt_id, prompt_id)


def migrate_saved_prompts(document_dir: Path) -> None:
    """Переносит ответы старых имён на новые. Повторный вызов ничего не меняет."""
    propose = document_dir / "out" / "propose"
    parts = document_dir / "out" / "parts"
    if (propose / "P3A.txt").is_file():
        for suffix in (".txt", ".json", ".partial.txt"):
            current = propose / f"P3{suffix}"
            parked = propose / f"P3_synonyms{suffix}"
            if current.is_file() and not parked.is_file():
                current.rename(parked)
    for old, new in PROMPT_RENAMES.items():
        _rename_saved(propose, old, new)
        _rename_saved(parts, old, new)
    _rewrite_plan_names(document_dir)
    _rewrite_decision_names(document_dir)
    _rewrite_progress_names(document_dir)


def _rename_saved(folder: Path, old: str, new: str) -> None:
    if not folder.is_dir():
        return
    for path in sorted(folder.iterdir()):
        name = path.name
        if name == old or name.startswith(old + ".") or name.startswith(old + "-"):
            target = folder / (new + name[len(old):])
            if target.exists():
                continue
            path.rename(target)
            if target.suffix == ".json":
                _rewrite_json_names(target, old, new)


def _rewrite_json_names(path: Path, old: str, new: str) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(data, dict):
        return
    changed = False
    for key in ("prompt", "part"):
        value = str(data.get(key) or "")
        if value == old or value.startswith(old + "-"):
            data[key] = new + value[len(old):]
            changed = True
    if changed:
        write_text(path, json.dumps(data, ensure_ascii=False, indent=2))


def _rewrite_plan_names(document_dir: Path) -> None:
    path = document_dir / "parts" / "plan.yaml"
    if not path.is_file():
        return
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        return
    changed = any(str(key) in PROMPT_RENAMES for key in data)
    renamed = {PROMPT_RENAMES.get(str(key), str(key)): value for key, value in data.items()}
    for rows in renamed.values():
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            part_id = str(row.get("part_id") or "")
            prompt = str(row.get("prompt") or "")
            for old, new in PROMPT_RENAMES.items():
                if part_id == old or part_id.startswith(old + "-"):
                    row["part_id"] = new + part_id[len(old):]
                    changed = True
                if prompt == old:
                    row["prompt"] = new
                    changed = True
    ordered = {prompt_id: renamed[prompt_id] for prompt_id in PROMPT_IDS if prompt_id in renamed}
    for key, value in renamed.items():
        if key not in ordered:
            ordered[key] = value
    if list(ordered) != list(data):
        changed = True
    if changed:
        write_text(path, yaml.safe_dump(ordered, allow_unicode=True, sort_keys=False))


def _rewrite_decision_names(document_dir: Path) -> None:
    path = document_dir / "decisions.yaml"
    if not path.is_file():
        return
    rows = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    if not isinstance(rows, list):
        return
    changed = False
    for row in rows:
        if not isinstance(row, dict):
            continue
        prompt = str(row.get("prompt") or "")
        if prompt in PROMPT_RENAMES:
            row["prompt"] = PROMPT_RENAMES[prompt]
            changed = True
    if changed:
        write_text(path, yaml.safe_dump(rows, allow_unicode=True, sort_keys=False))


def _rewrite_progress_names(document_dir: Path) -> None:
    path = document_dir / "out" / "propose" / "progress.json"
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(data, dict):
        return
    changed = _rename_progress_value(data)
    if changed:
        write_text(path, json.dumps(data, ensure_ascii=False, indent=2))


def _rename_progress_value(value: Any) -> bool:
    changed = False
    if isinstance(value, dict):
        for key, item in list(value.items()):
            if key in {"prompt", "part"} and isinstance(item, str):
                renamed = _rename_prompt_token(item)
                if renamed != item:
                    value[key] = renamed
                    changed = True
            elif _rename_progress_value(item):
                changed = True
        return changed
    if isinstance(value, list):
        for index, item in enumerate(value):
            if isinstance(item, str):
                renamed = _rename_prompt_token(item)
                if renamed != item:
                    value[index] = renamed
                    changed = True
            elif _rename_progress_value(item):
                changed = True
    return changed


def _rename_prompt_token(value: str) -> str:
    for old, new in PROMPT_RENAMES.items():
        if value == old or value.startswith(old + "-") or value.startswith(old + ":"):
            return new + value[len(old):]
    return value


def _check_id(prompt_id: str) -> str:
    prompt_id = canonical_prompt_id(prompt_id)
    if prompt_id not in PROMPT_FILES:
        raise PrepError("Промпт не найден.", prompt_id, "выбрать промпт от P1 до P7")
    return prompt_id
