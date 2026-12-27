"""Этап 1: проверки раздела 12.1, которые относятся к данным."""

from __future__ import annotations

from pathlib import Path

from assistant_api.norms.forms import forms_match, normalize_form
from assistant_api.norms.markup import markup_working_text
from assistant_api.norms.store import NormsError, NormsStore
from assistant_api.norms.text import working_text
from assistant_api.norms.tokens import count_tokens
from assistant_api.norms.units import NormValue, needs_human_decision, values_coincide
from assistant_api.pricing import PriceBook

ROOT = Path(__file__).resolve().parents[2]
MANUAL = ROOT / "ТО автолифта АЛ 3У-М6 — версия для RAG V3.txt"

LEAD_INS = [
    "При техническом обслуживании запрещается:",
    "При техническом обслуживании оборудования проводить:",
    "При подготовке автолифта АЛ 3У-М6 к выезду при ежедневном техническом обслуживании (ЕО) проверить:",
    "При ежедневном техническом обслуживании (ЕО) автолифта АЛ 3У-М6 после запуска двигателя проверить:",
    "При ежедневном техническом обслуживании (ЕО) автолифта АЛ 3У-М6 после окончания работы необходимо:",
    "Для санитарной уборки внутри фургона автолифта АЛ 3У-М6 потребуются:",
    "При ТО-1:",
    "При СО:",
    "Проверку состояния гидрожидкости проводить в следующем порядке:",
]


def _manual() -> str:
    return MANUAL.read_text(encoding="utf-8")


def _store(tmp_path: Path, text: str | None = None) -> NormsStore:
    store = NormsStore(tmp_path / "norms.db")
    store.load_revision(
        product_id="al-3u-m6",
        product_name="АЛ 3У-М6",
        document_id="al-3u-m6-to",
        code="ТО",
        title="ТО автолифта АЛ 3У-М6",
        doc_type="руководство",
        revision_id="rev-1",
        label="V3",
        source_name=MANUAL.name,
        text=text if text is not None else _manual(),
    )
    return store


def test_01_minutes_and_hours_coincide_but_operator_needs_decision():
    plain = NormValue("=", 15, "мин")
    hours = NormValue("=", 0.25, "ч")
    minimum = NormValue(">=", 15, "мин")
    assert values_coincide(plain, hours)
    assert needs_human_decision(plain, minimum)


def test_04_norm_change_cancels_decision(tmp_path):
    store = _store(tmp_path)
    text = store.revision_text("rev-1")
    quote = "не менее 15 мин."
    start = text.find(quote)
    section = store.section_for("rev-1", start)
    store.add_topic("t-heat", "время прогрева")
    store.add_draft(
        norm_id="n-1",
        revision_id="rev-1",
        section_id=section,
        quote=quote,
        char_start=start,
        char_end=start + len(quote),
        norm_type="значение",
        topic_id="t-heat",
    )
    store.add_decision("d-1", "t-heat", "совпадают", [["n-1", 1]], "владелец")
    longer = "без нагрузки, не менее 15 мин."
    longer_start = text.find(longer)
    store.change_quote("n-1", longer, longer_start, longer_start + len(longer))
    assert store.decision_state("d-1") == "устарело"
    assert store.topic_state("t-heat") == "очередь"
    store.close()


def test_05_replaced_revision_is_not_available_for_answer(tmp_path):
    store = _store(tmp_path)
    text = store.revision_text("rev-1")
    quote = "не менее 15 мин."
    start = text.find(quote)
    section = store.section_for("rev-1", start)
    store.add_draft(
        norm_id="n-1",
        revision_id="rev-1",
        section_id=section,
        quote=quote,
        char_start=start,
        char_end=start + len(quote),
        norm_type="значение",
    )
    store.approve("n-1", actor="владелец", ban_words=None, show_topic=False)
    assert [row["norm_id"] for row in store.norms_for_answer("al-3u-m6")] == ["n-1"]
    store.replace_revision("al-3u-m6-to", "rev-1")
    assert store.norms_for_answer("al-3u-m6") == []
    store.close()


def test_07_inexact_quote_and_unknown_reference_are_rejected(tmp_path):
    store = _store(tmp_path)
    text = store.revision_text("rev-1")
    quote = "не менее 15 мин."
    start = text.find(quote)
    section = store.section_for("rev-1", start)
    bad = store.check_quote("rev-1", section, "не менее 16 мин.", start, start + len(quote))
    missing = store.check_quote("rev-1", "rev-1:missing", quote, start, start + len(quote))
    assert bad.ok is False and bad.reason == "inexact_quote"
    assert missing.ok is False and missing.reason == "unknown_reference"
    store.close()


def test_26_forms_keep_numbers_and_designations():
    assert forms_match("Прогрев 0,25 ч?", "прогрев 0,25 ч")
    assert "0,25" in normalize_form("Норма 0,25 ч")
    assert "−5" in normalize_form("Температура −5 °C")
    assert "4.3.2" in normalize_form("Пункт 4.3.2")
    assert "3у-м6" in normalize_form("АЛ 3У-М6")
    assert not forms_match("прогрев 15 мин", "прогрев 20 мин")


