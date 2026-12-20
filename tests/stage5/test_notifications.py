from __future__ import annotations

import asyncio
from types import SimpleNamespace

from assistant_api.request_log import RequestLog
from assistant_api.settings import load_settings
from assistant_api.telegram_bot import IncomingMessage, TelegramBotService


class FakePipeline:
    def __init__(self, log):
        self.request_log = log
        self.budget_alerts = SimpleNamespace(notifier=None)
        self.outcome = {"status": "ok", "answer": "answer"}

    def query(self, text, context=None):
        result = {
            "query": text,
            "answer": self.outcome["answer"],
            "status": self.outcome["status"],
            "answer_source": "none",
            "request_uuid": context.request_uuid,
            "error_code": self.outcome.get("error_code"),
        }
        self.request_log.finalize(context, result)
        return result


class FakeMessage:
    def __init__(self, text):
        self.text = text
        self.replies = []

    async def reply_text(self, text, **kwargs):
        self.replies.append(text)


class FakeUpdate:
    def __init__(self, user_id=1, chat_id=1, text="question"):
        self.effective_user = SimpleNamespace(id=user_id, username="admin")
        self.effective_chat = SimpleNamespace(id=chat_id)
        self.effective_message = FakeMessage(text)


class FakeTelegram:
    def __init__(self, fail_admin=None):
        self.fail_admin = fail_admin
        self.messages = []
        self.actions = []

    async def send_message(self, **kwargs):
        if kwargs["chat_id"] == self.fail_admin:
            raise RuntimeError("one admin unavailable")
        self.messages.append(kwargs)

    async def send_chat_action(self, **kwargs):
        self.actions.append(kwargs)


def make_service(tmp_path):
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "APP_MODE": "telegram",
            "TG_BOT_TOKEN": "test-token",
            "TG_ADMIN_IDS": "1,2",
            "PROXYAPI_API_KEY": "test-key",
        }
    )
    log = RequestLog(settings)
    pipeline = FakePipeline(log)
    service = TelegramBotService(settings, pipeline)
    return service, pipeline


def test_notification_failure_for_one_admin_does_not_block_others(tmp_path):
    service, _ = make_service(tmp_path)
    telegram = FakeTelegram(fail_admin=1)
    service.enqueue_notification("budget warning")
    asyncio.run(service.flush_notifications(SimpleNamespace(bot=telegram)))
    assert len(telegram.messages) == 1
    assert telegram.messages[0]["chat_id"] == 2
    assert telegram.messages[0]["text"] == "budget warning"


def test_balance_command_performs_fresh_check(tmp_path):
    service, _ = make_service(tmp_path)
    service.balance_monitor.http_get = lambda: (200, {"balance": 123.45})
    update = FakeUpdate(text="/balance")
    asyncio.run(service.balance_command(update, None))
    text = update.effective_message.replies[0]
    assert "123.45" in text
    assert "Сегодня" in text


def test_payment_required_triggers_immediate_balance_check(tmp_path):
    service, pipeline = make_service(tmp_path)
    pipeline.outcome = {
        "status": "payment_required",
        "error_code": "TRAG-201",
        "answer": "Сервис временно недоступен",
    }
    calls = []

    async def check():
        calls.append(1)
        return {"state": "critical"}

    service.balance_monitor.check_async = check
    update = FakeUpdate()
    context = SimpleNamespace(bot=FakeTelegram())
    asyncio.run(service.handle_text(update, context))
    assert calls == [1]
    assert update.effective_message.replies == ["Сервис временно недоступен"]
