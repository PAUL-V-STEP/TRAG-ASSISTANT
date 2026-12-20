"""Проверка баланса ProxyAPI и автомат уведомлений (ТЗ 9.4–9.5)."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import threading
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable

logger = logging.getLogger(__name__)

BALANCE_HTTP_TIMEOUT_S = 15
TOPUP_URL = "https://proxyapi.ru/"


class BalanceMonitor:
    def __init__(
        self,
        settings,
        request_log,
        *,
        http_get: Callable[[], tuple[int, dict[str, Any]]] | None = None,
        notifier: Callable[[str], None] | None = None,
        clock=None,
    ) -> None:
        self.settings = settings
        self.request_log = request_log
        self.http_get = http_get or self._http_get
        self.notifier = notifier
        self.clock = clock or request_log.clock
        self._lock = threading.Lock()

    def _http_get(self) -> tuple[int, dict[str, Any]]:
        request = urllib.request.Request(
            self.settings.PROXYAPI_BALANCE_URL,
            headers={"Authorization": f"Bearer {self.settings.PROXYAPI_API_KEY}"},
            method="GET",
        )
        with urllib.request.urlopen(request, timeout=BALANCE_HTTP_TIMEOUT_S) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    async def check_async(self):
        return await asyncio.to_thread(self.check)

    def check(self) -> dict[str, Any] | None:
        if not self._lock.acquire(blocking=False):
            logger.info("Проверка баланса пропущена: предыдущая ещё выполняется")
            return None
        try:
            return self._check_locked()
        finally:
            self._lock.release()

    def _check_locked(self) -> dict[str, Any]:
        now = self.clock().astimezone(timezone.utc)
        previous = self.request_log.current_balance_alert()
        status = None
        balance = limit = used = None
        error_type = None
        try:
            status, payload = self.http_get()
            if status != 200:
                raise RuntimeError(f"HTTP {status}")
            balance = self._number(payload.get("balance"), "balance")
            budget = payload.get("budget") or {}
            limit = self._optional_number(budget.get("limit"), "budget.limit")
            used = self._optional_number(budget.get("used"), "budget.used")
            state = self._next_state(previous["state"], balance)
        except Exception as exc:
            error_type = type(exc).__name__
            status = status if status is not None else getattr(exc, "status_code", None)
            state = "unknown"
            logger.warning("Проверка баланса недоступна: %s", error_type)

        changed = state != previous["state"]
        state_since = now.isoformat() if changed else previous["state_since_utc"]
        notification = None
        if changed or self._reminder_due(previous, state, now):
            notification = self._message(
                previous["state"], state, balance, limit, used, now
            )
        last_alert = now.isoformat() if notification else previous["last_alert_utc"]
        self.request_log.record_balance_check(
            balance_rub=balance,
            key_budget_limit_rub=limit,
            key_budget_used_rub=used,
            http_status=status,
            error_type=error_type,
            state_after=state,
            state_since_utc=state_since,
            last_alert_utc=last_alert,
        )
        if notification and self.notifier:
            self.notifier(notification)

        block_cleared = False
        if balance is not None and balance > self.settings.BALANCE_CRITICAL_RUB and not self._key_budget_exhausted(balance, limit, used):
            block_cleared = self.request_log.clear_payment_block_by_balance()
            if block_cleared:
                message = "Платные вызовы восстановлены после проверки баланса ProxyAPI."
                if self.notifier:
                    self.notifier(message)
        return {
            "state": state,
            "balance_rub": balance,
            "key_budget_limit_rub": limit,
            "key_budget_used_rub": used,
            "http_status": status,
            "error_type": error_type,
            "notification": notification,
            "block_cleared": block_cleared,
        }

    def _next_state(self, previous: str, balance: float) -> str:
        critical = self.settings.BALANCE_CRITICAL_RUB
        low = self.settings.BALANCE_LOW_RUB
        hysteresis = self.settings.BALANCE_HYSTERESIS_RUB
        if previous == "critical":
            if balance > low + hysteresis:
                return "normal"
            if balance > critical + hysteresis:
                return "low"
            return "critical"
        if previous == "low":
            if balance <= critical:
                return "critical"
            if balance > low + hysteresis:
                return "normal"
            return "low"
        if balance <= critical:
            return "critical"
        if balance <= low:
            return "low"
        return "normal"

    def _reminder_due(self, previous: dict, state: str, now: datetime) -> bool:
        if state not in {"critical", "unknown"}:
            return False
        last = previous.get("last_alert_utc")
        if not last:
            return True
        elapsed = (now - datetime.fromisoformat(last).astimezone(timezone.utc)).total_seconds()
        return elapsed >= self.settings.BALANCE_ALERT_REPEAT_S

    def _message(self, previous: str, state: str, balance, limit, used, now) -> str:
        if state == "normal" and previous in {"low", "critical"}:
            title = "Баланс восстановлен."
        elif state == "normal" and previous == "unknown":
            title = "Проверка баланса восстановлена."
        else:
            title = f"Состояние баланса: {state}."
        lines = [title]
        if balance is None:
            lines.append("Баланс ProxyAPI недоступен.")
        else:
            lines.append(f"Баланс / остаток бюджета ключа: {balance:.2f} ₽")
        if limit is not None:
            lines.append(f"Бюджет ключа: {used or 0:.2f} / {limit:.2f} ₽")
        summary = self.request_log.budget_summary()
        lines.append(f"Расход сегодня: {summary['day']['spent']:.4f} ₽")
        week = self.request_log.spend_last_days(7, now)
        week_total = sum(row["budget_rub"] for row in week)
        average = week_total / 7
        lines.append(f"Расход за 7 календарных дней: {week_total:.4f} ₽")
        if balance is not None and average > 0:
            lines.append(f"Прогноз: {balance / average:.1f} дней по среднему расходу за 7 дней")
        else:
            lines.append("Прогноз дней недоступен при нулевом среднем расходе")
        block = summary["paid_calls_block"]
        if block and block["active"] and block["reason"] == "payment_required":
            lines.append(f"Причина запрета 402: {block['error_code']}")
        lines.append(f"Пополнение ProxyAPI (личный кабинет, раздел «Баланс»): {TOPUP_URL}")
        return "\n".join(lines)

    @staticmethod
    def _key_budget_exhausted(balance: float, limit: float | None, used: float | None) -> bool:
        if limit is None or limit <= 0:
            return False
        return balance <= 0 or (used is not None and used >= limit)

    @staticmethod
    def _number(value, name: str) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"Недопустимое поле {name}")
        return float(value)

    @classmethod
    def _optional_number(cls, value, name: str) -> float | None:
        if value is None:
            return None
        return cls._number(value, name)
