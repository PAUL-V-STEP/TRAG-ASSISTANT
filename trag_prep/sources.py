"""Источник документа и сброс при новой загрузке изменённого исходника."""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from trag_prep.errors import PrepError
from trag_prep.io_text import sha256_file, write_text
from trag_prep.profiles import PROJECT_ROOT, load_document


def source_id_for_extract(document: dict[str, Any]) -> str | None:
    if document.get("id_scheme") == "source":
        return str(document.get("source_id") or "s01")
    return None


def ensure_source_record(document_dir: Path, document: dict[str, Any]) -> None:
    source_id = str(document.get("source_id") or "s01")
    path = document_dir / "sources" / f"{source_id}.yaml"
    payload = {
        "source_id": source_id,
        "path": document.get("source"),
        "sha256": document.get("sha256"),
        "order": 1,
        "title": document.get("title") or "",
    }
    write_text(path, yaml.safe_dump(payload, allow_unicode=True, sort_keys=False))


def load_source(document_dir: Path, name: str) -> dict[str, Any]:
    if not name or Path(name).name != name:
        raise PrepError("Нужно имя файла.", name or "пусто", "ввести имя файла из папки проекта")
    if Path(name).suffix.lower() != ".docx":
        raise PrepError("Сейчас принимается только .docx.", name, "указать файл .docx")
    path = PROJECT_ROOT / name
    if not path.is_file():
        raise PrepError("Файл не найден.", name, "положить файл в папку проекта и повторить")
    document = load_document(document_dir)
    digest = sha256_file(path)
    previous = str(document.get("sha256") or "")
    reset = bool(previous and previous != digest)
    archive = ""
    if reset:
        archive = _archive_internal(document_dir)
        _reset_internal(document_dir)
        document["source_id"] = str(document.get("source_id") or "s01")
        document["id_scheme"] = "source"
    document["source"] = name
    document["sha256"] = digest
    document.setdefault("source_id", "s01")
    write_text(document_dir / "document.yaml", yaml.safe_dump(document, allow_unicode=True, sort_keys=False))
    ensure_source_record(document_dir, document)
    return {"ok": True, "source": name, "sha256": digest, "reset": reset, "archive": archive}


def _archive_internal(document_dir: Path) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = document_dir / "archive" / stamp
    target.mkdir(parents=True, exist_ok=True)
    for name in (
        "document.yaml",
        "decisions.yaml",
        "glossary.yaml",
        "glossary_work.yaml",
        "query_variants.yaml",
        "figures.yaml",
        "tables.yaml",
        "rules.yaml",
        "chunking.yaml",
    ):
        source = document_dir / name
        if source.is_file():
            shutil.copy2(source, target / name)
    for name in ("out", "prompts", "parts", "sources"):
        source = document_dir / name
        if source.exists():
            shutil.copytree(source, target / name)
    return str(target)


def _reset_internal(document_dir: Path) -> None:
    from trag_prep.build import clear_build

    clear_build(document_dir)
    for name in ("glossary_work.yaml", "figures.yaml", "tables.yaml"):
        path = document_dir / name
        if path.is_file():
            path.unlink()
    for name in ("parts", "sources"):
        path = document_dir / name
        if path.exists():
            shutil.rmtree(path)
