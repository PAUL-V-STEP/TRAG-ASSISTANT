"""Единая конфигурация TRAG-ассистента."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Optional

from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parent.parent
logger = logging.getLogger(__name__)

SECRET_SUFFIXES = ("_KEY", "_TOKEN", "_SECRET", "_PASSWORD")

DATA_RELATIVE_PATHS = {
    "CHROMA_DIR",
    "PIPELINE_LOG_FILE",
    "CACHE_DIR",
    "REQUEST_LOG_DB",
    "INDEX_REGISTRY_DB",
    "APP_LOG_FILE",
    "TRACE_FILE",
    "BATCH_OUTPUT_DIR",
}

BOOL_TRUE = {"true", "1", "yes"}
BOOL_FALSE = {"false", "0", "no"}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: str
    default: Any
    enum: tuple[str, ...] | None = None
    min_v: float | None = None
    max_v: float | None = None
    allow_empty: bool = False


# Имена совпадают с env.example и таблицей 6.3.
SPECS: tuple[FieldSpec, ...] = (
    FieldSpec("APP_MODE", "enum", "console", enum=("console", "batch", "telegram")),
    FieldSpec("APP_PROFILE", "enum", "dev", enum=("dev", "production")),
    FieldSpec("ENV_FILE", "path", ""),
    FieldSpec("TRAG_DATA_DIR", "path", "."),
    FieldSpec("DATA_FILE", "path", "ТО автолифта АЛ 3У-М6 — версия для RAG V3.txt"),
    FieldSpec("CHROMA_DIR", "path", "data/chroma_db"),
    FieldSpec("KB_COLLECTION_PREFIX", "str", "kb__"),
    FieldSpec("RETRIEVER_TOP_K", "int", 3, min_v=1, max_v=20),
    FieldSpec("LLM_PROVIDER", "enum", "proxyapi", enum=("proxyapi",)),
    FieldSpec("PROXYAPI_API_KEY", "str", ""),
    FieldSpec("PROXYAPI_BASE_URL", "str", "https://api.proxyapi.ru/v1"),
    FieldSpec("PROXYAPI_BALANCE_URL", "str", "https://api.proxyapi.ru/proxyapi/balance"),
    FieldSpec("LLM_MODEL", "enum", "openai/gpt-6-luna", enum=("openai/gpt-6-luna",)),
    FieldSpec("LLM_REASONING_EFFORT", "enum", "none", enum=("none",)),
    FieldSpec("LLM_MAX_TOKENS", "int", 500, min_v=1),
    FieldSpec("LLM_RETRIES", "int", 2, min_v=0, max_v=10),
    FieldSpec("LLM_TIMEOUT_S", "float", 60.0, min_v=1, max_v=120),
    FieldSpec("LLM_TEMPERATURE", "float", 0.3, min_v=0, max_v=2),
    FieldSpec("EMBEDDING_MODEL", "enum", "openai/text-embedding-3-small", enum=("openai/text-embedding-3-small",)),
    FieldSpec("EMBEDDING_DIMENSIONS", "int", 1536, min_v=1),
    FieldSpec("EMBED_BATCH_SIZE", "int", 100, min_v=1, max_v=100),
    FieldSpec("CHUNKER_VERSION", "enum", "2", enum=("1", "2")),
    FieldSpec("CHUNK_SIZE", "int", 500, min_v=50),
    FieldSpec("CHUNK_OVERLAP", "int", 100, min_v=0),
    FieldSpec(
        "SECTION_CONTEXT_PREFIX",
        "str",
        "Контекст:",
        allow_empty=True,
    ),
    FieldSpec("HEADING_MAX_CHARS", "int", 120, min_v=20, max_v=500),
    FieldSpec("CONTEXT_UNITS_K", "int", 4, min_v=1, max_v=20),
    FieldSpec("RETRIEVER_CANDIDATE_K", "int", 20, min_v=1, max_v=200),
    FieldSpec("RETRIEVER_LEXICAL_K", "int", 20, min_v=1, max_v=200),
    FieldSpec("RETRIEVER_SEMANTIC_WEIGHT", "float", 0.7, min_v=0, max_v=1),
    FieldSpec("RETRIEVER_LEXICAL_WEIGHT", "float", 0.3, min_v=0, max_v=1),
    FieldSpec("RETRIEVER_MMR_LAMBDA", "float", 0.75, min_v=0, max_v=1),
    FieldSpec("RETRIEVER_VERSION", "int", 3, min_v=1),
    FieldSpec("ASSEMBLY_VERSION", "int", 1, min_v=1),
    FieldSpec("CONTEXT_MAX_CHARS", "int", 6000, min_v=1000, max_v=12000),
    FieldSpec("CONTEXT_MIN_UNIT_CHARS", "int", 300, min_v=100, max_v=1000),
    FieldSpec("SECTION_MAX_CHARS", "int", 2000, min_v=500),
    FieldSpec("SECTION_WINDOW_RADIUS", "int", 1, min_v=0, max_v=5),
    FieldSpec("REF_EXPAND_ENABLED", "bool", False),
    FieldSpec("REF_UNITS_K", "int", 1, min_v=0, max_v=2),
    FieldSpec("REF_NOTICE_VERSION", "int", 1, min_v=1),
    FieldSpec("REF_NOTICE_MAX", "int", 2, min_v=0, max_v=5),
    FieldSpec("REF_NOTICE_FALLBACK_RATIO", "int", 80, min_v=60, max_v=100),
    FieldSpec(
        "REF_NOTICE_TEMPLATE",
        "str",
        "Примечание. Дополнительная информация может содержаться в документе «{title}», которого нет в моей базе знаний.",
    ),
    FieldSpec("REFS_REQUIRE_MAPPED", "bool", False),
    FieldSpec("REF_FUZZY_SUGGEST_RATIO", "int", 90, min_v=50, max_v=100),
    FieldSpec("DB_WRITE_LOCK_TIMEOUT_S", "float", 10.0, min_v=1, max_v=60),
    FieldSpec("LOG_LEVEL", "enum", "INFO", enum=("DEBUG", "INFO", "WARNING", "ERROR")),
    FieldSpec("PIPELINE_LOG_FILE", "path", "logs/pipeline.jsonl"),
    FieldSpec("PIPELINE_LOG_MAX_BYTES", "int", 52428800, min_v=1),
    FieldSpec("INPUT_FIX_ENABLED", "bool", True),
    FieldSpec("HOMOGLYPH_FIX_ENABLED", "bool", True),
    FieldSpec("CAPSLOCK_FIX_ENABLED", "bool", True),
    FieldSpec("LAYOUT_FIX_ENABLED", "bool", True),
    FieldSpec("LAYOUT_AUTO_MIN_RATIO", "float", 0.8, min_v=0, max_v=1),
    FieldSpec("LAYOUT_CONFIRM_MIN_RATIO", "float", 0.5, min_v=0, max_v=1),
    FieldSpec("LAYOUT_MIN_LATIN_TOKENS", "int", 2, min_v=1, max_v=10),
    FieldSpec("LAYOUT_UNCLEAR_ACTION", "enum", "confirm", enum=("confirm", "answer_with_note", "ignore")),
    FieldSpec("LAYOUT_CONTEXT_BONUS", "float", 0.1, min_v=0, max_v=0.5),
    FieldSpec("LAYOUT_LATIN_WHITELIST_FILE", "path", "assistant_api/data/latin_whitelist.yaml"),
    FieldSpec("NORMALIZATION_ENABLED", "bool", True),
    FieldSpec("CONTEXTUALIZATION_ENABLED", "bool", True),
    FieldSpec("CANONICALIZATION_ENABLED", "bool", True),
    FieldSpec("NORMALIZER_MODEL", "enum", "openai/gpt-6-luna", enum=("openai/gpt-6-luna",)),
    FieldSpec("NORMALIZER_MAX_TOKENS", "int", 200, min_v=1),
    FieldSpec("NORMALIZER_TIMEOUT_S", "float", 6.0, min_v=1, max_v=30),
    FieldSpec("NORMALIZER_VERSION", "str", "3"),
    FieldSpec("LEMMA_RULES_VERSION", "str", "2"),
    FieldSpec("HISTORY_TURNS", "int", 3, min_v=0, max_v=10),
    FieldSpec("SESSION_MEMORY_MAX", "int", 1000, min_v=1, max_v=100000),
    FieldSpec("HISTORY_GATE_SHORT_TOKENS", "int", 4, min_v=1, max_v=20),
    FieldSpec("HISTORY_ANSWER_MAX_CHARS", "int", 500, min_v=100, max_v=5000),
    FieldSpec("REWRITE_MAX_RATIO", "float", 4.0, min_v=1, max_v=10),
    FieldSpec("FUZZY_CUTOFF", "int", 88, min_v=50, max_v=100),
    FieldSpec("GLOSSARY_EXTRA_FILE", "path", "assistant_api/data/glossary_extra.yaml"),
    FieldSpec("GLOSSARY_CANONICAL_FILE", "path", "assistant_api/data/glossary_canonical.yaml"),
    FieldSpec("EXACT_CACHE_ENABLED", "bool", True),
    FieldSpec("SEMANTIC_CACHE_ENABLED", "bool", True),
    FieldSpec("SEMANTIC_CACHE_MIN_SIMILARITY", "float", 0.88, min_v=0, max_v=1),
    FieldSpec("SEMANTIC_CACHE_STRICT_MIN_SIMILARITY", "float", 0.97, min_v=0, max_v=1),
    FieldSpec("SEMANTIC_CACHE_TOP_K", "int", 20, min_v=1, max_v=20),
    FieldSpec("SEMANTIC_CACHE_TTL_S", "int", 0, min_v=0),
    FieldSpec("SEMANTIC_CACHE_FILTERS_ENABLED", "bool", True),
    FieldSpec("CACHE_INDEX_PREFIX", "str", "cache__"),
    FieldSpec("CACHE_DIR", "path", "cache"),
    FieldSpec("CACHE_TTL_S", "int", 0, min_v=0),
    FieldSpec("CACHE_STORE_FALLBACK", "bool", False),
    FieldSpec("REQUEST_LOG_ENABLED", "bool", True),
    FieldSpec("REQUEST_LOG_DB", "path", "logs/requests.db"),
    FieldSpec("INDEX_REGISTRY_DB", "path", "data/index_registry.sqlite"),
    FieldSpec("APP_LOG_FILE", "path", "logs/app.log"),
    FieldSpec("APP_LOG_MAX_BYTES", "int", 5242880, min_v=1),
    FieldSpec("APP_LOG_BACKUPS", "int", 5, min_v=0),
    FieldSpec("DISPLAY_TZ", "str", "Europe/Moscow"),
    FieldSpec("ADMIN_SUMMARY_ENABLED", "bool", True),
    FieldSpec("ADMIN_SUMMARY_TIME", "str", "09:00"),
    FieldSpec("PRICE_SAFETY_FACTOR", "float", 1.2, min_v=1.0),
    FieldSpec("BUDGET_DAILY_RUB", "float", 100.0, min_v=0),
    FieldSpec("BUDGET_MONTHLY_RUB", "float", 1000.0, min_v=0),
    FieldSpec("BUDGET_WARN_SHARE", "float", 0.8, min_v=0, max_v=1),
    FieldSpec("BALANCE_CHECK_INTERVAL_S", "int", 900, min_v=1),
    FieldSpec("BALANCE_LOW_RUB", "float", 200.0, min_v=0),
    FieldSpec("BALANCE_CRITICAL_RUB", "float", 50.0, min_v=0),
    FieldSpec("BALANCE_HYSTERESIS_RUB", "float", 20.0, min_v=0),
    FieldSpec("BALANCE_ALERT_REPEAT_S", "int", 21600, min_v=0),
    FieldSpec("DISK_CHECK_INTERVAL_S", "int", 900, min_v=1),
    FieldSpec("DISK_WARN_SHARE", "float", 0.8, min_v=0, max_v=1),
    FieldSpec("DISK_CRITICAL_SHARE", "float", 0.9, min_v=0, max_v=1),
    FieldSpec("TG_BOT_TOKEN", "str", ""),
    FieldSpec("TG_ADMIN_IDS", "list", ""),
    FieldSpec("TG_ALLOWED_IDS", "list", ""),
    FieldSpec("TG_MAX_CONCURRENCY", "int", 1, min_v=1, max_v=1),
    FieldSpec("TG_SESSION_TTL_S", "int", 3600, min_v=1),
    FieldSpec("TG_USER_DAILY_LIMIT", "int", 10, min_v=0),
    FieldSpec("TG_USER_RATE_PER_MIN", "int", 5, min_v=0),
    FieldSpec("TG_SHOW_SOURCE", "bool", True),
    FieldSpec("RAGAS_JUDGE_MODEL", "str", "gpt-6-luna"),
    FieldSpec("RAGAS_CASES_FILE", "path", "assistant_api/data/qa/ragas_cases.yaml"),
    FieldSpec("OPENAI_API_KEY", "str", ""),
    FieldSpec("FACT_MATCH_VERSION", "str", "2"),
    FieldSpec("MISSING_DOCS_FILE", "path", "missing_docs.yaml"),
    FieldSpec("TRACE_MODE", "enum", "off", enum=("off", "summary", "full")),
    FieldSpec("TRACE_OUTPUT", "enum", "console", enum=("console", "file", "both")),
    FieldSpec("TRACE_FILE", "path", "logs/trace.jsonl"),
    FieldSpec("TRACE_SHOW_PROMPT", "bool", True),
    FieldSpec("TRACE_MAX_CHARS", "int", 4000, min_v=0),
    FieldSpec("TRACE_SHOW_CANDIDATES", "int", 5, min_v=0, max_v=20),
    FieldSpec("TRACE_COLOR", "enum", "auto", enum=("auto", "on", "off")),
    FieldSpec("BATCH_INPUT_FILE", "path", ""),
    FieldSpec("BATCH_FORMAT", "enum", "auto", enum=("auto", "txt", "yaml", "jsonl", "csv")),
    FieldSpec("BATCH_STAGE", "enum", "full", enum=("input_fix", "normalize", "retrieve", "full")),
    FieldSpec("BATCH_OUTPUT_DIR", "path", "reports/batch"),
    FieldSpec("BATCH_PROFILES", "list", ""),
    FieldSpec("BATCH_COMPARE_WITH", "path", ""),
    FieldSpec("BATCH_HISTORY_MODE", "enum", "fixed", enum=("fixed", "live")),
    FieldSpec("BATCH_STOP_ON_ERROR", "bool", False),
    FieldSpec("BATCH_REPEAT", "int", 1, min_v=1, max_v=10),
    FieldSpec("BATCH_TRACE", "bool", True),
    FieldSpec("BATCH_FAIL_UNDER", "float", 1.0, min_v=0, max_v=1),
    FieldSpec("BATCH_LIMIT", "int", 0, min_v=0),
    FieldSpec("BATCH_FILTER_TAGS", "list", ""),
)

SPEC_BY_NAME = {s.name: s for s in SPECS}


def _parse_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    data = dotenv_values(path)
    return {k: v for k, v in data.items() if k and v is not None}


def mask_secret(name: str, value: Any) -> Any:
    if not any(name.endswith(s) for s in SECRET_SUFFIXES):
        return value
    text = str(value or "")
    if len(text) <= 4:
        return "…"
    return f"{text[:2]}…{text[-4:]}"


def _parse_bool(name: str, raw: str, source: str) -> bool:
    key = raw.strip().lower()
    if key in BOOL_TRUE:
        return True
    if key in BOOL_FALSE:
        return False
    raise ConfigError(
        f"{name}={raw!r} ({source}): допустимо true/false/1/0/yes/no"
    )


def _parse_value(spec: FieldSpec, raw: str, source: str) -> Any:
    text = raw.strip()
    if spec.kind == "bool":
        return _parse_bool(spec.name, text, source)
    if spec.kind == "int":
        try:
            val = int(text)
        except ValueError as exc:
            raise ConfigError(f"{spec.name}={raw!r} ({source}): ожидается int") from exc
        if spec.min_v is not None and val < spec.min_v:
            raise ConfigError(f"{spec.name}={val} ({source}): минимум {spec.min_v}")
        if spec.max_v is not None and val > spec.max_v:
            raise ConfigError(f"{spec.name}={val} ({source}): максимум {spec.max_v}")
        return val
    if spec.kind == "float":
        try:
            val = float(text.replace(",", "."))
        except ValueError as exc:
            raise ConfigError(f"{spec.name}={raw!r} ({source}): ожидается float") from exc
        if spec.min_v is not None and val < spec.min_v:
            raise ConfigError(f"{spec.name}={val} ({source}): минимум {spec.min_v}")
        if spec.max_v is not None and val > spec.max_v:
            raise ConfigError(f"{spec.name}={val} ({source}): максимум {spec.max_v}")
        return val
    if spec.kind == "enum":
        if text not in spec.enum:
            raise ConfigError(
                f"{spec.name}={raw!r} ({source}): допустимо {list(spec.enum)}"
            )
        return text
    if spec.kind == "range":
        parts = text.split(":")
        if len(parts) != 3:
            raise ConfigError(f"{spec.name}={raw!r} ({source}): формат начало:конец:шаг")
        try:
            start, end, step = (float(p) for p in parts)
        except ValueError as exc:
            raise ConfigError(f"{spec.name}={raw!r} ({source}): числа в range") from exc
        if step <= 0:
            raise ConfigError(f"{spec.name}={raw!r} ({source}): шаг > 0")
        return text
    if spec.kind == "list":
        return text
    return text


@dataclass
class Settings:
    values: dict[str, Any]
    sources: dict[str, str]

    def __getattr__(self, name: str) -> Any:
        if name in self.values:
            return self.values[name]
        raise AttributeError(name)

    def get(self, name: str) -> Any:
        return self.values[name]

    def source_of(self, name: str) -> str:
        return self.sources.get(name, "default")

    def data_dir(self) -> Path:
        path = Path(self.values["TRAG_DATA_DIR"])
        return path if path.is_absolute() else PROJECT_ROOT / path

    def resolve_path(self, name: str) -> Optional[Path]:
        raw = self.values.get(name) or ""
        if not raw:
            return None
        path = Path(raw)
        if not path.is_absolute():
            base = self.data_dir() if name in DATA_RELATIVE_PATHS else PROJECT_ROOT
            path = base / path
        return path

    def data_file(self) -> Path:
        path = self.resolve_path("DATA_FILE")
        if path is None:
            raise ConfigError("DATA_FILE пуст")
        return path

    def chroma_dir(self) -> Path:
        path = self.resolve_path("CHROMA_DIR")
        if path is None:
            raise ConfigError("CHROMA_DIR пуст")
        return path

    def as_table(self, names: list[str] | None = None) -> list[tuple[str, Any, str]]:
        keys = names or [s.name for s in SPECS]
        rows = []
        for key in keys:
            rows.append((key, mask_secret(key, self.values[key]), self.sources[key]))
        return rows

    def with_overrides(self, overrides: dict[str, Any], source: str = "cli") -> "Settings":
        values = dict(self.values)
        sources = dict(self.sources)
        for key, raw in overrides.items():
            if key not in SPEC_BY_NAME:
                continue
            if raw is None:
                continue
            spec = SPEC_BY_NAME[key]
            values[key] = _parse_value(spec, str(raw), source)
            sources[key] = source
        _cross_validate(values, sources)
        return Settings(values=values, sources=sources)


def _cross_validate(values: dict[str, Any], sources: dict[str, str]) -> None:
    confirm = values["LAYOUT_CONFIRM_MIN_RATIO"]
    auto = values["LAYOUT_AUTO_MIN_RATIO"]
    if confirm > auto:
        raise ConfigError(
            f"LAYOUT_CONFIRM_MIN_RATIO={confirm} ({sources['LAYOUT_CONFIRM_MIN_RATIO']}) "
            f"> LAYOUT_AUTO_MIN_RATIO={auto}"
        )
    if values["SEMANTIC_CACHE_MIN_SIMILARITY"] > values["SEMANTIC_CACHE_STRICT_MIN_SIMILARITY"]:
        raise ConfigError(
            "SEMANTIC_CACHE_MIN_SIMILARITY не должен быть выше "
            "SEMANTIC_CACHE_STRICT_MIN_SIMILARITY"
        )
    if values["CHUNK_OVERLAP"] >= values["CHUNK_SIZE"]:
        raise ConfigError("CHUNK_OVERLAP должен быть меньше CHUNK_SIZE")
    if abs(values["RETRIEVER_SEMANTIC_WEIGHT"] + values["RETRIEVER_LEXICAL_WEIGHT"] - 1) > 1e-9:
        raise ConfigError("Веса RETRIEVER_SEMANTIC_WEIGHT и RETRIEVER_LEXICAL_WEIGHT должны в сумме давать 1")
    if values["SECTION_MAX_CHARS"] > values["CONTEXT_MAX_CHARS"]:
        raise ConfigError("SECTION_MAX_CHARS не должен превышать CONTEXT_MAX_CHARS")
    if not re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d$", values["ADMIN_SUMMARY_TIME"]):
        raise ConfigError("ADMIN_SUMMARY_TIME должен иметь формат HH:MM")
    if values["EMBEDDING_DIMENSIONS"] != 1536:
        raise ConfigError("EMBEDDING_DIMENSIONS=1536 обязателен для text-embedding-3-small")
    if values["PROXYAPI_BASE_URL"] != "https://api.proxyapi.ru/v1":
        raise ConfigError("PROXYAPI_BASE_URL должен быть https://api.proxyapi.ru/v1")
    if values["DISK_WARN_SHARE"] >= values["DISK_CRITICAL_SHARE"]:
        raise ConfigError("DISK_WARN_SHARE должен быть меньше DISK_CRITICAL_SHARE")
    if values["BALANCE_CRITICAL_RUB"] > values["BALANCE_LOW_RUB"]:
        raise ConfigError("BALANCE_CRITICAL_RUB не должен превышать BALANCE_LOW_RUB")

    quotas_enabled = values["TG_USER_DAILY_LIMIT"] > 0 or values["TG_USER_RATE_PER_MIN"] > 0
    accounting_required = (
        values["BUDGET_DAILY_RUB"] > 0
        or values["BUDGET_MONTHLY_RUB"] > 0
        or quotas_enabled
    )
    if not values["REQUEST_LOG_ENABLED"] and accounting_required:
        raise ConfigError(
            "REQUEST_LOG_ENABLED=false допускается только при нулевых бюджетах и квотах"
        )
    if values["APP_PROFILE"] == "production":
        required = {
            "REQUEST_LOG_ENABLED": True,
            "EXACT_CACHE_ENABLED": True,
            "SEMANTIC_CACHE_ENABLED": True,
            "TG_MAX_CONCURRENCY": 1,
            "LLM_REASONING_EFFORT": "none",
            "LLM_PROVIDER": "proxyapi",
            "ADMIN_SUMMARY_ENABLED": True,
        }
        for name, expected in required.items():
            if values[name] != expected:
                raise ConfigError(f"production требует {name}={expected!r}")
        if values["BUDGET_DAILY_RUB"] <= 0 or values["BUDGET_MONTHLY_RUB"] <= 0:
            raise ConfigError("production требует положительные суточный и месячный бюджеты")
        if values["LOG_LEVEL"] == "DEBUG":
            raise ConfigError("production запрещает LOG_LEVEL=DEBUG")
        data_dir = Path(values["TRAG_DATA_DIR"])
        if not data_dir.is_absolute() or data_dir.resolve().is_relative_to(PROJECT_ROOT.resolve()):
            raise ConfigError("production требует абсолютный TRAG_DATA_DIR вне PROJECT_ROOT")
        for name in sorted(DATA_RELATIVE_PATHS):
            path = Path(values[name])
            resolved = path if path.is_absolute() else data_dir / path
            if resolved.resolve().is_relative_to(PROJECT_ROOT.resolve()):
                raise ConfigError(f"production требует путь {name} вне PROJECT_ROOT")
        missing_path = Path(values["MISSING_DOCS_FILE"])
        if not missing_path.is_absolute():
            missing_path = PROJECT_ROOT / missing_path
        if missing_path.exists():
            import yaml

            catalog = yaml.safe_load(missing_path.read_text(encoding="utf-8")) or {}
            has_draft = any(
                row.get("verified_by") == "draft"
                for row in catalog.get("documents") or []
                if isinstance(row, dict)
            )
            if not has_draft and not values["REFS_REQUIRE_MAPPED"]:
                raise ConfigError("production требует REFS_REQUIRE_MAPPED=true для проверенного каталога")

    if values["APP_MODE"] == "telegram":
        if not values["REQUEST_LOG_ENABLED"]:
            raise ConfigError("Для Telegram журнал запросов обязателен")
        if not values["TG_BOT_TOKEN"]:
            raise ConfigError("TG_BOT_TOKEN обязателен для Telegram")
        try:
            admin_ids = [
                int(item.strip())
                for item in values["TG_ADMIN_IDS"].split(",")
                if item.strip()
            ]
        except ValueError as exc:
            raise ConfigError("TG_ADMIN_IDS должен содержать числовые Telegram ID") from exc
        if not admin_ids or any(item <= 0 for item in admin_ids):
            raise ConfigError("TG_ADMIN_IDS должен содержать хотя бы один корректный ID")
        if not values["TG_ALLOWED_IDS"] and (
            values["BUDGET_DAILY_RUB"] <= 0 or values["BUDGET_MONTHLY_RUB"] <= 0
        ):
            raise ConfigError("Для открытого Telegram-бота бюджеты должны быть больше 0")


_warned_removed: set[tuple[str, ...]] = set()


def _is_removed(name: str) -> bool:
    return name.startswith("QA_") or name in {"NORMS_MODE", "LOG_QA_CANDIDATES"}


def _check_removed_settings(*sources) -> None:
    """Слой Q-A и реестр норм удалены в 1.6.0; источники — в порядке приоритета."""
    found: dict[str, str] = {}
    for mapping in sources:
        for name, raw in mapping.items():
            if _is_removed(name) and raw is not None and str(raw).strip():
                found.setdefault(name, str(raw).strip())
    if found.get("QA_LAYER_ENABLED", "false").lower() not in BOOL_FALSE:
        raise ConfigError("QA_LAYER_ENABLED: слой Q-A удалён в 1.6.0; удалите параметр или задайте false")
    if found.get("NORMS_MODE", "off").lower() != "off":
        raise ConfigError("NORMS_MODE: реестр норм удалён в 1.6.0; удалите параметр или задайте off")
    names = tuple(sorted(found))
    if names and names not in _warned_removed:
        _warned_removed.add(names)
        logger.warning("Параметры удалённых слоёв не действуют, их можно убрать: %s", ", ".join(names))


def load_settings(
    cli_overrides: dict[str, Any] | None = None,
    env_file: str | None = None,
) -> Settings:
    dotenv_path = PROJECT_ROOT / ".env"
    dotenv_map = _parse_env_file(dotenv_path)

    process_env_file = env_file or os.environ.get("ENV_FILE") or dotenv_map.get("ENV_FILE") or ""
    profile_map: dict[str, str] = {}
    profile_source_label = "ENV_FILE"
    if process_env_file:
        p = Path(process_env_file)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        if not p.exists():
            raise ConfigError(f"ENV_FILE={process_env_file!r}: файл не найден")
        profile_map = _parse_env_file(p)

    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    cli_overrides = cli_overrides or {}
    _check_removed_settings(cli_overrides, os.environ, profile_map, dotenv_map)

    for spec in SPECS:
        name = spec.name
        if name == "OPENAI_API_KEY":
            # Секрет RAGAS читает только evaluate_ragas.py, не рабочий Settings.
            values[name] = ""
            sources[name] = "restricted"
            continue
        if name in cli_overrides and cli_overrides[name] is not None and (
            spec.allow_empty or str(cli_overrides[name]) != ""
        ):
            values[name] = _parse_value(spec, str(cli_overrides[name]), "cli")
            sources[name] = "cli"
            continue
        if name in os.environ and (spec.allow_empty or os.environ[name] != ""):
            values[name] = _parse_value(spec, os.environ[name], "env")
            sources[name] = "env"
            continue
        if name in profile_map and (spec.allow_empty or profile_map[name] != ""):
            values[name] = _parse_value(spec, profile_map[name], profile_source_label)
            sources[name] = profile_source_label
            continue
        if name in dotenv_map and (spec.allow_empty or dotenv_map[name] != ""):
            values[name] = _parse_value(spec, dotenv_map[name], ".env")
            sources[name] = ".env"
            continue
        values[name] = spec.default
        sources[name] = "default"

    if process_env_file and sources.get("ENV_FILE") == "default":
        values["ENV_FILE"] = process_env_file
        sources["ENV_FILE"] = "env" if "ENV_FILE" in os.environ else profile_source_label

    _cross_validate(values, sources)
    return Settings(values=values, sources=sources)


_SETTINGS: Settings | None = None


def get_settings(reload: bool = False, **kwargs) -> Settings:
    global _SETTINGS
    if _SETTINGS is None or reload:
        _SETTINGS = load_settings(**kwargs)
    return _SETTINGS


def setting_names() -> list[str]:
    return [s.name for s in SPECS]
