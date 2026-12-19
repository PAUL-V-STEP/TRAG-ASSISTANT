"""Резервное копирование SQLite/Chroma с защитой диска и retention."""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from assistant_api.disk_guard import DiskGuard

logger = logging.getLogger(__name__)


class BackupManager:
    def __init__(self, settings, *, disk_guard: DiskGuard | None = None, notifier: Callable[[str], None] | None = None) -> None:
        self.settings = settings
        self.disk_guard = disk_guard or DiskGuard(settings)
        self.notifier = notifier

    def _files_to_copy(self) -> list[Path]:
        files = []
        for path in (
            self.settings.resolve_path("REQUEST_LOG_DB"),
            self.settings.resolve_path("INDEX_REGISTRY_DB"),
        ):
            if path.exists():
                files.append(path)
                wal = Path(str(path) + "-wal")
                if wal.exists():
                    files.append(wal)
        cache_dir = self.settings.resolve_path("CACHE_DIR")
        if cache_dir.exists():
            files.extend(
                path for path in cache_dir.iterdir()
                if path.is_file() and path.name.startswith(self.settings.CACHE_INDEX_PREFIX)
            )
        chroma = self.settings.chroma_dir()
        if chroma.exists():
            files.extend(path for path in chroma.rglob("*") if path.is_file())
        return files

    def expected_bytes(self) -> int:
        return sum(path.stat().st_size for path in self._files_to_copy())

    def create_backup(self, *, quiesced: bool = False, now: datetime | None = None) -> dict:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        if not quiesced:
            return self._failed("Для согласованной копии Chroma остановите запись/службу и получите ProcessLock")
        self.disk_guard.check()
        expected = self.expected_bytes()
        allowed, reason = self.disk_guard.backup_allowed(expected)
        if not allowed:
            return self._failed(reason)

        # Имя месячной копии определяется календарным днём DISPLAY_TZ.
        from zoneinfo import ZoneInfo
        local_date = current.astimezone(ZoneInfo(self.settings.DISPLAY_TZ)).date()
        kind = "monthly" if local_date.day == 1 else "daily"
        timestamp = local_date.isoformat() + "-" + current.strftime("%H%M%S")
        root = self.settings.data_dir() / "backups"
        destination = root / f"{kind}-{timestamp}"
        if destination.exists():
            destination = destination.with_name(destination.name + "-" + current.strftime("%f"))
        destination.mkdir(parents=True, exist_ok=False)
        try:
            self._backup_sqlite(self.settings.resolve_path("REQUEST_LOG_DB"), destination / "requests.db")
            self._backup_sqlite(self.settings.resolve_path("INDEX_REGISTRY_DB"), destination / "index_registry.sqlite")
            cache_dir = self.settings.resolve_path("CACHE_DIR")
            cache_out = destination / "cache"
            cache_out.mkdir(exist_ok=True)
            if cache_dir.exists():
                for path in cache_dir.iterdir():
                    if (
                        path.is_file()
                        and path.name.startswith(self.settings.CACHE_INDEX_PREFIX)
                        and path.suffix in {".db", ".sqlite", ".sqlite3"}
                    ):
                        self._backup_sqlite(path, cache_out / path.name)
            chroma = self.settings.chroma_dir()
            if chroma.exists():
                shutil.copytree(chroma, destination / "chroma_db")
            manifest = {
                "created_utc": current.isoformat(),
                "kind": kind,
                "expected_bytes": expected,
                "files": [path.name for path in self._files_to_copy()],
                "rpo_hours": 24,
                "rto_hours": 2,
                "same_vps": True,
            }
            (destination / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            self.prune_daily(root)
            return {"created": True, "path": str(destination), "bytes": expected, "kind": kind}
        except Exception as exc:
            logger.exception("Backup не удался")
            shutil.rmtree(destination, ignore_errors=True)
            return self._failed(f"Backup не создан: {type(exc).__name__}")

    @staticmethod
    def _backup_sqlite(source_path: Path, destination: Path) -> None:
        if not source_path.exists():
            return
        destination.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(f"file:{source_path.as_posix()}?mode=ro", uri=True, timeout=5)
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()

    @staticmethod
    def prune_daily(root: Path) -> None:
        if not root.exists():
            return
        daily = sorted(
            (path for path in root.iterdir() if path.is_dir() and path.name.startswith("daily-")),
            key=lambda path: path.name,
        )
        for old in daily[:-7]:
            shutil.rmtree(old)

    def _failed(self, reason: str) -> dict:
        logger.warning("%s", reason)
        if self.notifier:
            self.notifier(reason)
        return {"created": False, "reason": reason}
