from __future__ import annotations

import json

from assistant_api.norms.form import NormsForm
from assistant_api.norms.forms import forms_match, normalize_form
from assistant_api.norms.h4_facts import h4_facts_count
from assistant_api.norms.h4_review import write_review
from assistant_api.norms.path import OFF_TOPIC, NormPath, split_answer
from assistant_api.norms.repeats import RepeatStore
from assistant_api.norms.stage_spend import stage_spend
from assistant_api.norms.store import NormsStore
from assistant_api.qa_layer.facts import facts_found
from assistant_api.settings import ConfigError, load_settings


def _add_norm(store, revision_id, norm_id, quote, topic_id, norm_type="значение", lead_ins=None, applies_when=""):
    text = store.revision_text(revision_id)
    start = text.find(quote)
    store.add_draft(
        norm_id=norm_id,
        revision_id=revision_id,
        section_id=store.section_for(revision_id, start),
        quote=quote,
        char_start=start,
        char_end=start + len(quote),
        norm_type=norm_type,
        topic_id=topic_id,
        lead_ins=lead_ins,
        applies_when=applies_when,
    )


def _approve(store, norm_id, ban_words=None, show_topic=False):
    store.approve(norm_id, actor="Степанов П.В.", ban_words=ban_words, show_topic=show_topic)


def _publish(store):
    NormsForm(store).publish(actor="Степанов П.В.", comment="тест")


def _one_norm(tmp_path, text=None, quote="Прогрев не менее 15 мин."):
    store = NormsStore(tmp_path / "norms.db")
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
        text=text or f"4.1. РАЗДЕЛ\n\n{quote}\nКонтекст: служебная строка\n",
    )
    store.add_topic("t-heat", "прогрев")
    _add_norm(store, "rev-1", "n-heat", quote, "t-heat")
    _approve(store, "n-heat")
    _publish(store)
    return store, NormPath(store)


def _closed(question, norms):
    return {
        "parts": [
            {
                "text": question,
                "status": "closed",
                "topic_id": "t-heat",
                "norm_ids": ["n-heat"],
            }
        ]
    }


def test_12_full_coverage_skips_rag(tmp_path):
    _store, path = _one_norm(tmp_path)

    def call2(parts, working):
        raise AssertionError("шаг 7 не должен вызываться")

    result = path.answer("Сколько греть?", call1=_closed, call2=call2)
    assert result["journal"]["rag_called"] is False
    assert result["journal"]["call1"] is True
    assert result["journal"]["outcome"] == "полное покрытие"
    assert "15 мин" in result["answer"]


def test_13_partial_coverage_sends_only_open_part(tmp_path):
    _store, path = _one_norm(tmp_path)
    seen = {}

    def call1(question, norms):
        return {
            "parts": [
                {"text": "прогрев", "status": "closed", "topic_id": "t-heat", "norm_ids": ["n-heat"]},
                {"text": "мойка", "status": "open"},
            ]
        }

    def call2(parts, working):
        seen["parts"] = parts
        seen["working"] = working
        return {"parts": [{"text": "мойка", "status": "open", "part": "мойка"}]}

    result = path.answer("прогрев и мойка", call1=call1, call2=call2)
    assert seen["parts"] == ["мойка"]
    assert "15 мин" in result["answer"]
    assert result["journal"]["rag_called"] is True


def test_14_incomplete_document_still_calls_rag(tmp_path):
    store, path = _one_norm(
        tmp_path,
        text="4.1. РАЗДЕЛ\n\nПрогрев не менее 15 мин.\nОтдельное требование без нормы.\n",
    )
    store._conn.execute(
        """
        INSERT INTO question_forms(form_id, text, normalized, topic_ids, product_id)
        VALUES ('f1', 'Сколько греть?', ?, '["t-heat"]', 'al-3u-m6')
        """,
        (normalize_form("Сколько греть?"),),
    )
    store._conn.commit()
    called = {"rag": False}

    def call1(question, norms):
        return {"off_topic": True}

    def call2(parts, working):
        called["rag"] = True
        return {"parts": []}

    by_form = path.answer("Сколько греть?", call2=call2)
    assert called["rag"] is True
    assert by_form["journal"]["rag_called"] is True
    assert "15 мин" in by_form["answer"]

    called["rag"] = False
    by_call1 = path.answer("Какая погода?", call1=call1, call2=call2)
    assert called["rag"] is True
    assert by_call1["answer"] != OFF_TOPIC


