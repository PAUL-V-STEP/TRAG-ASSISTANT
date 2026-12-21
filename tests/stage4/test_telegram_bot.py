from __future__ import annotations

import asyncio
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from assistant_api.normalization.history import DialogMemory
from assistant_api.request_log import RequestLog
from assistant_api.settings import load_settings
from assistant_api.telegram_bot import (
    IncomingMessage,
    SessionManager,
    TelegramBotService,
    split_telegram_message,
)


class MutableClock:
    def __init__(self):
        self.value = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += timedelta(seconds=seconds)


class FakePipeline:
    def __init__(self, request_log, delay=0):
        self.request_log = request_log
        self.delay = delay
        self.calls = []
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()
        self.outcomes = []

    def query(self, text, context=None, **kwargs):
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            if self.delay:
                time.sleep(self.delay)
            self.calls.append((text, context))
            outcome = self.outcomes.pop(0) if self.outcomes else {}
            answer = outcome.get("answer", f"Ответ: {text}")
            result = {
                "query": text,
                "answer": answer,
                "status": outcome.get("status", "ok"),
                "answer_source": outcome.get("answer_source", "rag"),
                "request_uuid": context.request_uuid,
                "error_code": outcome.get("error_code"),
                "trace": outcome.get("trace", f"trace {context.request_uuid}"),
            }
            context.memory.add_user(text, raw=text)
            context.memory.add_assistant(answer)
            self.request_log.finalize(context, result)
            return result
        finally:
            with self.lock:
                self.active -= 1


class FakeMessage:
    def __init__(self, text=""):
        self.text = text
        self.replies = []
        self.documents = []

    async def reply_text(self, text, **kwargs):
        self.replies.append(text)

    async def reply_document(self, document, **kwargs):
        self.documents.append((document.read(), kwargs))


class FakeBot:
    def __init__(self):
        self.actions = []

    async def send_chat_action(self, **kwargs):
        self.actions.append(kwargs)


def update_for(user_id, chat_id, text=""):
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=user_id, username=f"user{user_id}"),
        effective_chat=SimpleNamespace(id=chat_id),
        effective_message=FakeMessage(text),
    )


def make_service(tmp_path, **overrides):
    clock = MutableClock()
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "APP_MODE": "telegram",
            "TG_BOT_TOKEN": "test-token",
            "TG_ADMIN_IDS": "1",
            "PROXYAPI_API_KEY": "sk-test-secret",
            **overrides,
        }
    )
    log = RequestLog(settings, clock=clock)
    pipeline = FakePipeline(log)
    service = TelegramBotService(settings, pipeline, clock=clock)
    return service, pipeline, log, clock


def test_split_long_messages_preserves_source_and_limit():
    text = "Первый абзац " + "а" * 3980 + "\n\n" + "Второй " + "б" * 3000 + "\n\nпо руководству"
    parts = split_telegram_message(text)
    assert all(len(part) <= 4000 for part in parts)
    assert "по руководству" in parts[-1]
    assert "".join(parts).replace("\n\n", "") == text.replace("\n\n", "")


def test_split_keeps_external_notice_with_tail_of_answer():
    answer = "а" * 3950
    notice = "Примечание. Дополнительная информация может содержаться в документе «Документ», которого нет в моей базе знаний."
    source = "Источник: п. 4.3.3. Проверенный ответ (qa001)."
    parts = split_telegram_message(answer + "\n\n" + notice + "\n\n" + source)
    assert all(len(part) <= 4000 for part in parts)
    assert not parts[-1].startswith(("Примечание.", "Источник:"))
    assert "а" in parts[-1]
    assert notice in parts[-1]
    assert source in parts[-1]


def test_two_chats_have_sequential_queue_and_separate_memory(tmp_path):
    service, pipeline, _, _ = make_service(tmp_path)
    pipeline.delay = 0.03

    async def run():
        first = asyncio.create_task(service.submit(IncomingMessage(101, 1, "u1", "Вопрос чата 1")))
        second = asyncio.create_task(service.submit(IncomingMessage(202, 2, "u2", "Вопрос чата 2")))
        return await asyncio.gather(first, second)

    first, second = asyncio.run(run())
    assert pipeline.max_active == 1
    assert first["request_uuid"] != second["request_uuid"]
    first_session = service.sessions.sessions[101]
    second_session = service.sessions.sessions[202]
    assert first_session.memory is not second_session.memory
    assert "Вопрос чата 2" not in first_session.memory.history_text()
    assert "Вопрос чата 1" not in second_session.memory.history_text()
    first_ctx = pipeline.calls[0][1]
    assert first_ctx.session_id.startswith("tg:101:")
    assert first_ctx.source == "telegram"


