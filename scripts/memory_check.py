"""Linux production memory check: импорт, готовый индекс и серия запросов."""

from __future__ import annotations

import logging
import resource
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.logging_setup import configure_logging
from assistant_api.process_lock import ProcessLock
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import load_settings

logger = logging.getLogger(__name__)

QUERIES = [
    "Какие виды технического обслуживания предусмотрены?",
    "Как часто проводится ТО-1?",
    "Какова трудоёмкость ЕО зимой?",
    "Сколько моющего средства нужно на 10 л воды?",
    "Когда проводится сезонное обслуживание?",
]
MAX_RSS_KIB = 800 * 1024


def main() -> int:
    if not sys.platform.startswith("linux"):
        logger.error("memory_check предназначен для Linux/VPS")
        return 2
    settings = load_settings(cli_overrides={"APP_MODE": "batch"})
    with ProcessLock(settings.data_dir(), "batch"):
        configure_logging(settings)
        pipeline = RAGPipeline(settings=settings)
        for query in QUERIES:
            result = pipeline.query(query, source="batch", session_id="memory-check")
            if result.get("error_code"):
                logger.error("Проверка памяти остановлена: %s", result["error_code"])
                return 1
        rss_kib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        logger.info("Max RSS: %.1f MiB", rss_kib / 1024)
        if rss_kib > MAX_RSS_KIB:
            logger.error("MemoryMax=800M превышен; развёртывание остановлено")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