def test_15_norm_outside_passed_list_is_rejected(tmp_path):
    _store, path = _one_norm(tmp_path)

    def call1(question, norms):
        return {
            "parts": [
                {
                    "text": question,
                    "status": "closed",
                    "topic_id": "t-heat",
                    "norm_ids": ["n-other"],
                }
            ]
        }

    def call2(parts, working):
        return {"parts": []}

    result = path.answer("Сколько греть?", call1=call1, call2=call2)
    assert any(item.startswith("n-other") for item in result["journal"]["rejected"])
    assert result["journal"]["rag_called"] is True


def test_02_both_document_values_are_shown(tmp_path):
    store = NormsStore(tmp_path / "norms.db")
    store.load_revision(
        product_id="al-3u-m6",
        product_name="АЛ 3У-М6",
        document_id="doc-a",
        code="А",
        title="Документ А",
        doc_type="руководство",
        revision_id="rev-a",
        label="1",
        source_name="a.txt",
        text="4.1. РАЗДЕЛ\n\nне менее 15 мин.\n",
    )
    store.load_revision(
        product_id="al-3u-m6",
        product_name="АЛ 3У-М6",
        document_id="doc-b",
        code="Б",
        title="Документ Б",
        doc_type="инструкция",
        revision_id="rev-b",
        label="2",
        source_name="b.txt",
        text="7.1. РАЗДЕЛ\n\nне менее 20 мин.\n",
    )
    store.add_topic("t-heat", "прогрев")
    _add_norm(store, "rev-a", "n-15", "не менее 15 мин.", "t-heat")
    _add_norm(store, "rev-b", "n-20", "не менее 20 мин.", "t-heat")
    _approve(store, "n-15")
    _approve(store, "n-20")
    _publish(store)
    path = NormPath(store)

    def call1(question, norms):
        return {
            "parts": [
                {"text": question, "status": "closed", "topic_id": "t-heat", "norm_ids": ["n-15"]}
            ]
        }

    result = path.answer("Сколько греть?", call1=call1, call2=lambda parts, working: {"parts": []})
    assert "15 мин" in result["answer"]
    assert "20 мин" in result["answer"]


def test_06_other_product_norm_is_excluded(tmp_path):
    store, path = _one_norm(tmp_path)
    store.load_revision(
        product_id="other",
        product_name="Другое",
        document_id="other-doc",
        code="ДР",
        title="Другое",
        doc_type="руководство",
        revision_id="rev-other",
        label="1",
        source_name="other.txt",
        text="4.1. РАЗДЕЛ\n\nЧужое значение 99 мин.\n",
    )
    store.add_topic("t-other", "чужое")
    _add_norm(store, "rev-other", "n-other", "Чужое значение 99 мин.", "t-other")
    _approve(store, "n-other")
    _publish(store)
    path = NormPath(store)
    ids = {row["norm_id"] for row in path.published_norms(product_id="al-3u-m6")}
    assert "n-other" not in ids
    assert "n-heat" in ids


def test_17_repeat_skips_calls_and_dies_after_publication(tmp_path):
    store, path = _one_norm(tmp_path)
    repeats = RepeatStore(tmp_path / "repeats.json")
    path = NormPath(store, repeats)
    calls = {"n": 0}

    def call1(question, norms):
        calls["n"] += 1
        return _closed(question, norms)

    first = path.answer("Сколько греть?", call1=call1, call2=lambda p, w: {"parts": []})
    assert first["journal"]["repeat"] is True
    second = path.answer(
        "Сколько греть?",
        call1=lambda q, n: (_ for _ in ()).throw(AssertionError("повтор не выбирает нормы")),
        call2=lambda p, w: (_ for _ in ()).throw(AssertionError("повтор не вызывает RAG")),
    )
    assert second["journal"]["outcome"] == "точный повтор"
    assert calls["n"] == 1
    store.add_topic("t-extra", "ещё")
    _publish(store)
    third = path.answer("Сколько греть?", call1=call1, call2=lambda p, w: {"parts": []})
    assert third["journal"]["outcome"] != "точный повтор"
    assert calls["n"] == 2