def test_27_context_line_quote_is_rejected(tmp_path):
    store = _store(tmp_path)
    text = store.revision_text("rev-1")
    line = next(row for row in text.split("\n") if row.startswith("Контекст:"))
    start = text.find(line)
    section = store.section_for("rev-1", start)
    checked = store.check_quote("rev-1", section, line, start, start + len(line))
    assert checked.ok is False and checked.reason == "context_line"
    store.close()


def test_33_working_text_token_count_uses_one_function_and_stays_under_limit():
    work = working_text(_manual())
    assert count_tokens(work) < 6000
    assert count_tokens(work) == 4780
    assert PriceBook().count_text_tokens(work) > 6000


def test_35_nine_lead_ins_including_short_lines():
    found = [span.text for span in markup_working_text(_manual()).lead_ins()]
    assert found == LEAD_INS


def test_36_lead_in_does_not_take_previous_sentence_or_inner_colon():
    markup = markup_working_text(_manual())
    texts = [span.text for span in markup.lead_ins()]
    assert "Проверку состояния гидрожидкости проводить в следующем порядке:" in texts
    assert all("80 °C" not in text for text in texts)
    assert all(not text.startswith("проверить наличие воды:") for text in texts)
    water = next(span for span in markup.items() if "допустимый максимум — 0,5 %" in span.text)
    assert water.text.startswith("проверить наличие воды:")


def test_revision_text_cannot_be_changed(tmp_path):
    store = _store(tmp_path)
    try:
        store.load_revision(
            product_id="al-3u-m6",
            product_name="АЛ 3У-М6",
            document_id="al-3u-m6-to",
            code="ТО",
            title="ТО автолифта АЛ 3У-М6",
            doc_type="руководство",
            revision_id="rev-1",
            label="V3",
            source_name=MANUAL.name,
            text=_manual() + "\nправка",
        )
        raise AssertionError("изменённый текст должен быть отклонён")
    except NormsError:
        pass
    store.close()


def test_ban_without_marked_words_is_not_approved(tmp_path):
    store = _store(tmp_path)
    text = store.revision_text("rev-1")
    quote = "производить смазку и очистку работающего двигателя;"
    start = text.find(quote)
    section = store.section_for("rev-1", start)
    store.add_draft(
        norm_id="n-ban",
        revision_id="rev-1",
        section_id=section,
        quote=quote,
        char_start=start,
        char_end=start + len(quote),
        norm_type="запрет",
        lead_ins=["При техническом обслуживании запрещается:"],
    )
    try:
        store.approve("n-ban", actor="владелец", ban_words=None, show_topic=True)
        raise AssertionError("запрет без отмеченных слов не утверждается")
    except NormsError as exc:
        assert "слова запрета" in str(exc)
    store.close()


def test_norms_db_is_backed_up_and_restored(tmp_path):
    from collections import namedtuple

    from assistant_api.backup import BackupManager
    from assistant_api.disk_guard import DiskGuard
    from assistant_api.index_registry import IndexRegistry
    from assistant_api.request_log import RequestLog
    from assistant_api.restore import restore_backup
    from assistant_api.settings import load_settings
    from assistant_api.context import RequestContext

    usage = namedtuple("Usage", "total used free")
    source = tmp_path / "source"
    settings = load_settings(cli_overrides={"TRAG_DATA_DIR": str(source)})
    log = RequestLog(settings)
    log.create_request(RequestContext(request_no=1, session_id="test"), "norms backup")
    IndexRegistry(settings.resolve_path("INDEX_REGISTRY_DB"))
    chroma = settings.chroma_dir()
    chroma.mkdir(parents=True, exist_ok=True)
    (chroma / "data.bin").write_bytes(b"chroma")
    store = NormsStore(source / "data" / "norms.db")
    store.load_revision(
        product_id="al-3u-m6",
        product_name="АЛ 3У-М6",
        document_id="doc",
        code="ТО",
        title="ТО",
        doc_type="руководство",
        revision_id="rev-1",
        label="1",
        source_name="manual.txt",
        text="4.1. РАЗДЕЛ\n\nТекст редакции.\n",
    )
    store.close()
    guard = DiskGuard(settings, disk_usage=lambda _: usage(1000000, 100000, 900000))
    backup = BackupManager(settings, disk_guard=guard).create_backup(quiesced=True)
    assert backup["created"] is True
    restored = tmp_path / "restored"
    restore_backup(settings, backup["path"], restored)
    copied = NormsStore(restored / "data" / "norms.db")
    assert "Текст редакции." in copied.revision_text("rev-1")
    copied.close()


def test_two_documents_can_be_active_together(tmp_path):
    store = _store(tmp_path, "4.1. РАЗДЕЛ\n\nПервый документ, не менее 15 мин.\n")
    store.load_revision(
        product_id="al-3u-m6",
        product_name="АЛ 3У-М6",
        document_id="other-doc",
        code="ДРУГОЙ",
        title="Другой документ",
        doc_type="инструкция",
        revision_id="rev-other",
        label="1",
        source_name="other.txt",
        text="7.1. РАЗДЕЛ\n\nВторой документ, не менее 20 мин.\n",
    )
    first = store.section_for("rev-1", 0)
    second = store.section_for("rev-other", 0)
    assert first != second
    assert first.startswith("rev-1:")
    assert second.startswith("rev-other:")
    store.close()
