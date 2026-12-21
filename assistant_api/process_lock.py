"""Кроссплатформенная неблокирующая блокировка одного TRAG_DATA_DIR."""

from __future__ import annotations

import json
import os
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class DataDirectoryLocked(RuntimeError):
    exit_code = 75


class ProcessLock:
    def __init__(self, data_dir: str | Path, mode: str, filename: str = "trag.run.lock") -> None:
        self.data_dir = Path(data_dir)
        self.mode = mode
        self.path = self.data_dir / filename
        self._file: Any = None

    def acquire(self) -> "ProcessLock":
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._file = self.path.open("r+b" if self.path.exists() else "w+b")
        self._file.seek(0, os.SEEK_END)
        if self._file.tell() == 0:
            self._file.write(b"\n")
            self._file.flush()
        self._file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            diagnostic = self._read_diagnostic()
            self._file.close()
            self._file = None
            raise DataDirectoryLocked(
                "Каталог данных занят процессом "
                f"{diagnostic.get('mode', 'unknown')}, PID {diagnostic.get('pid', 'unknown')}, "
                f"запущен {diagnostic.get('started_utc', 'unknown')}"
            ) from exc

        content = {
            "pid": os.getpid(),
            "mode": self.mode,
            "started_utc": datetime.now(timezone.utc).isoformat(),
            "hostname": socket.gethostname(),
        }
        self._file.seek(1)
        self._file.write(json.dumps(content, ensure_ascii=False).encode("utf-8") + b"\n")
        self._file.flush()
        self._file.seek(0)
        return self

    def _read_diagnostic(self) -> dict:
        try:
            with self.path.open("rb") as file:
                file.seek(1)  # Первый байт заблокирован и на Windows недоступен для чтения.
                payload = file.read().splitlines()[0]
            return json.loads(payload.decode("utf-8"))
        except (OSError, IndexError, UnicodeError, json.JSONDecodeError):
            return {}

    def release(self) -> None:
        if self._file is None:
            return
        try:
            self._file.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
        finally:
            self._file.close()
            self._file = None

    def __enter__(self) -> "ProcessLock":
        return self.acquire()

    def __exit__(self, *exc) -> None:
        self.release()
