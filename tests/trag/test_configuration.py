from __future__ import annotations

from pathlib import Path

import pytest

from assistant_api.settings import ConfigError, PROJECT_ROOT, load_settings


def test_trag_model_and_proxyapi_defaults():
    settings = load_settings()
    assert settings.LLM_PROVIDER == "proxyapi"
    assert settings.LLM_MODEL == "openai/gpt-6-luna"
    assert settings.NORMALIZER_MODEL == "openai/gpt-6-luna"
    assert settings.LLM_REASONING_EFFORT == "none"
    assert settings.EMBEDDING_MODEL == "openai/text-embedding-3-small"
    assert settings.EMBEDDING_DIMENSIONS == 1536
    assert settings.LLM_RETRIES == 2
    assert not hasattr(settings, "NORMALIZER_RETRIES")


def test_openai_key_is_not_loaded_into_working_settings(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-leak-into-runtime")
    settings = load_settings()
    assert settings.OPENAI_API_KEY == ""
    assert settings.source_of("OPENAI_API_KEY") == "restricted"


def test_other_models_and_reasoning_levels_are_rejected():
    with pytest.raises(ConfigError):
        load_settings(cli_overrides={"LLM_MODEL": "gpt-4o-mini"})
    with pytest.raises(ConfigError):
        load_settings(cli_overrides={"LLM_REASONING_EFFORT": "low"})
    with pytest.raises(ConfigError):
        load_settings(cli_overrides={"LLM_PROVIDER": "openai"})


def test_working_paths_resolve_from_data_dir_independently_of_cwd(tmp_path, monkeypatch):
    data_dir = tmp_path / "shared-data"
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(data_dir),
            "REQUEST_LOG_DB": "logs/requests.db",
            "DATA_FILE": "knowledge.txt",
        }
    )
    monkeypatch.chdir(tmp_path)
    assert settings.resolve_path("REQUEST_LOG_DB") == data_dir / "logs/requests.db"
    assert settings.resolve_path("INDEX_REGISTRY_DB") == data_dir / "data/index_registry.sqlite"
    assert settings.chroma_dir() == data_dir / "data/chroma_db"
    assert settings.resolve_path("DATA_FILE") == PROJECT_ROOT / "knowledge.txt"


def test_logging_cannot_be_disabled_with_budget_or_quota():
    with pytest.raises(ConfigError):
        load_settings(cli_overrides={"REQUEST_LOG_ENABLED": False})
    settings = load_settings(
        cli_overrides={
            "REQUEST_LOG_ENABLED": False,
            "BUDGET_DAILY_RUB": 0,
            "BUDGET_MONTHLY_RUB": 0,
            "TG_USER_DAILY_LIMIT": 0,
            "TG_USER_RATE_PER_MIN": 0,
        }
    )
    assert not settings.REQUEST_LOG_ENABLED


def test_telegram_requires_admin_token_and_positive_budgets():
    base = {"APP_MODE": "telegram", "TG_BOT_TOKEN": "test-token"}
    with pytest.raises(ConfigError, match="TG_ADMIN_IDS"):
        load_settings(cli_overrides=base)
    with pytest.raises(ConfigError, match="бюджеты"):
        load_settings(
            cli_overrides={**base, "TG_ADMIN_IDS": "123", "BUDGET_DAILY_RUB": 0}
        )
    settings = load_settings(cli_overrides={**base, "TG_ADMIN_IDS": "123"})
    assert settings.TG_MAX_CONCURRENCY == 1


def test_lock_files_do_not_contain_forbidden_ml_packages():
    for name in ("requirements.lock", "requirements-dev.lock"):
        packages = {
            line.split("==", 1)[0].split("[", 1)[0].strip().lower()
            for line in (PROJECT_ROOT / name).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith(("#", "-"))
        }
        assert "torch" not in packages
        assert "sentence-transformers" not in packages


def test_only_console_app_uses_print_for_user_output():
    offenders = []
    for path in (PROJECT_ROOT / "assistant_api").rglob("*.py"):
        if path.name == "app.py":
            continue
        if "print(" in path.read_text(encoding="utf-8"):
            offenders.append(str(path.relative_to(PROJECT_ROOT)))
    assert offenders == []


def test_only_central_working_client_creates_openai_sdk():
    allowed = {
        PROJECT_ROOT / "assistant_api" / "llm_client.py",
        PROJECT_ROOT / "assistant_api" / "evaluate_ragas.py",
    }
    offenders = []
    for path in (PROJECT_ROOT / "assistant_api").rglob("*.py"):
        if path in allowed:
            continue
        text = path.read_text(encoding="utf-8")
        if "OpenAI(" in text:
            offenders.append(str(path.relative_to(PROJECT_ROOT)))
        if path.name != "settings.py" and "OPENAI_API_KEY" in text:
            offenders.append(f"{path.relative_to(PROJECT_ROOT)} reads OPENAI_API_KEY")
    assert offenders == []