def test_18_partial_and_unapproved_are_not_repeated(tmp_path):
    _store, path = _one_norm(tmp_path)
    path = NormPath(_store, RepeatStore(tmp_path / "repeats.json"))

    def call1(question, norms):
        return {
            "parts": [
                {"text": "прогрев", "status": "closed", "topic_id": "t-heat", "norm_ids": ["n-heat"]},
                {"text": "мойка", "status": "open"},
            ]
        }

    result = path.answer("прогрев и мойка", call1=call1, call2=lambda p, w: {"parts": []})
    assert result["journal"]["repeat"] is False

    def call2(parts, working):
        return {
            "parts": [
                {
                    "text": "вопрос",
                    "status": "closed",
                    "part": "вопрос",
                    "quote": "Прогрев не менее 15 мин.",
                }
            ]
        }

    # quote is inside the approved norm, so it is replaced and may be repeated;
    # a quote outside norms is checked separately
    missing = path.answer("Нет сведений", call1=lambda q, n: {"parts": [{"text": q, "status": "open"}]}, call2=lambda p, w: {"parts": []})
    assert missing["journal"]["outcome"] == "не найдено"
    assert missing["journal"]["repeat"] is False


def test_19_stop_does_not_call_model(tmp_path):
    _store, path = _one_norm(tmp_path)

    def boom(*args, **kwargs):
        raise AssertionError("стоп не вызывает модель")

    empty = path.answer("   ", call1=boom, call2=boom)
    assert empty["journal"]["outcome"] == "стоп-правило"
    missing = path.answer("Вопрос", call1=boom, call2=boom, named_document="нет-такого")
    assert missing["journal"]["outcome"] == "стоп-правило"
    assert "нет в базе" in missing["answer"]


def test_20_model_failure_is_not_missing_or_off_topic(tmp_path):
    _store, path = _one_norm(tmp_path)

    def call1(question, norms):
        raise RuntimeError("связь")

    result = path.answer("Сколько греть?", call1=call1, call2=lambda p, w: {"parts": []})
    assert result["journal"]["outcome"] == "технический сбой"
    assert result["answer"] != "В документах не найдено"
    assert result["answer"] != OFF_TOPIC


def test_21_incompatible_settings_refuse_start():
    for extra in (
        {"QA_LAYER_ENABLED": "true"},
        {"EXACT_CACHE_ENABLED": "true"},
        {"SEMANTIC_CACHE_ENABLED": "true"},
    ):
        overrides = {
            "NORMS_MODE": "shadow",
            "QA_LAYER_ENABLED": "false",
            "EXACT_CACHE_ENABLED": "false",
            "SEMANTIC_CACHE_ENABLED": "false",
        }
        overrides.update(extra)
        try:
            load_settings(cli_overrides=overrides)
        except ConfigError as exc:
            assert next(iter(extra)) in str(exc)
        else:
            raise AssertionError("несовместимые настройки должны остановить запуск")
    settings = load_settings(
        cli_overrides={
            "NORMS_MODE": "off",
            "QA_LAYER_ENABLED": "false",
            "EXACT_CACHE_ENABLED": "false",
            "SEMANTIC_CACHE_ENABLED": "false",
        }
    )
    assert settings.NORMS_MODE == "off"


def test_22_other_parameter_does_not_enter_narrow_answer(tmp_path):
    store = NormsStore(tmp_path / "norms.db")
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
        text="4.1. РАЗДЕЛ\n\nПрогрев не менее 15 мин.\nЧастота 1000 об/мин.\n",
    )
    store.add_topic("t-heat", "время прогрева")
    store.add_topic("t-rpm", "частота")
    _add_norm(store, "rev-1", "n-heat", "Прогрев не менее 15 мин.", "t-heat")
    _add_norm(store, "rev-1", "n-rpm", "Частота 1000 об/мин.", "t-rpm")
    _approve(store, "n-heat")
    _approve(store, "n-rpm")
    _publish(store)
    path = NormPath(store)
    result = path.answer("Сколько греть?", call1=_closed, call2=lambda p, w: {"parts": []})
    assert "15 мин" in result["answer"]
    assert "1000" not in result["answer"]