def test_session_ttl_reset_and_restart_create_new_uuid(tmp_path):
    service, _, _, clock = make_service(tmp_path)
    first = service.sessions.get(10)
    same = service.sessions.get(10)
    assert first.session_uuid == same.session_uuid
    clock.advance(3601)
    assert service.sessions.cleanup() == 1
    expired = service.sessions.get(10)
    assert expired.session_uuid != first.session_uuid
    reset = service.sessions.reset(10)
    assert reset.session_uuid != expired.session_uuid
    restarted = SessionManager(service.settings, clock)
    assert restarted.sessions == {}
    assert restarted.get(10).session_uuid != reset.session_uuid


def test_history_memory_is_capped_to_history_turns(tmp_path):
    settings = load_settings(cli_overrides={"HISTORY_TURNS": 3})
    memory = DialogMemory(settings)
    for index in range(6):
        memory.add_user(f"u{index}")
        memory.add_assistant(f"a{index}")
    assert len(memory.turns) == 6
    assert [turn.content for turn in memory.turns] == ["u3", "a3", "u4", "a4", "u5", "a5"]


def test_eleventh_question_and_restart_cannot_bypass_daily_quota(tmp_path):
    service, pipeline, log, _ = make_service(tmp_path, TG_USER_RATE_PER_MIN=0)
    for index in range(10):
        result = service._process_incoming(IncomingMessage(10, 7, "user", f"q{index}"))
        assert result["status"] == "ok"
    eleventh = service._process_incoming(IncomingMessage(10, 7, "user", "q10"))
    assert eleventh["status"] == "user_daily_limit"
    assert eleventh["answer"] == "Достигнут лимит 10 вопросов в сутки. Лимит обновится в 00:00 по московскому времени. Код: TRAG-502."
    assert len(pipeline.calls) == 10
    assert log.count_user_daily("7") == 10

    restarted = TelegramBotService(service.settings, pipeline, clock=service.clock)
    twelfth = restarted._process_incoming(IncomingMessage(10, 7, "user", "q11"))
    assert twelfth["error_code"] == "TRAG-502"
    assert len(pipeline.calls) == 10


def test_minute_quota_counts_errors_and_survives_restart(tmp_path):
    service, pipeline, log, clock = make_service(tmp_path)
    pipeline.outcomes = [
        {"status": "provider_unavailable", "error_code": "TRAG-302"}
        for _ in range(5)
    ]
    for index in range(5):
        result = service._process_incoming(IncomingMessage(11, 8, "user", f"q{index}"))
        assert result["status"] == "provider_unavailable"
    assert log.count_user_daily("8") == 0
    rejected = service._process_incoming(IncomingMessage(11, 8, "user", "sixth"))
    assert rejected["answer"] == "Слишком много вопросов подряд. Повторите через минуту. Код: TRAG-501."
    assert len(pipeline.calls) == 5

    restarted = TelegramBotService(service.settings, pipeline, clock=clock)
    rejected_again = restarted._process_incoming(IncomingMessage(11, 8, "user", "seventh"))
    assert rejected_again["error_code"] == "TRAG-501"
    clock.advance(61)
    accepted = restarted._process_incoming(IncomingMessage(11, 8, "user", "after minute"))
    assert accepted["status"] == "ok"


def test_service_errors_do_not_consume_daily_quota(tmp_path):
    service, pipeline, log, _ = make_service(tmp_path, TG_USER_DAILY_LIMIT=1)
    pipeline.outcomes = [{"status": "budget_limit", "error_code": "TRAG-101"}]
    first = service._process_incoming(IncomingMessage(12, 9, "user", "first"))
    assert first["status"] == "budget_limit"
    second = service._process_incoming(IncomingMessage(12, 9, "user", "second"))
    assert second["status"] == "ok"
    third = service._process_incoming(IncomingMessage(12, 9, "user", "third"))
    assert third["error_code"] == "TRAG-502"
    assert log.count_user_daily("9") == 1


