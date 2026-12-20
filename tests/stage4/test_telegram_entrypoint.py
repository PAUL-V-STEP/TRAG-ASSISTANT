from __future__ import annotations

from assistant_api import app
from assistant_api.settings import load_settings


def test_app_mode_telegram_uses_bot_entrypoint(monkeypatch, tmp_path):
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "APP_MODE": "telegram",
            "TG_BOT_TOKEN": "test-token",
            "TG_ADMIN_IDS": "1",
        }
    )
    monkeypatch.setattr(app, "load_settings", lambda **_: settings)
    calls = []
    monkeypatch.setattr(
        "assistant_api.telegram_bot.run_bot",
        lambda received: calls.append(received) or 0,
    )
    assert app.main([]) == 0
    assert calls == [settings]