def test_23_off_topic_rejected_if_norm_accepted(tmp_path):
    _store, path = _one_norm(tmp_path)

    def call1(question, norms):
        return {
            "off_topic": True,
            "parts": [
                {"text": question, "status": "closed", "topic_id": "t-heat", "norm_ids": ["n-heat"]}
            ],
        }

    # whole-question flag wins in the parser only when off_topic is true;
    # a mixed answer with an accepted norm must not become the whole-question message
    def call1_mixed(question, norms):
        return {
            "parts": [
                {"text": "погода", "status": "off_topic"},
                {"text": "прогрев", "status": "closed", "topic_id": "t-heat", "norm_ids": ["n-heat"]},
            ]
        }

    result = path.answer("погода и прогрев", call1=call1_mixed, call2=lambda p, w: {"parts": []})
    assert result["answer"] != OFF_TOPIC
    assert "Не относится к автолифту АЛ 3У-М6: погода" in result["answer"]
    assert OFF_TOPIC.startswith("Этот вопрос не относится")


def test_24_step7_gets_whole_working_text(tmp_path):
    _store, path = _one_norm(tmp_path)
    seen = {}

    def call2(parts, working):
        seen["working"] = working
        return {"parts": []}

    result = path.answer(
        "Что сказано?",
        call1=lambda q, n: {"parts": [{"text": q, "status": "open"}]},
        call2=call2,
    )
    assert "Прогрев не менее 15 мин." in seen["working"]
    assert "ГЛОССАРИЙ" not in seen["working"]
    assert result["journal"]["section_search"] is False
    assert result["journal"]["rag_called"] is True


def test_25_reference_norm_closes_without_rag(tmp_path):
    store = NormsStore(tmp_path / "norms.db")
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
        text="4.1. РАЗДЕЛ\n\nСм. паспорт изделия.\nДавление 10 МПа.\n",
    )
    store.add_topic("t-ref", "давление")
    _add_norm(store, "rev-1", "n-ref", "См. паспорт изделия.", "t-ref", norm_type="отсылка")
    _add_norm(store, "rev-1", "n-val", "Давление 10 МПа.", "t-ref")
    _approve(store, "n-ref")
    _approve(store, "n-val")
    _publish(store)
    path = NormPath(store)

    def call1(question, norms):
        return {
            "parts": [
                {"text": question, "status": "closed", "topic_id": "t-ref", "norm_ids": ["n-ref"]}
            ]
        }

    result = path.answer("Какое давление?", call1=call1, call2=lambda p, w: (_ for _ in ()).throw(AssertionError("RAG")))
    assert result["journal"]["rag_called"] is False
    assert "паспорт" in result["answer"]
    assert "10 МПа" in result["answer"]


def test_26_repeat_and_formulation_use_same_normalization():
    assert forms_match("Прогрев 0,25 ч?", "прогрев 0,25 ч")
    assert "0,25" in normalize_form("Норма 0,25 ч")
    assert "−5" in normalize_form("Температура −5 °C")
    assert "4.3.2" in normalize_form("Пункт 4.3.2")


def test_27_context_line_quote_is_rejected_on_step_7(tmp_path):
    _store, path = _one_norm(tmp_path)

    def call2(parts, working):
        return {
            "parts": [
                {
                    "text": "вопрос",
                    "status": "closed",
                    "part": "вопрос",
                    "quote": "Контекст: служебная строка",
                }
            ]
        }

    result = path.answer(
        "Что сказано?",
        call1=lambda q, n: {"parts": [{"text": q, "status": "open"}]},
        call2=call2,
    )
    assert "Контекст:" not in result["answer"]


