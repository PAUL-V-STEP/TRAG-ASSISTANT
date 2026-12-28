"""Telegram-бот TRAG: одна последовательная очередь и раздельные сессии."""

from __future__ import annotations

import asyncio
import json
import logging
import queue
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, time as datetime_time, timezone
from typing import Any
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    filters,
)

from assistant_api.admin_summary import AdminSummary
from assistant_api.balance import BalanceMonitor
from assistant_api.context import RequestContext
from assistant_api.errors import unavailable_message
from assistant_api.logging_setup import configure_logging
from assistant_api.normalization.history import DialogMemory
from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import ConfigError, load_settings

logger = logging.getLogger(__name__)

TELEGRAM_MESSAGE_LIMIT = 4000
TELEGRAM_DOCUMENT_LIMIT = 10 * 1024 * 1024


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def split_telegram_message(text: str, limit: int = TELEGRAM_MESSAGE_LIMIT) -> list[str]:
    """Делит по абзацам, а длинный абзац — по длине, не теряя служебный текст."""
    if limit <= 0:
        raise ValueError("limit должен быть положительным")
    if not text:
        return [""]
    parts: list[str] = []
    remaining = text
    while len(remaining) > limit:
        window = remaining[:limit]
        boundary = window.rfind("\n\n")
        if boundary <= 0:
            boundary = limit
            part = remaining[:boundary]
            remaining = remaining[boundary:]
        else:
            part = remaining[:boundary]
            remaining = remaining[boundary + 2:]
        parts.append(part)
    parts.append(remaining)
    service_prefixes = ("Примечание.", "Источник:", "проверенный ответ", "по руководству", "из кеша")
    while len(parts) > 1 and parts[-1].startswith(service_prefixes):
        tail = parts.pop()
        previous = parts.pop()
        if len(previous) + 2 + len(tail) <= limit:
            parts.append(previous + "\n\n" + tail)
            continue
        head_limit = limit - len(tail) - 2
        boundary = previous.rfind("\n\n", 0, head_limit)
        if boundary <= 0:
            boundary = head_limit
        head = previous[:boundary]
        moved = previous[boundary:].lstrip("\n")
        parts.append(head)
        parts.append(moved + "\n\n" + tail)
    return parts


@dataclass
class IncomingMessage:
    chat_id: int
    user_id: int
    username: str | None
    text: str


@dataclass
class ChatSession:
    session_uuid: str
    memory: DialogMemory
    last_activity: datetime
    request_no: int = 0
    last_request_uuid: str | None = None
    last_trace: str | None = None

class SessionManager:
    def __init__(self, settings, clock=utc_now) -> None:
        self.settings = settings
        self.clock = clock
        self.sessions: dict[int, ChatSession] = {}
        self.lock = threading.RLock()

    def _new(self, chat_id: int) -> ChatSession:
        session = ChatSession(
            session_uuid=str(uuid.uuid4()),
            memory=DialogMemory(self.settings),
            last_activity=self.clock(),
        )
        self.sessions[chat_id] = session
        return session

    def get(self, chat_id: int) -> ChatSession:
        with self.lock:
            session = self.sessions.get(chat_id)
            now = self.clock()
            if session is None:
                return self._new(chat_id)
            if (now - session.last_activity).total_seconds() >= self.settings.TG_SESSION_TTL_S:
                return self._new(chat_id)
            session.last_activity = now
            return session

    def reset(self, chat_id: int) -> ChatSession:
        with self.lock:
            old = self.sessions.pop(chat_id, None)
            if old:
                old.memory.reset()
            return self._new(chat_id)

    def cleanup(self) -> int:
        with self.lock:
            now = self.clock()
            expired = [
                chat_id
                for chat_id, session in self.sessions.items()
                if (now - session.last_activity).total_seconds() >= self.settings.TG_SESSION_TTL_S
            ]
            for chat_id in expired:
                session = self.sessions.pop(chat_id)
                session.memory.reset()
            return len(expired)


