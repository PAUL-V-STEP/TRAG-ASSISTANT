from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("stage0_quotes", ROOT / "scripts" / "stage0_quotes.py")
stage0 = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules["stage0_quotes"] = stage0
SPEC.loader.exec_module(stage0)

SOURCE = (
    "4.3.2. Ежедневное обслуживание\n"
    "Контекст: Автолифт › 4.3.2\n"
    "Ежедневное обслуживание занимает 25 мин.\n"
)


def test_json_template_is_built_without_str_format():
    messages = stage0.build_quote_messages(SOURCE + " текст {не поле}", "Сколько минут?")
    assert stage0.QUOTE_SCHEMA in messages[1]["content"]
    assert "{не поле}" in messages[1]["content"]
    assert "Сколько минут?" in messages[1]["content"]


def test_context_line_is_rejected_even_though_it_is_in_the_source():
    accepted, rejected = stage0.classify_quotes(
        {"quotes": [{"section": "4.3.2", "quote": "Контекст: Автолифт › 4.3.2"}]},
        SOURCE,
    )
    assert accepted == []
    assert rejected[0]["reason"] == "context_line"


def test_exact_body_quote_is_accepted():
    accepted, rejected = stage0.classify_quotes(
        {"quotes": [{"section": "4.3.2", "quote": "Ежедневное обслуживание занимает 25 мин."}]},
        SOURCE,
    )
    assert len(accepted) == 1
    assert rejected == []


def test_quote_absent_from_source_is_rejected():
    accepted, rejected = stage0.classify_quotes(
        {"quotes": [{"section": "4.3.2", "quote": "Ежедневное обслуживание занимает 40 мин."}]},
        SOURCE,
    )
    assert accepted == []
    assert rejected[0]["reason"] == "not_in_source"


def test_list_item_gets_prohibition_lead():
    source = (
        "При техническом обслуживании запрещается:\n\n"
        "производить смазку и очистку работающего двигателя;\n"
    )
    accepted, rejected = stage0.classify_quotes(
        {"quotes": [{"section": "4.2.2", "quote": "производить смазку и очистку работающего двигателя;"}]},
        source,
    )
    assert rejected == []
    assert accepted[0]["lead"] == "При техническом обслуживании запрещается:"
    answer = stage0.quote_answer_text(accepted)
    assert "запрещается" in answer
    assert stage0.answer_covers_question("Допускается ли смазывать двигатель, пока он работает?", answer)


def test_truncated_sentence_is_completed_to_the_condition():
    source = (
        "Запрещается сокращать объемы работ по техническому обслуживанию. "
        "Смазочные, контрольно-проверочные и крепежные работы должны выполняться обязательно, "
        "а заправочные, регулировочные работы и устранение неисправностей выполняются по потребности, "
        "если в результате проверки выявляется необходимость в этом.\n"
    )
    accepted, rejected = stage0.classify_quotes(
        {
            "quotes": [
                {
                    "section": "4.1.3",
                    "quote": "Запрещается сокращать объемы работ по техническому обслуживанию. Смазочные, контрольно-проверочные и крепежные работы должны выполняться обязательно",
                }
            ]
        },
        source,
    )
    assert rejected == []
    assert "по потребности" in accepted[0]["quote"]


def test_yes_no_quote_without_answer_marker_does_not_cover_question():
    answer = "Промыть стены моющим раствором (50 мл Магос Унидем на 10 л теплой воды)."
    assert stage0.answer_covers_question("Следует ли смывать моющий раствор со стен фургона после обработки?", answer) is False


def test_compound_question_keeps_the_part_that_was_quoted():
    answer = "один раз в год произвести техническое освидетельствование;"
    question = "Как часто проводят техническое освидетельствование и указана ли его трудоёмкость?"
    assert stage0.answer_covers_question(question, answer) is True


def test_quantity_question_without_number_does_not_cover_question():
    answer = "При ежедневном техническом обслуживании (ЕО) автолифта АЛ 3У-М6 после окончания работы необходимо:\nочистить автолифт от пыли и грязи;"
    assert stage0.answer_covers_question("Какая норма времени отведена на санитарную уборку фургона?", answer) is False


def test_truncated_answer_is_invalid_structure():
    parsed = stage0.parse_quote_response('{"quotes":[]}', "length")
    assert parsed.valid is False
    assert parsed.reason == "truncated"


