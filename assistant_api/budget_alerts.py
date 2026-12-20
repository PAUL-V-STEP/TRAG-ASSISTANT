"""Уведомления о местных лимитах с сохранением состояния в SQLite."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Callable

logger = logging.getLogger(__name__)


class BudgetAlerts:
    def __init__(self, settings, request_log, notifier: Callable[[str], None] | None = None, clock=None) -> None:
        self.settings = settings
        self.request_log = request_log
        self.notifier = notifier
        self.clock = clock or (request_log.clock if request_log is not None else lambda: datetime.now(timezone.utc))

    def on_spend(self) -> None:
        if self.request_log is None:
            return
        try:
            self._check_period("day", self.clock().astimezone(self.request_log.tz).date().isoformat())
            self._check_period("month", self.clock().astimezone(self.request_log.tz).date().isoformat()[:7])
        except Exception:
            logger.exception("Не удалось проверить уведомления бюджета")

    def _check_period(self, kind: str, period: str) -> None:
        summary = self.request_log.budget_summary()[kind]
        limit = summary["limit"]
        spent = summary["spent"]
        if limit <= 0:
            return
        if spent >= limit * self.settings.BUDGET_WARN_SHARE:
            self._emit_once(kind, period, "warn", limit, spent)
        if spent >= limit:
            self._emit_once(kind, period, "exhausted", limit, spent)

    def _emit_once(self, kind: str, period: str, level: str, limit: float, spent: float) -> None:
        if not self.request_log.mark_budget_alert(kind, period, level):
            return
        rejected = self.request_log.count_budget_rejections(kind, period)
        period_name = "сутки" if kind == "day" else "месяц"
        level_name = "80% лимита" if level == "warn" else "лимит исчерпан"
        message = (
            f"Бюджет TRAG ({period_name} {period}): {level_name}. "
            f"Расход {spent:.4f} ₽ из {limit:.2f} ₽. "
            f"Отклонено запросов: {rejected}."
        )
        if self.notifier:
            self.notifier(message)
        else:
            logger.warning("%s", message)

    def on_overrun(self, attempt, reserved_rub: float) -> None:
        message = (
            "Фактическая стоимость вызова превысила резерв. "
            f"Факт {attempt.cost_rub:.4f} ₽, резерв {reserved_rub:.4f} ₽, "
            f"корректировка {attempt.cost_rub - reserved_rub:+.4f} ₽. "
            f"ledger_id={attempt.ledger_id}. Обновите config/prices.yaml."
        )
        if self.notifier:
            self.notifier(message)
        else:
            logger.warning("%s", message)

    def check_restoration(self) -> None:
        if self.request_log is None:
            return
        local = self.clock().astimezone(self.request_log.tz)
        today = local.date()
        yesterday = (today - timedelta(days=1)).isoformat()
        self._restore_period("day", yesterday, today.isoformat())
        if today.day == 1:
            first = today.replace(day=1)
            previous_last = first - timedelta(days=1)
            previous_month = previous_last.isoformat()[:7]
            self._restore_period("month", previous_month, today.isoformat()[:7])

    def _restore_period(self, kind: str, previous_period: str, current_period: str) -> None:
        if not self.request_log.has_budget_alert(kind, previous_period, "exhausted"):
            return
        if not self.request_log.mark_budget_alert(kind, current_period, "restored"):
            return
        limit = self.settings.BUDGET_DAILY_RUB if kind == "day" else self.settings.BUDGET_MONTHLY_RUB
        period_name = "сутки" if kind == "day" else "месяц"
        message = (
            f"Бюджет TRAG восстановлен: новый период ({period_name} {current_period}). "
            f"Лимит {limit:.2f} ₽. Расход 0.0000 ₽. Отклонено запросов в новом периоде: 0."
        )
        if self.notifier:
            self.notifier(message)
        else:
            logger.info("%s", message)
