from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from assistant_api.admin_summary import AdminSummary
from assistant_api.settings import load_settings


class Clock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value


class Sender:
    def __init__(self, failures=None, error="delivery failed") -> None:
        self.failures = dict(failures or {})
        self.error = error
        self.calls = []

    def __call__(self, admin_id, text) -> None:
        self.calls.append((admin_id, text))
        if self.failures.get(admin_id, 0) > 0:
            self.failures[admin_id] -= 1
            raise RuntimeError(self.error)


def make_summary(tmp_path, clock, versions=None, **overrides):
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "DISPLAY_TZ": "UTC",
            "ADMIN_SUMMARY_TIME": "09:00",
            "TG_ADMIN_IDS": "1,2",
            "PROXYAPI_API_KEY": "sk-live-secret",
            "TG_BOT_TOKEN": "tg-secret-token",
            **overrides,
        }
    )
    registry_db = settings.resolve_path("INDEX_REGISTRY_DB")
    registry_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(registry_db) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS index_alerts (
                index_version TEXT NOT NULL,
                kind TEXT NOT NULL,
                first_ts_utc TEXT,
                last_ts_utc TEXT,
                events_count INTEGER NOT NULL,
                notified_ts_utc TEXT,
                PRIMARY KEY(index_version, kind)
            )
            """
        )
    versions = versions or {"current": "index-v1"}
    service = AdminSummary(
        settings, lambda: versions["current"], clock=clock
    )
    return service, versions


def set_alert(service, index_version, count, first=None, last=None) -> None:
    with sqlite3.connect(service.registry_db_path) as conn:
        conn.execute(
            """
            INSERT INTO index_alerts (
                index_version, kind, first_ts_utc, last_ts_utc, events_count
            ) VALUES (?, 'section_incomplete', ?, ?, ?)
            ON CONFLICT(index_version, kind) DO UPDATE SET
                first_ts_utc=excluded.first_ts_utc,
                last_ts_utc=excluded.last_ts_utc,
                events_count=excluded.events_count
            """,
            (index_version, first, last, count),
        )


def summary_row(service, date):
    with sqlite3.connect(service.request_db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM admin_summaries WHERE summary_date=?", (date,)
        ).fetchone()
        return dict(row) if row else None


def deliveries(service, date):
    with sqlite3.connect(service.request_db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT * FROM admin_summary_deliveries
            WHERE summary_date=? ORDER BY admin_id
            """,
            (date,),
        ).fetchall()
        return [dict(row) for row in rows]


def test_schedule_zero_snapshot_is_immutable_and_disabled_mode_is_noop(tmp_path):
    clock = Clock(datetime(2026, 12, 20, 8, 59, tzinfo=timezone.utc))
    service, _ = make_summary(tmp_path / "enabled", clock)
    sender = Sender()

    assert service.run_once(send_fn=sender)["status"] == "waiting"
    assert sender.calls == []
    assert summary_row(service, "2026-12-20") is None

    clock.value = datetime(2026, 12, 20, 9, tzinfo=timezone.utc)
    result = service.run_once(send_fn=sender)
    assert result["snapshot_created"] is True
    assert [call[0] for call in sender.calls] == [1, 2]
    assert "events_count: 0" in result["message"]
    assert "first_event_utc: —" in result["message"]
    assert "last_event_utc: —" in result["message"]
    original = summary_row(service, "2026-12-20")

    set_alert(service, "index-v1", 9, "2026-12-20T09:01:00+00:00")
    clock.value += timedelta(minutes=1)
    assert service.run_once(send_fn=sender)["sent"] == []
    assert len(sender.calls) == 2
    assert summary_row(service, "2026-12-20") == original

    disabled, _ = make_summary(
        tmp_path / "disabled", clock, ADMIN_SUMMARY_ENABLED=False
    )
    disabled_sender = Sender()
    assert disabled.run_once(send_fn=disabled_sender)["status"] == "disabled"
    assert disabled_sender.calls == []
    assert summary_row(disabled, "2026-12-20") is None


