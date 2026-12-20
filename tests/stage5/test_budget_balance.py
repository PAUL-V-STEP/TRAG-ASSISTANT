from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from assistant_api.balance import BalanceMonitor
from assistant_api.budget_alerts import BudgetAlerts
from assistant_api.context import RequestContext
from assistant_api.request_log import RequestLog
from assistant_api.settings import load_settings


class Clock:
    def __init__(self, value=datetime(2026, 12, 19, 12, tzinfo=timezone.utc)):
        self.value = value

    def __call__(self):
        return self.value


def make_log(tmp_path, clock=None, **overrides):
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "PROXYAPI_API_KEY": "test-key",
            **overrides,
        }
    )
    return RequestLog(settings, clock=clock or Clock())


def set_daily(log, period, amount):
    with sqlite3.connect(log.db_path) as conn:
        conn.execute(
            "INSERT INTO spend_daily (period, budget_rub, actual_rub, estimated_rub, unknown_count, calls_count, limit_rub, updated_utc) VALUES (?, ?, ?, 0, 0, 1, 100, ?) ON CONFLICT(period) DO UPDATE SET budget_rub=excluded.budget_rub",
            (period, amount, amount, datetime.now(timezone.utc).isoformat()),
        )


def test_budget_warn_exhausted_and_restored_are_once_per_period(tmp_path):
    clock = Clock()
    log = make_log(tmp_path, clock)
    messages = []
    alerts = BudgetAlerts(log.settings, log, messages.append)
    alerts.on_spend()
    assert messages == []

    set_daily(log, "2026-12-19", 80)
    alerts.on_spend()
    alerts.on_spend()
    assert len(messages) == 1
    assert "80% лимита" in messages[0]
    assert "80.0000" in messages[0]

    set_daily(log, "2026-12-19", 100)
    alerts.on_spend()
    alerts.on_spend()
    assert len(messages) == 2
    assert "лимит исчерпан" in messages[1]

    log.mark_budget_alert("day", "2026-12-18", "exhausted")
    alerts.check_restoration()
    alerts.check_restoration()
    assert len(messages) == 3
    assert "восстановлен" in messages[-1]


def test_over_reserve_notification_contains_adjustment(tmp_path):
    log = make_log(tmp_path)
    messages = []
    alerts = BudgetAlerts(log.settings, log, messages.append)
    alerts.on_overrun(SimpleNamespace(cost_rub=0.2, ledger_id=7), 0.05)
    assert "корректировка +0.1500" in messages[0]
    assert "ledger_id=7" in messages[0]


def test_monthly_budget_restoration_only_on_first_day(tmp_path):
    clock = Clock(datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc))
    log = make_log(tmp_path, clock)
    messages = []
    alerts = BudgetAlerts(log.settings, log, messages.append)
    log.mark_budget_alert("month", "2026-12", "exhausted")
    alerts.check_restoration()
    alerts.check_restoration()
    assert len(messages) == 1
    assert "2027-01" in messages[0]


def test_balance_hysteresis_transitions_and_no_duplicate_alerts(tmp_path):
    clock = Clock()
    log = make_log(tmp_path, clock)
    balances = [200, 201, 220, 221, 50, 60, 70, 71, 220, 221]
    states = []
    notifications = []
    monitor = BalanceMonitor(
        log.settings,
        log,
        http_get=lambda: (200, {"balance": balances.pop(0)}),
        notifier=notifications.append,
        clock=clock,
    )
    for _ in range(10):
        states.append(monitor.check()["state"])
    assert states == [
        "low", "low", "low", "normal", "critical", "critical",
        "critical", "low", "low", "normal",
    ]
    assert len(notifications) == 5
    assert "Баланс восстановлен" in notifications[-1]
    assert "Расход за 7 календарных дней" in notifications[-1]
    assert "Прогноз" in notifications[-1]


def test_balance_state_and_reminders_survive_restart(tmp_path):
    clock = Clock()
    log = make_log(tmp_path, clock)
    notifications = []
    monitor = BalanceMonitor(
        log.settings,
        log,
        http_get=lambda: (200, {"balance": 40}),
        notifier=notifications.append,
        clock=clock,
    )
    assert monitor.check()["state"] == "critical"
    assert len(notifications) == 1
    monitor.check()
    assert len(notifications) == 1

    restarted = BalanceMonitor(
        log.settings,
        log,
        http_get=lambda: (200, {"balance": 40}),
        notifier=notifications.append,
        clock=clock,
    )
    restarted.check()
    assert len(notifications) == 1
    clock.value += timedelta(seconds=21600)
    restarted.check()
    assert len(notifications) == 2


def test_balance_error_is_unknown_but_does_not_block_local_paid_calls(tmp_path):
    log = make_log(tmp_path)
    notifications = []
    monitor = BalanceMonitor(
        log.settings,
        log,
        http_get=lambda: (401, {}),
        notifier=notifications.append,
    )
    result = monitor.check()
    assert result["state"] == "unknown"
    assert result["http_status"] == 401
    assert "unknown" in notifications[0]
    ctx = RequestContext(request_no=1, session_id="test")
    log.create_request(ctx, "question")
    assert log.reserve(
        origin="request", request_uuid=ctx.request_uuid, index_version=None,
        kind="generate", model="openai/gpt-6-luna", reserved_rub=0.1,
    ) > 0


def test_402_block_cleared_only_above_critical_and_with_key_budget_remaining(tmp_path):
    log = make_log(tmp_path)

    def block_again():
        with sqlite3.connect(log.db_path) as conn:
            conn.execute(
                "UPDATE paid_calls_block SET active=1, reason='payment_required', error_code='TRAG-201', cleared_utc=NULL, cleared_by=NULL WHERE id=1"
            )

    monitor = BalanceMonitor(log.settings, log)
    for balance, limit, used, expected_cleared in [
        (40, None, None, False),
        (50, None, None, False),
        (51, 100, 100, False),
        (51, 100, 99, True),
    ]:
        block_again()
        monitor.http_get = lambda balance=balance, limit=limit, used=used: (
            200,
            {"balance": balance, **({"budget": {"limit": limit, "used": used}} if limit is not None else {})},
        )
        result = monitor.check()
        assert result["block_cleared"] is expected_cleared
        with sqlite3.connect(log.db_path) as conn:
            active = conn.execute("SELECT active FROM paid_calls_block").fetchone()[0]
            assert active == (0 if expected_cleared else 1)
    with sqlite3.connect(log.db_path) as conn:
        assert conn.execute("SELECT cleared_by FROM paid_calls_block").fetchone()[0] == "balance_check"
