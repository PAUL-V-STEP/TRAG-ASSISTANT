"""Экспорт рабочих журналов для отчёта без сырых БД, секретов и Telegram ID."""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.llm_client import mask_sensitive
from assistant_api.settings import PROJECT_ROOT, load_settings

OUT_DIR = PROJECT_ROOT / "reports" / "runtime_logs"
REDACTED_FIELDS = {"user_id", "username", "chat_id", "admin_id", "from_id"}
SECRET_PATTERNS = [
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"\b(?:sk|sk-proj|sk-ant|key)-[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b"),
]


def sanitized_text(text: str, secrets: list[str]) -> str:
    result = mask_sensitive(text, secrets, limit=None)
    for pattern in SECRET_PATTERNS:
        result = pattern.sub("<redacted>", result)
    return result


def sanitized_value(value, secrets: list[str], field: str = ""):
    if field in REDACTED_FIELDS and value is not None:
        return "<redacted>"
    if isinstance(value, str):
        return sanitized_text(value, secrets)
    if isinstance(value, dict):
        return {key: sanitized_value(item, secrets, key) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitized_value(item, secrets) for item in value]
    return value


def export_database(path: Path, out_dir: Path, secrets: list[str]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        for table in tables:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
                continue
            with (out_dir / f"{table}.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
                for row in conn.execute(f"SELECT * FROM {table}"):
                    record = {
                        key: sanitized_value(row[key], secrets, key)
                        for key in row.keys()
                    }
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> int:
    settings = load_settings()
    secrets = [
        str(value)
        for name, value in settings.values.items()
        if name.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSWORD")) and value
    ]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("app.log", "pipeline.jsonl", "qa_layer.jsonl"):
        source = PROJECT_ROOT / "logs" / name
        if source.exists():
            (OUT_DIR / name).write_text(
                sanitized_text(source.read_text(encoding="utf-8"), secrets),
                encoding="utf-8",
                newline="\n",
            )
    requests = settings.resolve_path("REQUEST_LOG_DB")
    if requests and requests.exists():
        export_database(requests, OUT_DIR / "requests_db", secrets)
    registry = settings.resolve_path("INDEX_REGISTRY_DB")
    if registry and registry.exists():
        export_database(registry, OUT_DIR / "index_registry_db", secrets)
    print(OUT_DIR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
