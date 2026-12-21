"""Размеры баз, JSONL, trace, Chroma и состояние диска без изменения данных."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.settings import load_settings


def path_size(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out")
    args = parser.parse_args()
    settings = load_settings()
    paths = {
        "request_log": settings.resolve_path("REQUEST_LOG_DB"),
        "index_registry": settings.resolve_path("INDEX_REGISTRY_DB"),
        "cache_dir": settings.resolve_path("CACHE_DIR"),
        "chroma": settings.chroma_dir(),
        "pipeline_jsonl": settings.resolve_path("PIPELINE_LOG_FILE"),
        "trace": settings.resolve_path("TRACE_FILE"),
        "app_log": settings.resolve_path("APP_LOG_FILE"),
        "backups": settings.data_dir() / "backups",
    }
    usage = shutil.disk_usage(settings.data_dir())
    report = {
        "bytes": {name: path_size(path) for name, path in paths.items()},
        "jsonl_rotated_bytes": sum(
            path_size(item)
            for item in paths["pipeline_jsonl"].parent.glob(f"{paths['pipeline_jsonl'].stem}-*.jsonl.gz")
        ) if paths["pipeline_jsonl"] else 0,
        "trace_directory_bytes": path_size(paths["trace"].parent) if paths["trace"] else 0,
        "disk": {
            "total": usage.total,
            "used": usage.used,
            "free": usage.free,
            "used_share": usage.used / usage.total,
            "warn_share": settings.DISK_WARN_SHARE,
            "critical_share": settings.DISK_CRITICAL_SHARE,
        },
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        output = Path(args.out)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