def test_personal_stats_admin_access_and_commands_do_not_use_quota(tmp_path):
    service, pipeline, log, _ = make_service(tmp_path)
    service._process_incoming(IncomingMessage(20, 1, "admin", "admin question"))
    service._process_incoming(IncomingMessage(21, 2, "other", "other question"))

    personal_update = update_for(2, 21, "/stats")
    asyncio.run(service.stats_command(personal_update, None))
    personal_text = personal_update.effective_message.replies[0]
    assert "Запросов: 1" in personal_text
    assert "other question" not in personal_text

    forbidden = update_for(2, 21, "/stats_all")
    asyncio.run(service.stats_all_command(forbidden, None))
    assert forbidden.effective_message.replies == ["Недостаточно прав."]
    balance_forbidden = update_for(2, 21, "/balance")
    asyncio.run(service.balance_command(balance_forbidden, None))
    assert balance_forbidden.effective_message.replies == ["Недостаточно прав."]

    admin_update = update_for(1, 20, "/stats_all")
    asyncio.run(service.stats_all_command(admin_update, None))
    assert "Запросов: 2" in admin_update.effective_message.replies[0]
    with sqlite3.connect(log.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM requests").fetchone()[0] == 2


def test_logs_contain_only_current_user_and_trace_is_admin_only(tmp_path):
    service, _, _, _ = make_service(tmp_path)
    service._process_incoming(IncomingMessage(30, 1, "admin", "secret admin query"))
    service._process_incoming(IncomingMessage(31, 2, "other", "other private query"))

    other_logs = update_for(2, 31, "/logs")
    asyncio.run(service.logs_command(other_logs, None))
    content = other_logs.effective_message.documents[0][0].decode("utf-8-sig")
    assert "other private query" in content
    assert "secret admin query" not in content

    denied = update_for(2, 31, "/trace")
    asyncio.run(service.trace_command(denied, None))
    assert denied.effective_message.replies == ["Недостаточно прав."]
    admin = update_for(1, 30, "/trace")
    asyncio.run(service.trace_command(admin, None))
    assert admin.effective_message.replies[0].startswith("trace ")


def test_internal_error_is_finalized_without_technical_details(tmp_path):
    service, pipeline, log, _ = make_service(tmp_path)

    def fail(text, context=None, **kwargs):
        raise RuntimeError("secret internal detail")

    pipeline.query = fail
    result = service._process_incoming(IncomingMessage(50, 50, "user", "question"))
    assert result["status"] == "error"
    assert result["error_code"] == "TRAG-901"
    assert "secret internal detail" not in result["answer"]
    assert result["answer"].endswith(f"Номер обращения: {result['request_uuid'][:8]}.")
    with sqlite3.connect(log.db_path) as conn:
        assert conn.execute("SELECT status, error_code FROM requests").fetchone() == ("error", "TRAG-901")


def test_journal_failure_prevents_pipeline_call(tmp_path):
    service, pipeline, log, _ = make_service(tmp_path)

    def fail(*args):
        raise sqlite3.OperationalError("read only")

    log.create_request = fail
    result = service._process_incoming(IncomingMessage(51, 51, "user", "question"))
    assert result["error_code"] == "TRAG-401"
    assert pipeline.calls == []


def test_allowed_ids_reject_text_before_request_log(tmp_path):
    service, pipeline, log, _ = make_service(tmp_path, TG_ALLOWED_IDS="99")
    update = update_for(52, 52, "question")
    context = SimpleNamespace(bot=FakeBot())
    asyncio.run(service.handle_text(update, context))
    assert update.effective_message.replies == ["Доступ запрещён."]
    assert pipeline.calls == []
    with sqlite3.connect(log.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM requests").fetchone()[0] == 0


def test_handle_text_shows_typing_and_source_label(tmp_path):
    service, pipeline, _, _ = make_service(tmp_path)
    pipeline.delay = 0.02
    update = update_for(40, 40, "Вопрос")
    context = SimpleNamespace(bot=FakeBot())
    asyncio.run(service.handle_text(update, context))
    assert context.bot.actions
    assert update.effective_message.replies == ["Ответ: Вопрос\n\nпо руководству"]
