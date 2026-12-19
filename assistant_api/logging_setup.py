"""Настройка UTC-логирования со сквозным маскированием секретов."""

from __future__ import annotations

import logging
import time
from logging.handlers import RotatingFileHandler

from assistant_api.llm_client import mask_sensitive


class SecretFilter(logging.Filter):
    def __init__(self, settings):
        super().__init__()
        self.secrets = [
            value
            for name, value in settings.values.items()
            if name.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSWORD"))
        ]

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            record.msg = mask_sensitive(message, self.secrets, limit=None)
            record.args = ()
            if record.exc_info:
                formatter = logging.Formatter()
                record.exc_text = mask_sensitive(
                    formatter.formatException(record.exc_info),
                    self.secrets,
                    limit=None,
                )
                record.exc_info = None
        except Exception:
            # Не выводим исходное сообщение, если маскирование само не удалось.
            record.msg = "Не удалось безопасно отформатировать сообщение журнала"
            record.args = ()
            record.exc_info = None
        return True


def configure_logging(settings) -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, settings.LOG_LEVEL))
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    formatter.converter = time.gmtime

    for handler in list(root.handlers):
        if getattr(handler, "_trag_handler", False):
            root.removeHandler(handler)
            handler.close()

    stream = logging.StreamHandler()
    stream._trag_handler = True
    stream.setFormatter(formatter)
    stream.addFilter(SecretFilter(settings))
    root.addHandler(stream)

    path = settings.resolve_path("APP_LOG_FILE")
    path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        path,
        maxBytes=settings.APP_LOG_MAX_BYTES,
        backupCount=settings.APP_LOG_BACKUPS,
        encoding="utf-8",
    )
    file_handler._trag_handler = True
    file_handler.setFormatter(formatter)
    file_handler.addFilter(SecretFilter(settings))
    root.addHandler(file_handler)
