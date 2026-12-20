"""Путь к базе знаний и kb_version."""

from __future__ import annotations

import hashlib
from pathlib import Path

from assistant_api.indexing import read_canonical_source
from assistant_api.settings import Settings, get_settings

QA_MARKERS = ("[вопрос-ответ]", "ВОПРОСЫ И ОТВЕТЫ")


def kb_version_for(path: Path) -> str:
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest()[:12]


def load_kb_text(settings: Settings | None = None) -> tuple[str, Path, str]:
    settings = settings or get_settings()
    path = settings.data_file()
    if not path.exists():
        raise FileNotFoundError(f"DATA_FILE не найден: {path}")
    text = read_canonical_source(path)
    for i, line in enumerate(text.splitlines(), 1):
        if line.startswith("[вопрос-ответ]") or line.startswith("ВОПРОСЫ И ОТВЕТЫ"):
            raise ValueError(
                f"DATA_FILE содержит блок вопросов-ответов ({path.name}, строка {i})"
            )
    return text, path, kb_version_for(path)