def test_delta_first_same_index_gap_clamp_and_changed_index(tmp_path):
    clock = Clock(datetime(2026, 12, 20, 9, tzinfo=timezone.utc))
    service, versions = make_summary(tmp_path, clock, TG_ADMIN_IDS="1")
    sender = Sender()

    set_alert(service, "index-v1", 5, "2026-12-20T01:00:00+00:00", "2026-12-20T02:00:00+00:00")
    first = service.run_once(send_fn=sender)["message"]
    assert "index_version: index-v1" in first
    assert "events_count: 5" in first
    assert "first_event_utc: 2026-12-20T01:00:00+00:00" in first
    assert "last_event_utc: 2026-12-20T02:00:00+00:00" in first
    assert "Прирост: 5 (первая сводка)" in first

    clock.value += timedelta(days=1)
    set_alert(service, "index-v1", 8)
    same = service.run_once(send_fn=sender)["message"]
    assert "Прирост: 3 (от предыдущего снимка)" in same

    clock.value += timedelta(days=2)
    set_alert(service, "index-v1", 6)
    gap = service.run_once(send_fn=sender)["message"]
    assert "Прирост: 0" in gap
    assert "с даты предыдущего снимка 2026-12-21" in gap

    clock.value += timedelta(days=1)
    versions["current"] = "index-v2"
    set_alert(service, "index-v2", 4)
    changed = service.run_once(send_fn=sender)["message"]
    assert "Прирост: 4" in changed
    assert "индекс сменился с index-v1 на index-v2" in changed
    assert "счётчик новой версии начат с 0" in changed
    assert len(sender.calls) == 4


def test_per_admin_retry_dedup_restart_and_masked_errors(tmp_path, caplog):
    clock = Clock(datetime(2026, 12, 20, 9, tzinfo=timezone.utc))
    service, _ = make_summary(tmp_path, clock)
    set_alert(service, "index-v1", 2)
    sender = Sender(
        failures={2: 1},
        error="Authorization: Bearer sk-live-secret; token=tg-secret-token",
    )

    with caplog.at_level("ERROR"):
        result = service.run_once(send_fn=sender)
    assert result["sent"] == [1]
    assert result["failed"] == [2]
    assert summary_row(service, "2026-12-20")["events_count"] == 2
    first_attempts = deliveries(service, "2026-12-20")
    assert [row["status"] for row in first_attempts] == ["sent", "failed"]
    assert first_attempts[1]["attempts"] == 1
    assert first_attempts[1]["sent_ts_utc"] is None
    assert "sk-live-secret" not in first_attempts[1]["last_error_masked"]
    assert "tg-secret-token" not in first_attempts[1]["last_error_masked"]
    assert "***" in first_attempts[1]["last_error_masked"]
    assert "sk-live-secret" not in caplog.text
    assert "tg-secret-token" not in caplog.text

    clock.value += timedelta(minutes=30)
    restarted, _ = make_summary(tmp_path, clock)
    restarted.run_once(send_fn=sender)
    assert len(sender.calls) == 2

    clock.value += timedelta(minutes=31)
    restarted_again, _ = make_summary(tmp_path, clock)
    retry = restarted_again.run_once(send_fn=sender)
    assert retry["sent"] == [2]
    assert retry["failed"] == []
    assert [call[0] for call in sender.calls] == [1, 2, 2]
    final = deliveries(restarted_again, "2026-12-20")
    assert final[0]["attempts"] == 1
    assert final[1]["attempts"] == 2
    assert final[1]["status"] == "sent"
    assert final[1]["sent_ts_utc"] == clock.value.isoformat()
    assert final[1]["last_error_masked"] is None

    restarted_again.run_once(send_fn=sender)
    assert len(sender.calls) == 3


def test_new_admin_gets_existing_snapshot_without_duplicate_for_old_admin(tmp_path):
    clock = Clock(datetime(2026, 12, 20, 9, tzinfo=timezone.utc))
    service, _ = make_summary(tmp_path, clock, TG_ADMIN_IDS="1")
    sender = Sender()
    service.run_once(send_fn=sender)
    original = summary_row(service, "2026-12-20")

    service.settings.values["TG_ADMIN_IDS"] = "1,2"
    clock.value += timedelta(minutes=10)
    result = service.run_once(send_fn=sender)
    assert result["sent"] == [2]
    assert result["snapshot_created"] is False
    assert [call[0] for call in sender.calls] == [1, 2]
    assert summary_row(service, "2026-12-20") == original

    service.run_once(send_fn=sender)
    assert len(sender.calls) == 2


