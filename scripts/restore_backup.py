"""Проверка manifest и staged-восстановление только в пустой TRAG_DATA_DIR."""

from __future__ import annotations

import argparse
import gc
import hashlib
import logging
import shutil
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.backup import verify_backup_manifest
from assistant_api.logging_setup import configure_logging
from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
from assistant_api.restore import restore_backup
from assistant_api.settings import load_settings

logger = logging.getLogger(__name__)


def _journal_and_trace_paths(manifest: dict) -> list[tuple[str, dict]]:
    allowed = []
    pipeline = manifest.get("pipeline_jsonl", {})
    if pipeline.get("path"):
        allowed.append((pipeline["path"], pipeline))
    for item in manifest.get("rotated_parts", []):
        if item.get("path"):
            allowed.append((item["path"], item))
    for item in manifest.get("trace_files", []):
        if item.get("path"):
            allowed.append((item["path"], item))
    return allowed


def _copy_journal_and_trace(source: Path, staging: Path, manifest: dict) -> None:
    file_entries = {entry["path"]: entry for entry in manifest["files"]}
    for raw_path, _ in _journal_and_trace_paths(manifest):
        relative = Path(raw_path)
        if relative.is_absolute() or relative.drive or ".." in relative.parts:
            raise ValueError(f"Небезопасный путь восстановления: {raw_path}")
        entry = file_entries[relative.as_posix()]
        origin = source / relative
        destination = staging / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, destination)
        copied = destination.read_bytes()
        if len(copied) != entry["size"] or hashlib.sha256(copied).hexdigest() != entry["sha256"]:
            raise ValueError(f"Размер/SHA-256 восстановленного файла не совпадает: {raw_path}")


def staged_restore(settings, backup: str | Path, target: str | Path) -> dict:
    """Сначала проверяет backup, затем собирает staging; существующие данные не заменяет."""
    source = Path(backup)
    manifest = verify_backup_manifest(source)
    destination = Path(target)
    with ProcessLock(destination, "restore"):
        occupied = [path for path in destination.iterdir() if path.name != "trag.run.lock"]
        if occupied:
            raise FileExistsError("Каталог восстановления должен быть пустым; существующие данные не перезаписываются")
        staging = destination / f".restore-staging-{uuid.uuid4().hex}"
        published = []
        try:
            result = restore_backup(settings, source, staging)
            # assistant_api.restore использует Connection как context manager без close().
            gc.collect()
            _copy_journal_and_trace(source, staging, manifest)
            result["target"] = str(destination)
            for item in staging.iterdir():
                target_item = destination / item.name
                if target_item.exists():
                    raise FileExistsError(f"Отказ от перезаписи: {target_item}")
                shutil.move(str(item), str(target_item))
                published.append(target_item)
            result["staging_published"] = True
            return result
        except Exception:
            # Откатываем только файлы, созданные этой попыткой в пустом каталоге.
            for item in reversed(published):
                if item.is_dir():
                    shutil.rmtree(item)
                elif item.exists():
                    item.unlink()
            raise
        finally:
            shutil.rmtree(staging, ignore_errors=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backup", required=True)
    parser.add_argument("--target")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args(argv)
    settings = load_settings()
    target = Path(args.target) if args.target else settings.data_dir()
    try:
        if args.verify_only:
            verify_backup_manifest(args.backup)
            result = restore_backup(settings, args.backup, target, verify_only=True)
            logger.info("Backup проверен: %s", result)
            return 0
        configure_logging(settings)
        result = staged_restore(settings, args.backup, target)
        logger.info("Восстановление выполнено из staging: %s", result)
        return 0
    except DataDirectoryLocked as exc:
        logger.error("%s; остановите trag-bot", exc)
        return 75
    except Exception as exc:
        logger.error("Восстановление не выполнено: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
