"""Ежедневный неизменяемый снимок index_alerts и доставка администраторам."""

from __future__ import annotations

import logging
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from assistant_api.llm_client import mask_sensitive

logger = logging.getLogger(__name__)

RETRY_AFTER_S = 3600

_SCHEMA = """
CREATE TABLE IF NOT EXISTS admin_summaries (
    summary_date TEXT PRIMARY KEY,
    index_version TEXT NOT NULL,
    events_count INTEGER NOT NULL CHECK(events_count >= 0),
    first_event_utc TEXT,
    last_event_utc TEXT,
    snapshot_ts_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_summary_deliveries (
    summary_date TEXT NOT NULL,
    admin_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('sent', 'failed')),
    attempts INTEGER NOT NULL CHECK(attempts >= 1),
    last_attempt_utc TEXT NOT NULL,
    sent_ts_utc TEXT,
    last_error_masked TEXT,
    PRIMARY KEY(summary_date, admin_id),
    FOREIGN KEY(summary_date) REFERENCES admin_summaries(summary_date) ON DELETE CASCADE
);
"""


class AdminSummary:
    """Создаёт не более одного снимка на локальную дату и доставляет его.

    ``index_version`` может быть строкой или функцией, возвращающей текущую
    рабочую версию. Отправитель вызывается как ``send_fn(admin_id, text)``.
    """

    def __init__(
        self,
        settings,
        index_version: str | Callable[[], str],
        *,
        request_log_db: str | Path | None = None,
        index_registry_db: str | Path | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.settings = settings
        self._index_version = index_version
        self.request_db_path = Path(
            request_log_db or settings.resolve_path("REQUEST_LOG_DB")
        )
        self.registry_db_path = Path(
            index_registry_db or settings.resolve_path("INDEX_REGISTRY_DB")
        )
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.tz = ZoneInfo(settings.DISPLAY_TZ)
        self.request_db_path.parent.mkdir(parents=True, exist_ok=True)
        self._secrets = self._configured_secrets(settings)
        self._lock = threading.Lock()
        self._init_db()

    def _configured_secrets(self, settings) -> list[object]:
        values = getattr(settings, "values", None)
        if isinstance(values, dict):
            return [
                value
                for name, value in values.items()
                if name.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSWORD"))
            ]
        return [
            getattr(settings, name, None)
            for name in ("PROXYAPI_API_KEY", "TG_BOT_TOKEN")
        ]

    def _connect(self) -> sqlite3.Connection:
        timeout = float(getattr(self.settings, "DB_WRITE_LOCK_TIMEOUT_S", 10.0))
        conn = sqlite3.connect(self.request_db_path, timeout=timeout)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    def run_once(
        self,
        now: datetime | None = None,
        *,
        send_fn: Callable[[int, str], None],
    ) -> dict[str, object]:
        """Выполняет одну проверку расписания; старые даты не догоняет."""
        with self._lock:
            return self._run_once(now, send_fn)

    def _run_once(
        self, now: datetime | None, send_fn: Callable[[int, str], None]
    ) -> dict[str, object]:
        if not self.settings.ADMIN_SUMMARY_ENABLED:
            return {"status": "disabled", "sent": [], "failed": []}

        utc_now = self._as_utc(now if now is not None else self.clock())
        local_now = utc_now.astimezone(self.tz)
        summary_date = local_now.date().isoformat()

        with self._connect() as conn:
            current = self._snapshot(conn, summary_date, utc_now)
            if current is None:
                return {
                    "status": "waiting",
                    "summary_date": summary_date,
                    "sent": [],
                    "failed": [],
                }
            previous = conn.execute(
                """
                SELECT summary_date, index_version, events_count
                FROM admin_summaries
                WHERE summary_date < ?
                ORDER BY summary_date DESC
                LIMIT 1
                """,
                (summary_date,),
            ).fetchone()

        message = self._message(current, previous)
        sent: list[int] = []
        failed: list[int] = []
        for admin_id in self._admin_ids():
            if not self._delivery_due(summary_date, admin_id, utc_now):
                continue
            timestamp = utc_now.isoformat()
            try:
                send_fn(admin_id, message)
            except Exception as exc:
                masked = mask_sensitive(
                    f"{type(exc).__name__}: {exc}", self._secrets, limit=500
                )
                self._record_delivery(
                    summary_date, admin_id, "failed", timestamp, masked
                )
                failed.append(admin_id)
                logger.error(
                    "Не удалось отправить ежедневную сводку администратору %s: %s",
                    admin_id,
                    masked,
                )
            else:
                self._record_delivery(
                    summary_date, admin_id, "sent", timestamp, None
                )
                sent.append(admin_id)

        return {
            "status": "completed",
            "summary_date": summary_date,
            "snapshot_created": bool(current["snapshot_created"]),
            "message": message,
            "sent": sent,
            "failed": failed,
        }

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def _snapshot(
        self, conn: sqlite3.Connection, summary_date: str, utc_now: datetime
    ) -> sqlite3.Row | None:
        row = conn.execute(
            "SELECT *, 0 AS snapshot_created FROM admin_summaries WHERE summary_date=?",
            (summary_date,),
        ).fetchone()
        if row is not None:
            return row

        local_time = utc_now.astimezone(self.tz).strftime("%H:%M")
        if local_time < self.settings.ADMIN_SUMMARY_TIME:
            return None

        index_version = (
            self._index_version()
            if callable(self._index_version)
            else self._index_version
        )
        if not index_version:
            raise ValueError("Текущая рабочая index_version не задана")
        alert = self._read_alert(str(index_version))
        cursor = conn.execute(
            """
            INSERT INTO admin_summaries (
                summary_date, index_version, events_count,
                first_event_utc, last_event_utc, snapshot_ts_utc
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(summary_date) DO NOTHING
            """,
            (
                summary_date,
                str(index_version),
                alert["events_count"],
                alert["first_event_utc"],
                alert["last_event_utc"],
                utc_now.isoformat(),
            ),
        )
        return conn.execute(
            "SELECT *, ? AS snapshot_created FROM admin_summaries WHERE summary_date=?",
            (1 if cursor.rowcount else 0, summary_date),
        ).fetchone()

    def _read_alert(self, index_version: str) -> dict[str, object]:
        conn = sqlite3.connect(self.registry_db_path)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                """
                SELECT events_count, first_ts_utc, last_ts_utc
                FROM index_alerts
                WHERE index_version=? AND kind='section_incomplete'
                """,
                (index_version,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return {
                "events_count": 0,
                "first_event_utc": None,
                "last_event_utc": None,
            }
        return {
            "events_count": int(row["events_count"]),
            "first_event_utc": row["first_ts_utc"],
            "last_event_utc": row["last_ts_utc"],
        }

    def _message(self, current: sqlite3.Row, previous: sqlite3.Row | None) -> str:
        events_count = int(current["events_count"])
        if previous is None:
            delta = events_count
            delta_note = "первая сводка"
        elif previous["index_version"] != current["index_version"]:
            delta = events_count
            delta_note = (
                "индекс сменился с "
                f"{previous['index_version']} на {current['index_version']}; "
                "счётчик новой версии начат с 0"
            )
        else:
            delta = max(0, events_count - int(previous["events_count"]))
            previous_date = datetime.fromisoformat(previous["summary_date"]).date()
            current_date = datetime.fromisoformat(current["summary_date"]).date()
            if previous_date != current_date - timedelta(days=1):
                delta_note = (
                    "прирост считается с даты предыдущего снимка "
                    f"{previous['summary_date']}"
                )
            else:
                delta_note = "от предыдущего снимка"

        return "\n".join(
            [
                f"Ежедневная сводка TRAG за {current['summary_date']}",
                f"index_version: {current['index_version']}",
                f"events_count: {events_count}",
                f"first_event_utc: {current['first_event_utc'] or '—'}",
                f"last_event_utc: {current['last_event_utc'] or '—'}",
                f"Прирост: {delta} ({delta_note})",
                *self._traffic_lines(current["snapshot_ts_utc"]),
            ]
        )

    def _traffic_lines(self, snapshot_ts_utc: str) -> list[str]:
        """Работа бота за 24 часа до снимка; прогоны оценки и пакеты не учитываются."""
        since = (datetime.fromisoformat(snapshot_ts_utc) - timedelta(days=1)).isoformat()
        with self._connect() as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='requests'"
            ).fetchone():
                return []
            row = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(answer_source='cache_exact'), 0) AS exact,
                       COALESCE(SUM(answer_source='cache_semantic'), 0) AS semantic,
                       COALESCE(SUM(answer_source='rag'), 0) AS rag,
                       COALESCE(SUM(status NOT IN ('ok', 'clarification', 'in_progress')), 0) AS refused,
                       COALESCE(SUM(cost_rub), 0) AS cost
                FROM requests
                WHERE ts_utc >= ? AND ts_utc < ? AND source NOT IN ('eval', 'batch')
                """,
                (since, snapshot_ts_utc),
            ).fetchone()
        return [
            f"Вопросов за сутки: {row['total']}",
            f"Из кеша: точных {row['exact']}, семантических {row['semantic']}; по руководству: {row['rag']}",
            f"Отказов и ошибок: {row['refused']}; расход: {row['cost']:.2f} ₽",
        ]

    def _admin_ids(self) -> list[int]:
        raw = self.settings.TG_ADMIN_IDS
        items = raw if isinstance(raw, (list, tuple)) else str(raw).split(",")
        result: list[int] = []
        for item in items:
            value = str(item).strip()
            if value and int(value) not in result:
                result.append(int(value))
        return result

    def _delivery_due(
        self, summary_date: str, admin_id: int, utc_now: datetime
    ) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT status, last_attempt_utc
                FROM admin_summary_deliveries
                WHERE summary_date=? AND admin_id=?
                """,
                (summary_date, str(admin_id)),
            ).fetchone()
        if row is None:
            return True
        if row["status"] == "sent":
            return False
        last_attempt = datetime.fromisoformat(row["last_attempt_utc"])
        if last_attempt.tzinfo is None:
            last_attempt = last_attempt.replace(tzinfo=timezone.utc)
        return (utc_now - last_attempt.astimezone(timezone.utc)).total_seconds() >= RETRY_AFTER_S

    def _record_delivery(
        self,
        summary_date: str,
        admin_id: int,
        status: str,
        timestamp: str,
        error_masked: str | None,
    ) -> None:
        sent_ts = timestamp if status == "sent" else None
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO admin_summary_deliveries (
                    summary_date, admin_id, status, attempts,
                    last_attempt_utc, sent_ts_utc, last_error_masked
                ) VALUES (?, ?, ?, 1, ?, ?, ?)
                ON CONFLICT(summary_date, admin_id) DO UPDATE SET
                    status=excluded.status,
                    attempts=admin_summary_deliveries.attempts + 1,
                    last_attempt_utc=excluded.last_attempt_utc,
                    sent_ts_utc=excluded.sent_ts_utc,
                    last_error_masked=excluded.last_error_masked
                """,
                (
                    summary_date,
                    str(admin_id),
                    status,
                    timestamp,
                    sent_ts,
                    error_masked,
                ),
            )