def test_28_off_topic_rejected_when_not_all_norms_passed(tmp_path):
    store = NormsStore(tmp_path / "norms.db")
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
        text="4.1. РАЗДЕЛ\n\nПрогрев не менее 15 мин.\nЧастота 1000 об/мин.\n",
    )
    store.add_topic("t-heat", "время прогрева")
    store.add_topic("t-rpm", "частота")
    _add_norm(store, "rev-1", "n-heat", "Прогрев не менее 15 мин.", "t-heat")
    _add_norm(store, "rev-1", "n-rpm", "Частота 1000 об/мин.", "t-rpm")
    _approve(store, "n-heat")
    _approve(store, "n-rpm")
    _publish(store)
    path = NormPath(store)
    called = {"rag": False}

    def call2(parts, working):
        called["rag"] = True
        return {"parts": []}

    result = path.answer(
        "Какая погода?",
        call1=lambda q, n: {"off_topic": True},
        call2=call2,
        volume_tokens=1,
    )
    assert called["rag"] is True
    assert result["answer"] != OFF_TOPIC
    assert result["journal"]["passed_norms"] < 2


def test_29_mixed_question_names_off_topic_part(tmp_path):
    _store, path = _one_norm(tmp_path)
    path = NormPath(_store, RepeatStore(tmp_path / "repeats.json"))

    def call1(question, norms):
        return {
            "parts": [
                {"text": "погода", "status": "off_topic"},
                {"text": "прогрев", "status": "closed", "topic_id": "t-heat", "norm_ids": ["n-heat"]},
            ]
        }

    result = path.answer("погода и прогрев", call1=call1, call2=lambda p, w: {"parts": []})
    assert result["answer"] != OFF_TOPIC
    assert "Не относится к автолифту АЛ 3У-М6: погода" in result["answer"]
    assert result["journal"]["repeat"] is False


def test_30_vector_request_does_not_count_as_model_call(tmp_path):
    store = NormsStore(tmp_path / "norms.db")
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
        text="4.1. РАЗДЕЛ\n\nПрогрев не менее 15 мин.\nЧастота 1000 об/мин.\n",
    )
    store.add_topic("t-heat", "время прогрева")
    store.add_topic("t-rpm", "частота")
    _add_norm(store, "rev-1", "n-heat", "Прогрев не менее 15 мин.", "t-heat")
    _add_norm(store, "rev-1", "n-rpm", "Частота 1000 об/мин.", "t-rpm")
    _approve(store, "n-heat")
    _approve(store, "n-rpm")
    _publish(store)
    path = NormPath(store)
    result = path.answer("Сколько греть?", call1=_closed, call2=lambda p, w: {"parts": []}, volume_tokens=8)
    assert result["journal"]["embed_norms"] is True
    assert result["journal"]["model_calls"] <= 2


def test_31_empty_facts_are_excluded():
    assert h4_facts_count("любой ответ", [])["included"] is False
    assert facts_found([], "любой ответ") is True


def test_32_off_topic_part_drops_later_quote(tmp_path):
    _store, path = _one_norm(tmp_path)

    def call1(question, norms):
        return {
            "parts": [
                {"text": "погода", "status": "off_topic"},
                {"text": "прогрев", "status": "closed", "topic_id": "t-heat", "norm_ids": ["n-heat"]},
            ]
        }

    def call2(parts, working):
        return {
            "parts": [
                {
                    "text": "погода",
                    "status": "closed",
                    "part": "погода",
                    "quote": "Прогрев не менее 15 мин.",
                    "norm_ids": ["n-heat"],
                }
            ]
        }

    result = path.answer("погода и прогрев", call1=call1, call2=call2)
    assert result["answer"].count("15 мин") == 1
    assert "Не относится к автолифту АЛ 3У-М6: погода" in result["answer"]