def test_day_rollover_sends_zero_summary_without_backfill(tmp_path):
    clock = Clock(datetime(2026, 12, 20, 9, tzinfo=timezone.utc))
    service, _ = make_summary(tmp_path, clock)
    sender = Sender(failures={2: 10})
    service.run_once(send_fn=sender)
    assert len(sender.calls) == 2

    clock.value = datetime(2026, 12, 21, 8, 30, tzinfo=timezone.utc)
    restarted, _ = make_summary(tmp_path, clock)
    waiting = restarted.run_once(send_fn=sender)
    assert waiting["status"] == "waiting"
    assert len(sender.calls) == 2
    assert deliveries(restarted, "2026-12-20")[1]["attempts"] == 1
    assert summary_row(restarted, "2026-12-21") is None

    clock.value = datetime(2026, 12, 21, 9, tzinfo=timezone.utc)
    current = restarted.run_once(send_fn=sender)
    assert current["summary_date"] == "2026-12-21"
    assert current["sent"] == [1]
    assert current["failed"] == [2]
    assert "Ежедневная сводка TRAG за 2026-12-21" in current["message"]
    assert "events_count: 0" in current["message"]
    assert len(sender.calls) == 4
    assert all("2026-12-20" not in text for _, text in sender.calls[2:])
    assert deliveries(restarted, "2026-12-20")[1]["attempts"] == 1
    assert deliveries(restarted, "2026-12-21")[1]["attempts"] == 1

    assert "user question" not in current["message"]
    assert "user answer" not in current["message"]
    assert "chunk text" not in current["message"]


def test_retry_is_allowed_exactly_after_one_hour(tmp_path):
    clock = Clock(datetime(2026, 12, 20, 9, tzinfo=timezone.utc))
    service, _ = make_summary(tmp_path, clock, TG_ADMIN_IDS="1")
    sender = Sender(failures={1: 2})
    service.run_once(send_fn=sender)

    clock.value += timedelta(seconds=3599)
    service.run_once(send_fn=sender)
    assert len(sender.calls) == 1

    clock.value += timedelta(seconds=1)
    service.run_once(send_fn=sender)
    assert len(sender.calls) == 2
    row = deliveries(service, "2026-12-20")[0]
    assert row["attempts"] == 2
    assert row["status"] == "failed"


@pytest.mark.parametrize("hour,minute", [(8, 59), (9, 0), (12, 0)])
def test_first_start_after_schedule_uses_only_current_date(tmp_path, hour, minute):
    clock = Clock(datetime(2026, 12, 20, hour, minute, tzinfo=timezone.utc))
    service, _ = make_summary(tmp_path, clock, TG_ADMIN_IDS="1")
    sender = Sender()
    result = service.run_once(send_fn=sender)
    if (hour, minute) == (8, 59):
        assert result["status"] == "waiting"
        assert sender.calls == []
    else:
        assert result["summary_date"] == "2026-12-20"
        assert len(sender.calls) == 1
        with sqlite3.connect(service.request_db_path) as conn:
            assert conn.execute("SELECT COUNT(*) FROM admin_summaries").fetchone()[0] == 1


def test_summary_counts_answers_for_last_day(tmp_path):
    from assistant_api.request_log import RequestLog

    now = datetime(2026, 12, 21, 9, tzinfo=timezone.utc)
    service, _ = make_summary(tmp_path, Clock(now))
    RequestLog(service.settings)
    rows = [
        ("rag", "ok", "telegram", 1), ("cache_exact", "ok", "telegram", 2),
        ("cache_semantic", "ok", "console", 3), ("none", "no_context", "telegram", 4),
        ("rag", "ok", "eval", 5), ("rag", "ok", "telegram", 30),
    ]
    with sqlite3.connect(service.request_db_path) as conn:
        for number, (answer, status, source, hours) in enumerate(rows):
            stamp = (now - timedelta(hours=hours)).isoformat()
            conn.execute(
                "INSERT INTO requests (request_uuid, ts_utc, created_utc, request_no, session_id, source,"
                " query_raw, status, answer_source, cost_rub) VALUES (?, ?, ?, ?, 's', ?, 'в', ?, ?, 0.5)",
                (f"r{number}", stamp, stamp, number, source, status, answer),
            )
    message = service.run_once(send_fn=Sender())["message"]
    assert "Вопросов за сутки: 4" in message
    assert "Из кеша: точных 1, семантических 1; по руководству: 1" in message
    assert "Отказов и ошибок: 1; расход: 2.00 ₽" in message
    assert "Q-A" not in message
