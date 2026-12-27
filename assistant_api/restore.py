"""Проверка и безопасное восстановление резервной копии TRAG."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path


def _check_sqlite(path: Path) -> None:
    if not path.exists():
        raise FileNotFoundError(path)
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as conn:
        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise ValueError(f"SQLite integrity_check failed: {path.name}: {result}")


def _relative_raw(settings, name: str) -> Path:
    raw = Path(settings.values[name])
    if raw.is_absolute():
        raise ValueError(f"Для восстановления {name} должен быть относительным к TRAG_DATA_DIR")
    return raw


def restore_backup(settings, backup: str | Path, target: str | Path, *, verify_only: bool = False) -> dict:
    source = Path(backup)
    if not source.is_dir():
        raise FileNotFoundError(f"Backup не найден: {source}")
    manifest_path = source / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError("manifest.json отсутствует")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    databases = [source / "requests.db", source / "index_registry.sqlite"]
    norms_source = source / "norms.db"
    if norms_source.exists():
        databases.append(norms_source)
    cache_source = source / "cache"
    if cache_source.exists():
        databases.extend(
            path for path in cache_source.iterdir()
            if path.is_file() and path.suffix in {".db", ".sqlite", ".sqlite3"}
        )
    for database in databases:
        _check_sqlite(database)
    if not (source / "chroma_db").is_dir():
        raise FileNotFoundError("chroma_db отсутствует в backup")
    if verify_only:
        return {"verified": True, "restored": False, "kind": manifest.get("kind")}

    destination = Path(target)
    if destination.exists():
        occupied = [path for path in destination.iterdir() if path.name != "trag.run.lock"]
        if occupied:
            raise FileExistsError("Каталог восстановления должен быть пустым; существующие данные не перезаписываются")
    destination.mkdir(parents=True, exist_ok=True)

    request_relative = _relative_raw(settings, "REQUEST_LOG_DB")
    registry_relative = _relative_raw(settings, "INDEX_REGISTRY_DB")
    cache_relative = _relative_raw(settings, "CACHE_DIR")
    chroma_relative = _relative_raw(settings, "CHROMA_DIR")

    request_target = destination / request_relative
    registry_target = destination / registry_relative
    request_target.parent.mkdir(parents=True, exist_ok=True)
    registry_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / "requests.db", request_target)
    shutil.copy2(source / "index_registry.sqlite", registry_target)
    if norms_source.exists():
        norms_target = destination / "data" / "norms.db"
        norms_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(norms_source, norms_target)
        _check_sqlite(norms_target)
    if cache_source.exists():
        shutil.copytree(cache_source, destination / cache_relative, dirs_exist_ok=True)
    shutil.copytree(source / "chroma_db", destination / chroma_relative, dirs_exist_ok=True)

    _check_sqlite(request_target)
    _check_sqlite(registry_target)
    for database in (destination / cache_relative).rglob("*"):
        if database.is_file() and database.suffix in {".db", ".sqlite", ".sqlite3"}:
            _check_sqlite(database)
    return {
        "verified": True,
        "restored": True,
        "target": str(destination),
        "kind": manifest.get("kind"),
        "rpo_hours": manifest.get("rpo_hours"),
        "rto_hours": manifest.get("rto_hours"),
    }