def test_empty_facts_are_not_scored():
    assert stage0.facts_ok([], "25 мин") is None


def test_spend_gate_stops_before_the_limit():
    assert stage0.can_pay(44.9, 0.2) is False
    assert stage0.can_pay(10.0, 0.5) is True


def test_working_text_drops_glossary():
    raw = "тело\nГЛОССАРИЙ И СИНОНИМЫ\nКонтекст: глоссарий\n"
    assert stage0.working_text(raw) == "тело\n"


def test_canned_checks_pass():
    stage0.run_canned_checks()


def test_connection_failure_does_not_score_the_question(tmp_path):
    def boom(_qid, _messages):
        raise ConnectionError("сбой связи")

    engine = stage0.Stage0Engine(
        questions=[{"id": "c001", "question": "Сколько минут?", "facts": ["25 мин"]}],
        source=SOURCE,
        report_dir=tmp_path,
        quote_call=boom,
        rag_call=lambda _qid: stage0.RagCallResult("25 мин", "ok", None, False, 0.01, "rag", 1.0),
        quote_reserve=lambda _messages: 0.1,
        rag_reserve=lambda _question: 0.1,
    )
    with pytest.raises(stage0.Stage0Stop) as caught:
        engine.run()
    assert caught.value.status == "technical_stop"
    assert stage0.load_completed_rows(tmp_path / stage0.JSONL_NAME) == []


def test_budget_stop_happens_before_paid_call(tmp_path):
    called = {"n": 0}

    def quote_paid(_qid, _messages):
        called["n"] += 1
        return stage0.QuoteCallResult("{}", "stop", 0.01, "q", 1.0)

    stage0._append_jsonl(
        tmp_path / stage0.JSONL_NAME,
        {
            "id": "seed",
            "facts": ["x"],
            "quote_cost_rub": 44.9,
            "rag_cost_rub": 0.0,
            "accepted_quotes": [],
            "rejected_quotes": [],
            "quote_answer": "",
        },
    )
    engine = stage0.Stage0Engine(
        questions=[{"id": "b001", "question": "Сколько минут?", "facts": ["25 мин"]}],
        source=SOURCE,
        report_dir=tmp_path,
        quote_call=quote_paid,
        rag_call=lambda _qid: stage0.RagCallResult("25 мин", "ok", None, False, 0.01, "r", 1.0),
        quote_reserve=lambda _messages: 0.2,
        rag_reserve=lambda _question: 0.2,
    )
    with pytest.raises(stage0.Stage0Stop) as caught:
        engine.run()
    assert caught.value.status == "budget_stop"
    assert called["n"] == 0


def test_truncated_quote_fails_the_question_and_run_continues(tmp_path):
    def quote_call(qid, _messages):
        if qid == "c001":
            content = json.dumps(
                {
                    "quotes": [{"section": "4.3.2", "quote": "Ежедневное обслуживание занимает 25 мин."}],
                    "not_found": False,
                },
                ensure_ascii=False,
            )
            return stage0.QuoteCallResult(content, "stop", 0.02, "q1", 2.0)
        return stage0.QuoteCallResult('{"quotes": [', "length", 0.02, "q2", 2.0)

    engine = stage0.Stage0Engine(
        questions=[
            {"id": "c001", "question": "Сколько минут?", "facts": ["25 мин"]},
            {"id": "c002", "question": "Когда?", "facts": ["весной"]},
        ],
        source=SOURCE,
        report_dir=tmp_path,
        quote_call=quote_call,
        rag_call=lambda qid: stage0.RagCallResult(
            "25 мин" if qid == "c001" else "весной",
            "ok",
            None,
            False,
            0.01,
            "r-" + qid,
            1.0,
        ),
        quote_reserve=lambda _messages: 0.1,
        rag_reserve=lambda _question: 0.1,
    )
    summary = engine.run()
    rows = stage0.load_completed_rows(tmp_path / stage0.JSONL_NAME)
    assert summary["processed"] == 2
    assert rows[0]["facts_quote"] is True
    assert rows[1]["invalid_structure"] is True
    assert rows[1]["facts_quote"] is False
    assert rows[1]["inexact_in_answer"] == 0
