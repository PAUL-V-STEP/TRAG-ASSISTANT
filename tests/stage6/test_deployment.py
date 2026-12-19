from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_systemd_service_is_production_only_and_memory_limited():
    unit = (ROOT / "deploy" / "trag-bot.service").read_text(encoding="utf-8")
    assert "User=trag" in unit
    assert "EnvironmentFile=/etc/trag-assistant/trag.env" in unit
    assert "MemoryMax=800M" in unit
    assert "Restart=on-failure" in unit
    assert "ReadWritePaths=/var/lib/trag-assistant" in unit
    assert "assistant_api.telegram_bot" in unit
    assert "requirements-dev" not in unit


def test_deploy_documentation_covers_update_restore_and_accepted_risks():
    text = (ROOT / "docs" / "DEPLOY.md").read_text(encoding="utf-8")
    for required in (
        "requirements.lock",
        "requirements-dev.lock",
        "memory_check.py",
        "git pull",
        "--rebuild-index",
        "restore_backup.py",
        "RPO",
        "RTO",
        "hwstud.ru",
        "ai-and-hi.ru",
        "Caddy",
        "ufw",
    ):
        assert required in text
    assert "Автоматическая пересборка индекса при `git pull` запрещена" in text
    assert "OPENAI_API_KEY` на VPS отсутствует" in text
