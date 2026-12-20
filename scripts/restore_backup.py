"""Проверка/восстановление backup; существующие данные не перезаписываются."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.logging_setup import configure_logging
from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
from assistant_api.restore import restore_backup
from assistant_api.settings import load_settings

logger = logging.getLogger(__name__)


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
            result = restore_backup(settings, args.backup, target, verify_only=True)
            logger.info("Backup проверен: %s", result)
            return 0
        with ProcessLock(target, "restore"):
            configure_logging(settings)
            result = restore_backup(settings, args.backup, target)
            logger.info("Восстановление проверено: %s", result)
            return 0
    except DataDirectoryLocked as exc:
        logger.error("%s; остановите trag-bot", exc)
        return 75
    except Exception as exc:
        logger.error("Восстановление не выполнено: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
