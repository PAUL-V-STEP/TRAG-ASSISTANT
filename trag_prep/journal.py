"""Журнал шагов, предупреждений и ошибок."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from trag_prep.io_text import write_text

_SECRET_MARKERS = ("api_key", "authorization", "bearer ")


class Journal:
    def __init__(self, path: Path, document: str) -> None:
        self.path = path
        self.document = document
        self.records: list[dict[str, Any]] = []

    def add(
        self,
        step: str,
        level: str,
        place: str,
        reason: str,
        action: str,
    ) -> None:
        blob = f"{reason} {action}".lower()
        if any(marker in blob for marker in _SECRET_MARKERS):
            reason = "служебное сообщение скрыто"
            action = "проверить журнал без ключей доступа"
        self.records.append(
            {
                "time": datetime.now().isoformat(timespec="seconds"),
                "step": step,
                "level": level,
                "document": self.document,
                "place": place,
                "reason": reason,
                "action": action,
                "resolved": False,
            }
        )

    def save(self) -> None:
        lines = [json.dumps(row, ensure_ascii=False) for row in self.records]
        write_text(self.path, "\n".join(lines))