class TelegramBotService:
    def __init__(self, settings, pipeline: RAGPipeline, *, clock=utc_now) -> None:
        if pipeline.request_log is None:
            raise ConfigError("Для Telegram журнал запросов обязателен")
        self.settings = settings
        self.pipeline = pipeline
        self.request_log = pipeline.request_log
        self.clock = clock
        self.sessions = SessionManager(settings, clock)
        self.admin_ids = self._parse_ids(settings.TG_ADMIN_IDS)
        self.allowed_ids = self._parse_ids(settings.TG_ALLOWED_IDS)
        self.notifications: queue.Queue[str] = queue.Queue()
        budget_alerts = getattr(pipeline, "budget_alerts", None)
        if budget_alerts:
            budget_alerts.notifier = self.enqueue_notification
        self.balance_monitor = BalanceMonitor(
            settings,
            self.request_log,
            notifier=self.enqueue_notification,
            clock=clock,
        )
        disk_guard = getattr(pipeline, "disk_guard", None)
        if disk_guard:
            disk_guard.notifier = self.enqueue_notification
        self.pipeline.index_alert_notifier = self.enqueue_notification
        self.admin_summary = AdminSummary(
            settings,
            lambda: self.pipeline.index_version,
            clock=clock,
        )
        self._queue: asyncio.Queue = asyncio.Queue()
        self._worker: asyncio.Task | None = None

    @staticmethod
    def _parse_ids(raw: str) -> set[int]:
        return {int(item.strip()) for item in str(raw or "").split(",") if item.strip()}

    async def start(self) -> None:
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._worker_loop(), name="trag-global-queue")

    async def stop(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
            self._worker = None

    def enqueue_notification(self, message: str) -> None:
        self.notifications.put(message)

    async def on_startup(self) -> None:
        for message in getattr(self.pipeline, "startup_notifications", []):
            self.enqueue_notification(message)
        disk_guard = getattr(self.pipeline, "disk_guard", None)
        if disk_guard and disk_guard.state != "normal":
            self.enqueue_notification(
                f"Состояние диска при запуске: {disk_guard.state}. "
                f"Заполнение {disk_guard.ratio * 100:.2f}%."
            )
        await self.balance_monitor.check_async()
        if disk_guard:
            await asyncio.to_thread(disk_guard.check)

    async def balance_job(self, context) -> None:
        await self.balance_monitor.check_async()

    async def disk_job(self, context) -> None:
        disk_guard = getattr(self.pipeline, "disk_guard", None)
        if disk_guard:
            await asyncio.to_thread(disk_guard.check)

    async def budget_restoration_job(self, context) -> None:
        alerts = getattr(self.pipeline, "budget_alerts", None)
        if alerts:
            await asyncio.to_thread(alerts.check_restoration)

    async def admin_summary_job(self, context) -> None:
        loop = asyncio.get_running_loop()

        def send_sync(admin_id: int, text: str) -> None:
            future = asyncio.run_coroutine_threadsafe(
                context.bot.send_message(chat_id=admin_id, text=text),
                loop,
            )
            future.result()

        await asyncio.to_thread(
            lambda: self.admin_summary.run_once(send_fn=send_sync)
        )

    async def flush_notifications(self, context) -> None:
        while True:
            try:
                message = self.notifications.get_nowait()
            except queue.Empty:
                break
            for admin_id in self.admin_ids:
                try:
                    await context.bot.send_message(chat_id=admin_id, text=message)
                except Exception:
                    logger.exception("Не удалось уведомить администратора %s", admin_id)

    async def _worker_loop(self) -> None:
        while True:
            incoming, future = await self._queue.get()
            try:
                result = await asyncio.to_thread(self._process_incoming, incoming)
                if not future.done():
                    future.set_result(result)
            except Exception as exc:
                logger.exception("Непредвиденная ошибка Telegram-запроса")
                if not future.done():
                    future.set_exception(exc)
            finally:
                self._queue.task_done()

    async def submit(self, incoming: IncomingMessage) -> dict[str, Any]:
        await self.start()
        future = asyncio.get_running_loop().create_future()
        await self._queue.put((incoming, future))
        return await future

    def _process_incoming(self, incoming: IncomingMessage) -> dict[str, Any]:
        with self.sessions.lock:
            return self._process_incoming_locked(incoming)

    def _process_incoming_locked(self, incoming: IncomingMessage) -> dict[str, Any]:
        self.sessions.cleanup()
        session = self.sessions.get(incoming.chat_id)
        session.request_no += 1
        ctx = RequestContext(
            request_no=session.request_no,
            session_id=f"tg:{incoming.chat_id}:{session.session_uuid}",
            source="telegram",
            user_id=str(incoming.user_id),
            username=incoming.username,
            memory=session.memory,
            created_utc=self.clock().astimezone(timezone.utc).isoformat(),
        )
        disk_guard = getattr(self.pipeline, "disk_guard", None)
        if disk_guard and disk_guard.critical:
            return disk_guard.refusal(incoming.text, ctx.request_uuid)
        try:
            self.request_log.create_request(ctx, incoming.text)
        except Exception as exc:
            logger.exception("Не удалось создать строку Telegram-запроса")
            return self._error_result(
                incoming.text,
                ctx,
                "error",
                "TRAG-401",
                "RequestLogError",
                exc,
                finalize=False,
            )
        try:
            minute_limit = self.settings.TG_USER_RATE_PER_MIN
            if minute_limit > 0 and self.request_log.count_user_minute(str(incoming.user_id), self.clock()) > minute_limit:
                return self._quota_result(
                    ctx,
                    incoming.text,
                    "user_minute_limit",
                    "TRAG-501",
                    "Слишком много вопросов подряд. Повторите через минуту. Код: TRAG-501.",
                )
            daily_limit = self.settings.TG_USER_DAILY_LIMIT
            if daily_limit > 0 and self.request_log.count_user_daily(str(incoming.user_id), self.clock()) >= daily_limit:
                return self._quota_result(
                    ctx,
                    incoming.text,
                    "user_daily_limit",
                    "TRAG-502",
                    f"Достигнут лимит {daily_limit} вопросов в сутки. "
                    "Лимит обновится в 00:00 по московскому времени. Код: TRAG-502.",
                )
            result = self.pipeline.query(incoming.text, context=ctx)
            session.last_request_uuid = ctx.request_uuid
            session.last_trace = result.get("trace")
            session.last_activity = self.clock()
            return result
        except Exception as exc:
            logger.exception("Внутренняя ошибка Telegram-запроса %s", ctx.request_uuid)
            return self._error_result(
                incoming.text,
                ctx,
                "error",
                "TRAG-901",
                type(exc).__name__,
                exc,
            )

    def _quota_result(self, ctx, query, status, code, message) -> dict[str, Any]:
        result = {
            "query": query,
            "request_uuid": ctx.request_uuid,
            "answer": message,
            "status": status,
            "answer_source": "none",
            "error_code": code,
        }
        return self._finalize_external(ctx, result)

    def _finalize_external(self, ctx, result):
        if hasattr(self.pipeline, "finalize_external_result"):
            return self.pipeline.finalize_external_result(ctx, result)
        self.request_log.finalize(ctx, result)
        return result

    def _error_result(self, query, ctx, status, code, error_type, error, finalize=True):
        result = {
            "query": query,
            "request_uuid": ctx.request_uuid,
            "answer": unavailable_message(code, ctx.request_uuid),
            "status": status,
            "answer_source": "none",
            "error_code": code,
            "error_type": error_type,
            "error_message": str(error),
        }
        if finalize and ctx.request_log_id is not None:
            try:
                self._finalize_external(ctx, result)
            except Exception:
                logger.exception("Финализация ошибки Telegram %s не удалась", ctx.request_uuid)
        return result

    def _is_admin(self, user_id: int) -> bool:
        return user_id in self.admin_ids

    def _is_allowed(self, user_id: int) -> bool:
        return not self.allowed_ids or user_id in self.allowed_ids

    @staticmethod
    def _incoming(update: Update) -> IncomingMessage | None:
        user = update.effective_user
        chat = update.effective_chat
        message = update.effective_message
        if not user or not chat or not message or not message.text:
            return None
        return IncomingMessage(chat.id, user.id, user.username, message.text)

    async def handle_text(self, update: Update, context) -> None:
        incoming = self._incoming(update)
        if incoming is None:
            return
        if not self._is_allowed(incoming.user_id):
            await update.effective_message.reply_text("Доступ запрещён.")
            return
        typing = asyncio.create_task(self._typing_loop(context, incoming.chat_id))
        try:
            result = await self.submit(incoming)
        finally:
            typing.cancel()
            try:
                await typing
            except asyncio.CancelledError:
                pass
        if result.get("status") == "payment_required":
            await self.balance_monitor.check_async()
        await self._reply_result(update, result)

    async def _typing_loop(self, context, chat_id: int) -> None:
        while True:
            await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
            await asyncio.sleep(4)

    async def _reply_result(self, update: Update, result: dict[str, Any]) -> None:
        text = result.get("answer", "")
        if self.settings.TG_SHOW_SOURCE and not result.get("error_code"):
            labels = {
                "cache_exact": "из кеша",
                "cache_semantic": "из кеша",
                "rag": "по руководству",
            }
            label = labels.get(result.get("answer_source"))
            if label:
                text = f"{text}\n\n{label}"
        for part in split_telegram_message(text):
            await update.effective_message.reply_text(part)

    async def start_command(self, update: Update, context) -> None:
        await update.effective_message.reply_text(
            "TRAG-ассистент отвечает по руководству технического обслуживания автолифта АЛ 3У-М6.\n\n"
            "Примеры: «Как часто проводится ТО-1?», «Какова трудоёмкость ЕО зимой?».\n"
            "Команды: /reset, /stats, /logs."
        )

    async def reset_command(self, update: Update, context) -> None:
        session = await asyncio.to_thread(self.sessions.reset, update.effective_chat.id)
        await update.effective_message.reply_text(
            f"Память диалога очищена. Новая сессия: {session.session_uuid[:8]}."
        )

    async def stats_command(self, update: Update, context) -> None:
        stats = self.request_log.get_stats(user_id=str(update.effective_user.id))
        await update.effective_message.reply_text(self._format_stats(stats, personal=True))

    async def stats_all_command(self, update: Update, context) -> None:
        if not self._is_admin(update.effective_user.id):
            await update.effective_message.reply_text("Недостаточно прав.")
            return
        stats = self.request_log.get_stats()
        await update.effective_message.reply_text(self._format_stats(stats, personal=False))

    @staticmethod
    def _format_stats(stats: dict[str, Any], personal: bool) -> str:
        lines = [
            f"Запросов: {stats['requests']}",
            f"Статусы: {json.dumps(stats['statuses'], ensure_ascii=False)}",
            f"Каналы: {json.dumps(stats['sources'], ensure_ascii=False)}",
            f"Среднее время, мс: {stats['avg_total_ms']}",
            f"p95, мс: {stats['p95_total_ms']}",
            f"Стоимость, ₽: {stats['cost_rub'] or 0}",
        ]
        if not personal:
            lines.append(f"Пользователей: {stats['users']}")
            answers = stats["answer_sources"]
            cached = answers.get("cache_exact", 0) + answers.get("cache_semantic", 0)
            rag = answers.get("rag", 0)
            total = cached + rag
            if total:
                lines.append(f"Ответы из кеша: {cached} ({cached / total:.0%}), по руководству: {rag} ({rag / total:.0%})")
            old = answers.get("qa_direct", 0) + answers.get("qa_hybrid", 0)
            if old:
                lines.append(f"Прежние версии (Q-A): {old}")
        return "\n".join(lines)

    async def balance_command(self, update: Update, context) -> None:
        if not self._is_admin(update.effective_user.id):
            await update.effective_message.reply_text("Недостаточно прав.")
            return
        await self.balance_monitor.check_async()
        summary = self.request_log.budget_summary()
        lines = [
            f"Сегодня: {summary['day']['spent']:.4f} / {summary['day']['limit']:.2f} ₽",
            f"Месяц: {summary['month']['spent']:.4f} / {summary['month']['limit']:.2f} ₽",
        ]
        block = summary["paid_calls_block"]
        if block and block["active"]:
            lines.append(f"Платные вызовы запрещены: {block['error_code']}")
        balance = summary["last_balance"]
        if balance and balance["balance_rub"] is not None:
            lines.append(f"Баланс ProxyAPI: {balance['balance_rub']:.2f} ₽")
        else:
            lines.append("Баланс ProxyAPI: данных проверки пока нет")
        await update.effective_message.reply_text("\n".join(lines))

    async def logs_command(self, update: Update, context) -> None:
        user_id = str(update.effective_user.id)
        path = self.settings.data_dir() / "reports" / f"tg-{uuid.uuid4()}.csv"
        try:
            await asyncio.to_thread(
                self.request_log.export_to_csv,
                path,
                user_id=user_id,
                source="telegram",
                limit=5000,
            )
            if path.stat().st_size > TELEGRAM_DOCUMENT_LIMIT:
                await update.effective_message.reply_text(
                    "Выгрузка превышает 10 МБ. Используйте scripts/export_logs.py."
                )
                return
            with path.open("rb") as file:
                await update.effective_message.reply_document(
                    document=file,
                    filename="trag-logs.csv",
                    caption="До 5000 последних записей.",
                )
        finally:
            if path.exists():
                path.unlink()

    async def trace_command(self, update: Update, context) -> None:
        if not self._is_admin(update.effective_user.id):
            await update.effective_message.reply_text("Недостаточно прав.")
            return
        chat_id = update.effective_chat.id
        session = self.sessions.sessions.get(chat_id)
        trace = session.last_trace if session else None
        if trace is None:
            trace = self._read_last_trace(chat_id)
        if not trace:
            await update.effective_message.reply_text("Trace последнего запроса отсутствует.")
            return
        for part in split_telegram_message(trace):
            await update.effective_message.reply_text(part)

    def _read_last_trace(self, chat_id: int) -> str | None:
        request = self.request_log.latest_chat_request(chat_id)
        path = self.settings.resolve_path("TRACE_FILE")
        if not request or not path.exists():
            return None
        request_uuid = request["request_uuid"]
        with path.open("r", encoding="utf-8") as file:
            for line in reversed(file.readlines()):
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if record.get("request_uuid") == request_uuid:
                    return record.get("block")
        return None

    async def cleanup_job(self, context) -> None:
        await asyncio.to_thread(self.sessions.cleanup)


def build_application(settings, pipeline: RAGPipeline, service: TelegramBotService | None = None) -> Application:
    service = service or TelegramBotService(settings, pipeline)

    async def post_init(application):
        await service.start()
        await service.on_startup()
        if application.job_queue:
            application.job_queue.run_repeating(
                service.cleanup_job,
                interval=60,
                first=60,
                name="trag-session-cleanup",
            )
            application.job_queue.run_repeating(
                service.flush_notifications,
                interval=1,
                first=1,
                name="trag-admin-notifications",
            )
            application.job_queue.run_repeating(
                service.balance_job,
                interval=settings.BALANCE_CHECK_INTERVAL_S,
                first=settings.BALANCE_CHECK_INTERVAL_S,
                name="trag-balance-check",
            )
            application.job_queue.run_repeating(
                service.disk_job,
                interval=settings.DISK_CHECK_INTERVAL_S,
                first=settings.DISK_CHECK_INTERVAL_S,
                name="trag-disk-check",
            )
            application.job_queue.run_repeating(
                service.admin_summary_job,
                interval=60,
                first=1,
                name="trag-admin-summary",
            )
            application.job_queue.run_daily(
                service.budget_restoration_job,
                time=datetime_time(0, 0, tzinfo=ZoneInfo(settings.DISPLAY_TZ)),
                name="trag-budget-restoration",
            )

    async def post_stop(application):
        await service.stop()

    application = (
        ApplicationBuilder()
        .token(settings.TG_BOT_TOKEN)
        .concurrent_updates(False)
        .post_init(post_init)
        .post_stop(post_stop)
        .build()
    )
    application.add_handler(CommandHandler("start", service.start_command))
    application.add_handler(CommandHandler("help", service.start_command))
    application.add_handler(CommandHandler("reset", service.reset_command))
    application.add_handler(CommandHandler("stats", service.stats_command))
    application.add_handler(CommandHandler("logs", service.logs_command))
    application.add_handler(CommandHandler("stats_all", service.stats_all_command))
    application.add_handler(CommandHandler("balance", service.balance_command))
    application.add_handler(CommandHandler("trace", service.trace_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, service.handle_text))
    return application


def run_bot(settings=None, pipeline=None) -> int:
    settings = settings or load_settings(cli_overrides={"APP_MODE": "telegram"})
    if settings.APP_MODE != "telegram":
        settings = settings.with_overrides({"APP_MODE": "telegram"})
    try:
        with ProcessLock(settings.data_dir(), "telegram"):
            configure_logging(settings)
            pipeline = pipeline or RAGPipeline(settings=settings)
            application = build_application(settings, pipeline)
            application.run_polling(allowed_updates=Update.ALL_TYPES)
            return 0
    except DataDirectoryLocked as exc:
        logger.error("%s", exc)
        return 75


def main() -> int:
    return run_bot()


if __name__ == "__main__":
    raise SystemExit(main())
