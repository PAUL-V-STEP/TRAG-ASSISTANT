"""Защита общего VPS-диска без удаления пользовательских данных."""

from __future__ import annotations

import logging
import shutil
from typing import Any, Callable

from assistant_api.errors import unavailable_message

logger = logging.getLogger(__name__)


class DiskGuard:
    def __init__(
        self,
        settings,
        *,
        disk_usage: Callable | None = None,
        notifier: Callable[[str], None] | None = None,
    ) -> None:
        self.settings = settings
        self.path = settings.data_dir()
        self.disk_usage = disk_usage or shutil.disk_usage
        self.notifier = notifier
        self.state = "normal"
        self.ratio = 0.0
        self.refusals_current = 0
        self.refusals_total = 0

    def check(self) -> str:
        usage = self.disk_usage(self.path)
        self.ratio = usage.used / usage.total if usage.total else 1.0
        previous = self.state
        if self.state == "critical":
            if self.ratio < self.settings.DISK_WARN_SHARE:
                self.state = "normal"
        elif self.ratio >= self.settings.DISK_CRITICAL_SHARE:
            self.state = "critical"
        elif self.ratio >= self.settings.DISK_WARN_SHARE:
            self.state = "warn"
        else:
            self.state = "normal"
        if previous != self.state:
            self._transition(previous, self.state)
        return self.state

    def _transition(self, previous: str, current: str) -> None:
        if current == "critical":
            logger.warning(
                "Диск перешёл в критическое состояние: %.2f%%; приём вопросов остановлен",
                self.ratio * 100,
            )
        elif previous == "critical":
            logger.warning(
                "Критическое состояние диска завершено: %.2f%%; отказов TRAG-402: %s",
                self.ratio * 100,
                self.refusals_current,
            )
            self.refusals_current = 0
        if self.notifier:
            self.notifier(
                f"Состояние диска: {previous} → {current}. Заполнение {self.ratio * 100:.2f}%."
            )

    @property
    def critical(self) -> bool:
        return self.state == "critical"

    def refusal(self, query: str, request_uuid: str) -> dict[str, Any]:
        """TRAG-402 только в памяти: никаких SQLite/JSONL/trace записей."""
        self.refusals_current += 1
        self.refusals_total += 1
        return {
            "query": query,
            "request_uuid": request_uuid,
            "answer": unavailable_message("TRAG-402", request_uuid),
            "status": "error",
            "answer_source": "none",
            "error_code": "TRAG-402",
            "request_log_finalized": False,
        }

    def backup_allowed(self, expected_bytes: int) -> tuple[bool, str]:
        if self.critical:
            return False, "Критическое заполнение диска; backup пропущен"
        usage = self.disk_usage(self.path)
        reserve = usage.total * (1 - self.settings.DISK_CRITICAL_SHARE)
        if usage.free < expected_bytes + reserve:
            return False, "Недостаточно свободного места для backup и запаса до критического порога"
        return True, "ok"
