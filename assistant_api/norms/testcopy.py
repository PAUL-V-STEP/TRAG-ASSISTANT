"""Тестовая копия реестра для прохода формы. Рабочую базу не меняет."""

from __future__ import annotations

import shutil
from pathlib import Path

from assistant_api.norms.store import NormsStore
from assistant_api.settings import PROJECT_ROOT

SOURCE_DB = PROJECT_ROOT / "data" / "norms.db"
TEST_DB = PROJECT_ROOT / "data" / "norms-test.db"


def prepare_test_copy() -> Path:
    if not SOURCE_DB.exists():
        raise FileNotFoundError("Сначала загрузите руководство: python -m assistant_api.norms load")
    if TEST_DB.exists():
        TEST_DB.unlink()
    shutil.copy2(SOURCE_DB, TEST_DB)
    store = NormsStore(TEST_DB)
    try:
        _seed(store)
    finally:
        store.close()
    return TEST_DB


def _seed(store: NormsStore) -> None:
    revision_id = "al-3u-m6-to-v3"
    text = store.revision_text(revision_id)
    store.add_topic("t-time", "АЛ 3У-М6 / обслуживание / время")
    store.add_topic("t-ban", "АЛ 3У-М6 / безопасность / запрет смазки")
    _draft(
        store,
        "n-test-15",
        revision_id,
        text,
        "не менее 15 мин.",
        "значение",
        "t-time",
        {"operator": ">=", "number": 15, "unit": "мин"},
        "отрицательная температура",
    )
    _draft(
        store,
        "n-test-25",
        revision_id,
        text,
        "Трудоемкость ЕО — 25 мин",
        "значение",
        "t-time",
        {"operator": "=", "number": 25, "unit": "мин"},
        "",
    )
    _draft(
        store,
        "n-test-ban",
        revision_id,
        text,
        "производить смазку и очистку работающего двигателя;",
        "запрет",
        "t-ban",
        None,
        "",
        ["При техническом обслуживании запрещается:"],
    )


def _draft(store, norm_id, revision_id, text, quote, norm_type, topic_id, value, applies, leads=None) -> None:
    start = text.find(quote)
    if start < 0:
        raise RuntimeError(f"В руководстве нет цитаты: {quote}")
    section = store.section_for(revision_id, start)
    store.add_draft(
        norm_id=norm_id,
        revision_id=revision_id,
        section_id=section,
        quote=quote,
        char_start=start,
        char_end=start + len(quote),
        norm_type=norm_type,
        topic_id=topic_id,
        lead_ins=leads or [],
        value=value,
        applies_when=applies,
    )