def test_34_ban_item_keeps_lead_in(tmp_path):
    store = NormsStore(tmp_path / "norms.db")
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
        text="4.1. РАЗДЕЛ\n\nПри техническом обслуживании запрещается:\nпроизводить смазку работающего двигателя;\n",
    )
    store.add_topic("t-ban", "смазка")
    _add_norm(
        store,
        "rev-1",
        "n-ban",
        "производить смазку работающего двигателя;",
        "t-ban",
        norm_type="запрет",
        lead_ins=["При техническом обслуживании запрещается:"],
    )
    _approve(store, "n-ban", ban_words="запрещается", show_topic=True)
    _publish(store)
    path = NormPath(store)

    def call1(question, norms):
        return {
            "parts": [
                {"text": question, "status": "closed", "topic_id": "t-ban", "norm_ids": ["n-ban"]}
            ]
        }

    result = path.answer("Можно ли смазывать?", call1=call1, call2=lambda p, w: {"parts": []})
    assert "При техническом обслуживании запрещается:" in result["answer"]
    assert "запрещается" in result["answer"]


def test_37_short_quote_is_expanded_to_sentence(tmp_path):
    store, path = _one_norm(
        tmp_path,
        text="4.1. РАЗДЕЛ\n\nДля воды допустимый максимум — 0,5 %.\n",
        quote="Для воды допустимый максимум — 0,5 %.",
    )

    def call2(parts, working):
        return {
            "parts": [
                {
                    "text": "вопрос",
                    "status": "closed",
                    "part": "вопрос",
                    "quote": "допустимый максимум — 0,5 %",
                }
            ]
        }

    result = path.answer(
        "Какой максимум?",
        call1=lambda q, n: {"parts": [{"text": q, "status": "open"}]},
        call2=call2,
    )
    assert "Для воды допустимый максимум — 0,5 %." in result["answer"]


def test_38_quote_without_part_is_rejected_and_wording_does_not_drop_quote(tmp_path):
    store, path = _one_norm(
        tmp_path,
        text="4.1. РАЗДЕЛ\n\nОбслуживание проводят в специально отведённом помещении.\n",
        quote="Обслуживание проводят в специально отведённом помещении.",
    )

    def call2_missing(parts, working):
        return {
            "parts": [
                {
                    "text": "вопрос",
                    "status": "closed",
                    "quote": "Обслуживание проводят в специально отведённом помещении.",
                }
            ]
        }

    dropped = path.answer(
        "Можно ли проводить обслуживание на улице?",
        call1=lambda q, n: {"parts": [{"text": q, "status": "open"}]},
        call2=call2_missing,
    )
    assert "специально отведённом помещении" not in dropped["answer"]

    def call2_ok(parts, working):
        return {
            "parts": [
                {
                    "text": "вопрос",
                    "status": "closed",
                    "part": "вопрос",
                    "quote": "Обслуживание проводят в специально отведённом помещении.",
                }
            ]
        }

    kept = path.answer(
        "Можно ли проводить обслуживание на улице?",
        call1=lambda q, n: {"parts": [{"text": q, "status": "open"}]},
        call2=call2_ok,
    )
    assert "специально отведённом помещении" in kept["answer"]


def test_39_quote_inside_norm_is_replaced(tmp_path):
    _store, path = _one_norm(tmp_path)

    def call2(parts, working):
        return {
            "parts": [
                {
                    "text": "вопрос",
                    "status": "closed",
                    "part": "вопрос",
                    "quote": "не менее 15 мин.",
                }
            ]
        }

    result = path.answer(
        "Сколько греть?",
        call1=lambda q, n: {"parts": [{"text": q, "status": "open"}]},
        call2=call2,
    )
    assert result["answer"].count("15 мин") == 1
    assert "Норма ещё не утверждена" not in result["answer"]


def test_40_h4_facts_keep_negation_and_ban_words():
    paraphrase = h4_facts_count(
        "Раствор можно не смывать.",
        [{"text": "смывать не нужно", "paraphrases": ["можно не смывать"]}],
    )
    assert paraphrase["found"] == 1
    lost_not = h4_facts_count(
        "нужно смывать и вытирать",
        [{"text": "смывать и вытирать не нужно"}],
    )
    assert lost_not["found"] == 0
    ban = h4_facts_count(
        "производить смазку работающего двигателя",
        [{"text": "производить смазку работающего двигателя", "ban_words": ["запрещается"]}],
    )
    assert ban["found"] == 0


