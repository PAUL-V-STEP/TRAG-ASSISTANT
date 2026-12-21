"""Платный финальный Q-A прогон с блокировкой общего каталога данных."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.logging_setup import configure_logging
from assistant_api.normalization.canonicalizer import require_morph
from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
from assistant_api.quality import run_quality
from assistant_api.settings import load_settings

logger = logging.getLogger(__name__)


def main() -> int:
    settings = load_settings(
        cli_overrides={
            "APP_MODE": "batch",
            "EXACT_CACHE_ENABLED": False,
            "SEMANTIC_CACHE_ENABLED": False,
        }
    )
    require_morph()
    try:
        with ProcessLock(settings.data_dir(), "batch"):
            configure_logging(settings)
            return run_quality(settings)
    except DataDirectoryLocked as exc:
        logger.error("%s", exc)
        return 75


if __name__ == "__main__":
    raise SystemExit(main())
