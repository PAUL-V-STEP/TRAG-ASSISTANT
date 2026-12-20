"""Согласованный backup при остановленной службе и свободном TRAG_DATA_DIR."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.backup import BackupManager
from assistant_api.logging_setup import configure_logging
from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
from assistant_api.settings import load_settings

logger = logging.getLogger(__name__)


def main() -> int:
    settings = load_settings()
    try:
        with ProcessLock(settings.data_dir(), "backup"):
            configure_logging(settings)
            result = BackupManager(settings).create_backup(quiesced=True)
            logger.info("Backup: %s", result)
            return 0 if result["created"] else 1
    except DataDirectoryLocked as exc:
        logger.error("%s; сначала остановите trag-bot", exc)
        return 75


if __name__ == "__main__":
    raise SystemExit(main())