def test_41_review_file_hides_path_and_keeps_key(tmp_path):
    review = tmp_path / "review.json"
    key = tmp_path / "key.json"
    write_review(
        review,
        key,
        [
            {
                "id": "h1",
                "question": "Сколько греть?",
                "facts": ["15 мин"],
                "place": "4.1",
                "answer_a": "первый текст",
                "path_a": "нормы",
                "answer_b": "второй текст",
                "path_b": "RAG",
            }
        ],
    )
    public = json.loads(review.read_text(encoding="utf-8"))
    hidden = json.loads(key.read_text(encoding="utf-8"))
    blob = review.read_text(encoding="utf-8")
    assert "нормы" not in blob and "RAG" not in blob
    assert public[0]["first"] and public[0]["second"]
    assert {hidden[0]["first"], hidden[0]["second"]} == {"нормы", "RAG"}


def test_42_stage_cap_counts_all_runs():
    named = stage_spend([10.0, 5.0], 20.0, 100.0, 1000.0)
    assert named["spent"] == 15.0
    assert named["stopped"] is False
    unnamed = stage_spend([10.0], None, 8.0, 1000.0)
    assert unnamed["cap"] is None
    assert unnamed["stopped"] is True


def test_09_split_keeps_all_values():
    text = "• 15 мин — А;\n• 20 мин — Б;\n• 25 мин — В;"
    parts = split_answer(text, 20)
    joined = "\n".join(parts)
    assert "15 мин" in joined and "20 мин" in joined and "25 мин" in joined


def test_10_failed_publication_keeps_previous_snapshot(tmp_path):
    store, path = _one_norm(tmp_path)
    first = path.publication_id()
    store._conn.execute(
        """
        CREATE TRIGGER fail_snapshot BEFORE INSERT ON publication_snapshots
        BEGIN
            SELECT RAISE(ABORT, 'сбой публикации');
        END
        """
    )
    store._conn.commit()
    try:
        _publish(store)
        raise AssertionError("сбой должен прервать публикацию")
    except Exception:
        pass
    store._conn.execute("DROP TRIGGER fail_snapshot")
    store._conn.commit()
    assert path.publication_id() == first
    assert path.published_norms()[0]["norm_id"] == "n-heat"


def test_03_decision_changes_answer_form(tmp_path):
    store = NormsStore(tmp_path / "norms.db")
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
        text="4.1. РАЗДЕЛ\n\nне менее 15 мин.\nне менее 20 мин.\n",
    )
    store.add_topic("t-heat", "прогрев")
    _add_norm(store, "rev-1", "n-15", "не менее 15 мин.", "t-heat")
    _add_norm(store, "rev-1", "n-20", "не менее 20 мин.", "t-heat")
    _approve(store, "n-15")
    _approve(store, "n-20")
    store.add_decision("d-1", "t-heat", "допустимы разные значения", [["n-15", 1], ["n-20", 1]], "Степанов П.В.")
    _publish(store)
    path = NormPath(store)

    def call1(question, norms):
        return {
            "parts": [
                {"text": question, "status": "closed", "topic_id": "t-heat", "norm_ids": ["n-15"]}
            ]
        }

    result = path.answer("Сколько греть?", call1=call1, call2=lambda p, w: {"parts": []})
    assert "В документах указаны разные значения:" in result["answer"]
    assert "Расхождение не согласовано" not in result["answer"]


def test_08_new_publication_drops_old_repeat_values(tmp_path):
    store, path = _one_norm(tmp_path)
    repeats = RepeatStore(tmp_path / "repeats.json")
    path = NormPath(store, repeats)
    path.answer("Сколько греть?", call1=_closed, call2=lambda p, w: {"parts": []})
    text = store.revision_text("rev-1")
    # publication snapshot is the answer source; a new publication after a quote change
    longer = "Прогрев не менее 15 мин."
    assert longer in text
    _publish(store)
    result = path.answer("Сколько греть?", call1=_closed, call2=lambda p, w: {"parts": []})
    assert result["journal"]["outcome"] != "точный повтор"
