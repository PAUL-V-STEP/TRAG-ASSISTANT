from __future__ import annotations

import logging

from assistant_api.logging_setup import configure_logging


def test_app_log_masks_message_args_and_traceback(tmp_path, stage3_settings):
    settings = stage3_settings(APP_LOG_FILE="logs/test-app.log")
    configure_logging(settings)
    logger = logging.getLogger("trag-test")
    logger.error("plain %s", "sk-test-secret")
    try:
        raise RuntimeError("traceback sk-test-secret")
    except RuntimeError:
        logger.exception("exception sk-test-secret")
    for handler in list(logging.getLogger().handlers):
        handler.flush()
    text = settings.resolve_path("APP_LOG_FILE").read_text(encoding="utf-8")
    assert "sk-test-secret" not in text
    assert "plain ***" in text
    assert "RuntimeError" in text
    for handler in list(logging.getLogger().handlers):
        if getattr(handler, "_trag_handler", False):
            logging.getLogger().removeHandler(handler)
            handler.close()
