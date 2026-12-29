"""Профили трёх уровней: общие, предметная область, документ."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from trag_prep.errors import PrepError

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PREP_ROOT = PROJECT_ROOT / "prep"


def load_project_env() -> None:
    """Ключи и настройки модели из локального .env. Уже заданные переменные не перезаписываются."""
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")


def load_yaml(path: Path) -> Any:
    if not path.is_file():
        return None
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def profile_dir(name: str) -> Path:
    path = PREP_ROOT / "_profiles" / name
    if not path.is_dir():
        raise PrepError(
            "Профиль не найден.",
            name,
            "указать general или maintenance",
        )
    return path


def load_profile(name: str) -> dict[str, Any]:
    data = load_yaml(profile_dir(name) / "profile.yaml")
    if not isinstance(data, dict):
        raise PrepError("Профиль повреждён.", name, "восстановить profile.yaml")
    data["name"] = name
    return data


def load_document(document_dir: Path) -> dict[str, Any]:
    data = load_yaml(document_dir / "document.yaml")
    if not isinstance(data, dict):
        raise PrepError(
            "Нет настроек документа.",
            str(document_dir),
            "создать document.yaml",
        )
    return data


def merged_rules(document_dir: Path, profile_name: str) -> list[dict[str, Any]]:
    layers = [
        ("base", PREP_ROOT / "_base" / "rules.yaml"),
        ("domain", profile_dir(profile_name) / "rules.yaml"),
        ("document", document_dir / "rules.yaml"),
    ]
    merged: dict[str, dict[str, Any]] = {}
    for level, path in layers:
        rows = load_yaml(path) or []
        if not isinstance(rows, list):
            raise PrepError("Файл правил повреждён.", str(path), "исправить rules.yaml")
        for row in rows:
            item = dict(row)
            item["level"] = item.get("level") or level
            item["source"] = str(path.relative_to(PROJECT_ROOT))
            merged[item["id"]] = item
    return sorted(merged.values(), key=lambda row: (int(row.get("order", 0)), row["id"]))


def value_origin(document: dict, profile: dict, key: str) -> tuple[Any, str]:
    if key in document and document[key] not in (None, "", []):
        return document[key], "document"
    if key in profile and profile[key] not in (None, "", []):
        return profile[key], "domain"
    return None, "base"
