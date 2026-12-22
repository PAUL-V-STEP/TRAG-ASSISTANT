"""Тесты 229–233 ТЗ 1.4.22: второй шаг поиска по пунктам ответа."""

from __future__ import annotations

import copy
import json
import math
from types import SimpleNamespace

import pytest

from assistant_api.cache import RAGCache
from assistant_api.chroma_client import open_chroma
from assistant_api.errors import BudgetLimitError
from assistant_api.llm_client import LLMError
from assistant_api.qa_layer.confirm import confirm_messages
from assistant_api.qa_layer.items import answer_items, configured_rows, item_rows, meaningful
from assistant_api.qa_layer.review import review_hash
from assistant_api.qa_layer.runtime import QARuntime
from assistant_api.qa_layer.store import QAStore, collection_name, items_collection_name
from assistant_api.settings import ConfigError, load_settings
from tests.qa_layer.test_stage3_1412 import nq, record

QUESTION = "Чем смазывают шарниры опор?"
FACTS = ["смазать шарниры опор смазкой", "проверить уровень рабочей жидкости"]


# --- 229: деление на пункты ---------------------------------------------------


@pytest.mark.parametrize(
    "answer, expected",
    [
        ("Проверить: уровень масла; крепление опор; работу насоса.", ["уровень масла", "крепление опор", "работу насоса"]),
        ("Осмотреть раму, проверить опоры, смазать шарниры.", ["Осмотреть раму", "проверить опоры", "смазать шарниры"]),
        ("Осмотреть раму, проверить опоры.", ["Осмотреть раму, проверить опоры"]),
        (
            "Осмотреть раму (сварку, краску), проверить опоры, смазать шарниры.",
            ["Осмотреть раму (сварку, краску)", "проверить опоры", "смазать шарниры"],
        ),
        ("Залить 2,5 л масла, проверить опоры, смазать шарниры.", ["Залить 2,5 л масла", "проверить опоры", "смазать шарниры"]),
        (
            "Осмотреть раму, если есть вмятины, проверить опоры, смазать шарниры.",
            ["Осмотреть раму, если есть вмятины", "проверить опоры", "смазать шарниры"],
        ),
        (
            "Осмотреть раму, шасси, проверить опоры, смазать шарниры.",
            ["Осмотреть раму, шасси", "проверить опоры", "смазать шарниры"],
        ),
        ("Первое предложение ответа. Второе предложение ответа.", ["Первое предложение ответа", "Второе предложение ответа"]),
    ],
)
def test_229_answer_is_split_by_punctuation(answer, expected):
    assert answer_items(answer) == expected


def test_229_missing_document_note_and_short_items_are_not_rows():
    assert answer_items("Выполнить смазку (документа нет в базе знаний).") == ["Выполнить смазку"]
    assert not meaningful("Инструкция отсутствует в базе знаний")
    assert not meaningful("2 ч")
    assert item_rows([record(facts=["смазать шарниры опор"])], "facts", "with_question") == []


def test_229_rows_are_stable_and_skip_disabled_records():
    records = [record("qa001", facts=FACTS), record("qa002", facts=FACTS, status="disabled")]
    rows = item_rows(records, "facts", "with_question")
    assert rows == item_rows(copy.deepcopy(records), "facts", "with_question")
    assert rows == [
        (f"qa001:item:{i}", "qa001", f"{records[0]['question']} {text}") for i, text in enumerate(FACTS)
    ]
    assert [row[2] for row in item_rows(records, "facts", "item_only")] == FACTS


# --- общая заготовка: настоящие Chroma и lookup, подставные embedding и модель --


def _vector(distance):
    """Вектор на заданном косинусном расстоянии от вопроса [1, 0, 0]."""
    cos = 1.0 - distance
    return [cos, math.sqrt(1.0 - cos * cos), 0.0]


class Model:
    def __init__(self, qa_id="qa001", scope="exact", error=None, raw=None):
        self.reply = raw if raw is not None else json.dumps({"qa_id": qa_id, "scope": scope, "intent": "procedure"})
        self.error = error
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        if self.error:
            raise self.error
        return SimpleNamespace(content=self.reply)


@pytest.fixture
def make(tmp_path):
    client = open_chroma(tmp_path / "chroma")

    def _make(forms, items, *, build=True, records=None, **overrides):
        values = {
            "QA_LAYER_ENABLED": "true",
            "QA_MODE": "full",
            "QA_ITEM_ROWS": "facts",
            "QA_CONFIRM_BAND_MAX_DISTANCE": "0.40",
            "QA_LOG_FILE": str(tmp_path / "qa.jsonl"),
            "QA_MANIFEST_FILE": str(tmp_path / "manifest.json"),
            **overrides,
        }
        settings = load_settings(cli_overrides=values)
        records = records or [
            record("qa001", intent="procedure", question="Обслуживание опор", facts=FACTS),
            record("qa002", intent="procedure", question="Обслуживание рамы", facts=["осмотреть раму машины", "проверить сварные швы"]),
            record("qa003", intent="procedure", question="Обслуживание насоса", facts=["один пункт насоса"]),
        ]
        table = {QUESTION: [1.0, 0.0, 0.0]}
        for item in records:
            table[item["question"]] = _vector(forms.get(item["id"], 0.9))
        for vid, qa_id, text in item_rows(records, "facts", "with_question"):
            index = int(vid.rsplit(":", 1)[1])
            table[text] = _vector(items.get(qa_id, 0.9) if index == 0 else 0.95)
        embedded = []

        def embed(text, **_kwargs):
            embedded.append(text)
            return table[text]

        runtime = QARuntime.__new__(QARuntime)
        runtime.settings = settings
        runtime.vs = SimpleNamespace(client=client, _create_embedding=embed, index_version="test")
        runtime.kb_version = "kb1422"
        runtime.store = QAStore(settings, runtime.vs, runtime.kb_version)
        runtime.records = records
        runtime.manifest = {}
        runtime.stale = False
        runtime.store.build(records)
        if build and settings.QA_ITEM_ROWS != "off":
            runtime.store.build_items(records)
        embedded.clear()
        runtime.embedded = embedded
        return runtime

    return _make


FAR = {"qa001": 0.55, "qa002": 0.60, "qa003": 0.70}
NEAR_ITEM = {"qa001": 0.30}


def ask(runtime, model, **kwargs):
    return runtime.lookup(nq(QUESTION, intent="procedure", **kwargs), llm_client=model)


# --- 230: условия второго шага --------------------------------------------------


def test_230_item_brings_record_to_model_with_one_embedding(make):
    runtime, model = make(FAR, NEAR_ITEM), Model()
    decision = ask(runtime, model)
    assert (decision.decision, decision.qa_id, decision.reason, decision.step) == ("hybrid", "qa001", "confirm_item", 2)
    assert decision.d1 == pytest.approx(0.30, abs=1e-4)
    assert decision.candidates[0]["matched_vid"] == "qa001:item:0"
    assert decision.record is runtime.records[0] and decision.record["paraphrases"] == []
    assert runtime.embedded == [QUESTION]
    assert len(model.calls) == 1
    assert "Найдено по" not in model.calls[0][0][1]["content"]


@pytest.mark.parametrize(
    "forms, items",
    [
        (FAR, {"qa001": 0.42}),  # пункт дальше полосы
        (FAR, {"qa001": 0.30, "qa002": 0.31}),  # запас меньше QA_MIN_MARGIN
        ({"qa001": 0.41, "qa002": 0.60, "qa003": 0.70}, {"qa001": 0.45}),  # ближе формулировка
    ],
)
def test_230_model_is_not_called_outside_conditions(make, forms, items):
    model = Model()
    decision = ask(make(forms, items), model)
    assert (decision.decision, decision.reason, decision.step) == ("none", "above_hybrid", 1)
    assert model.calls == []


def test_230_unverified_record_is_not_used(make):
    records = [
        record("qa001", intent="procedure", question="Обслуживание опор", facts=FACTS, _verified_state="draft"),
        record("qa002", intent="procedure", question="Обслуживание рамы"),
    ]
    model = Model()
    assert ask(make(FAR, NEAR_ITEM, records=records), model).decision == "none"
    assert model.calls == []


def test_230_unreliable_standalone_stop_rule_and_direct_off(make):
    model = Model()
    runtime = make(FAR, NEAR_ITEM)
    assert ask(runtime, model, rewrite_source="fallback").step == 1
    assert ask(runtime, model, needs_clarification=True).step == 1
    assert ask(make(FAR, NEAR_ITEM, QA_DIRECT_MODE="off"), model).step == 1
    stopped = make(FAR, NEAR_ITEM)
    question = nq(QUESTION, intent="procedure")
    question.standalone = "Порядок ТО-3"
    stopped.vs._create_embedding = lambda *_args, **_kwargs: [1.0, 0.0, 0.0]
    decision = stopped.lookup(question, llm_client=model)
    assert (decision.reason, decision.step) == ("level_out_of_corpus", 1)
    assert model.calls == []


def test_230_first_step_answer_is_final(make):
    forms = {"qa001": 0.60, "qa002": 0.20, "qa003": 0.70}
    for scope, expected in (("exact", "direct"), ("narrower", "hybrid"), ("other", "none")):
        model = Model("qa002", scope)
        decision = ask(make(forms, {"qa001": 0.05}), model)
        assert (decision.decision, decision.step) == (expected, 1)
        assert len(model.calls) == 1


@pytest.mark.parametrize("problem", ["absent", "stale"])
def test_230_missing_or_stale_rows_disable_second_step(make, caplog, problem):
    runtime = make(FAR, NEAR_ITEM, build=problem == "stale")
    if problem == "stale":
        runtime.records[0]["facts"] = ["другой пункт ответа", "ещё один пункт ответа"]
    model = Model()
    assert runtime.items_problem()
    assert ask(runtime, model).reason == "above_hybrid"
    ask(runtime, model)
    assert model.calls == []
    assert sum("qa_tool build" in item.getMessage() for item in caplog.records) == 1


# --- 231: исходы второго шага ----------------------------------------------------


@pytest.mark.parametrize(
    "model, items, expected",
    [
        (Model("qa001", "exact"), NEAR_ITEM, ("hybrid", "qa001", "confirm_item")),
        (Model("qa001", "narrower"), NEAR_ITEM, ("hybrid", "qa001", "confirm_item")),
        (Model("qa001", "broader"), NEAR_ITEM, ("hybrid", "qa001", "confirm_item")),
        (Model("qa002", "exact"), {"qa001": 0.30, "qa002": 0.39}, ("hybrid", "qa002", "confirm_item_switch")),
        (Model("qa002", "exact"), {"qa001": 0.30, "qa002": 0.41}, ("none", None, "confirm_other")),
        (Model("qa003", "exact"), NEAR_ITEM, ("none", None, "confirm_other")),
        (Model("none", "other"), NEAR_ITEM, ("none", None, "confirm_reject")),
        (Model("qa001", "other"), NEAR_ITEM, ("none", None, "confirm_reject")),
        (Model(raw="не JSON"), NEAR_ITEM, ("none", None, "confirm_unavailable")),
        (Model(error=TimeoutError("timeout")), NEAR_ITEM, ("none", None, "confirm_unavailable")),
        (
            Model(error=LLMError("timeout", kind="qa_confirm", model="m", attempts=[], error_type="APITimeoutError")),
            NEAR_ITEM,
            ("none", None, "confirm_unavailable"),
        ),
        (None, NEAR_ITEM, ("none", None, "confirm_unavailable")),
    ],
)
def test_231_outcomes(make, model, items, expected):
    decision = ask(make(FAR, items), model)
    assert (decision.decision, decision.qa_id, decision.reason) == expected
    assert decision.step == 2
    assert decision.needs_confirm is False and decision.direct_band is None
    assert (decision.record or {}).get("id") == expected[1]
    if model is not None:
        assert len(model.calls) == 1


@pytest.mark.parametrize("scope", ["exact", "narrower", "broader", "other"])
@pytest.mark.parametrize("item", [0.02, 0.20, 0.30])
def test_231_direct_is_impossible(make, scope, item):
    assert ask(make(FAR, {"qa001": item}), Model("qa001", scope)).decision != "direct"


@pytest.mark.parametrize(
    "error",
    [
        BudgetLimitError("day"),
        LLMError("insufficient", kind="qa_confirm", model="m", attempts=[], http_status=402),
    ],
)
def test_231_budget_refusal_is_not_hidden(make, error):
    with pytest.raises(type(error)):
        ask(make(FAR, NEAR_ITEM), Model(error=error))


# --- 232: запись, выбранная моделью на первом шаге --------------------------------


@pytest.mark.parametrize(
    "items, scope, expected",
    [
        ({"qa001": 0.38}, "exact", ("hybrid", "qa001", "confirm_item_switch")),
        ({"qa001": 0.38}, "narrower", ("hybrid", "qa001", "confirm_item_switch")),
        ({"qa001": 0.42}, "exact", ("none", None, "confirm_other")),
        ({"qa002": 0.10}, "exact", ("none", None, "confirm_other")),
        ({"qa001": 0.38}, "other", ("none", None, "confirm_reject")),
    ],
)
def test_232_chosen_record_with_item_in_band(make, items, scope, expected):
    runtime, model = make({"qa001": 0.50, "qa002": 0.33, "qa003": 0.70}, items), Model("qa001", scope)
    decision = ask(runtime, model)
    assert (decision.decision, decision.qa_id, decision.reason, decision.step) == (*expected, 1)
    assert len(model.calls) == 1
    assert runtime.embedded == [QUESTION]


def test_232_unverified_chosen_record_is_not_used(make):
    records = [
        record("qa001", intent="procedure", question="Обслуживание опор", facts=FACTS, _verified_state="draft"),
        record("qa002", intent="procedure", question="Обслуживание рамы"),
    ]
    decision = ask(make({"qa001": 0.50, "qa002": 0.33}, {"qa001": 0.38}, records=records), Model("qa001"))
    assert (decision.decision, decision.reason) == ("none", "confirm_other")


# --- 233: выключенное состояние и изоляция ----------------------------------------


@pytest.mark.parametrize("forms", [FAR, {"qa001": 0.50, "qa002": 0.33, "qa003": 0.70}])
def test_233_off_never_reads_item_rows(make, forms, monkeypatch):
    make(forms, NEAR_ITEM)  # коллекция строк уже построена
    runtime, model = make(forms, NEAR_ITEM, QA_ITEM_ROWS="off"), Model("qa001")
    monkeypatch.setattr(runtime.store, "query_items", lambda *_args: pytest.fail("чтение строк при off"))
    decision = ask(runtime, model)
    assert (decision.decision, decision.step) == ("none", 1)
    assert decision.reason == ("above_hybrid" if forms is FAR else "confirm_other")
    assert configured_rows(runtime.records, runtime.settings) == []


def test_233_main_collection_and_review_hash_do_not_change(make):
    runtime = make(FAR, NEAR_ITEM, build=False)
    client, name = runtime.vs.client, collection_name(runtime.settings, "kb1422")
    before = client.get_collection(name).get(include=["metadatas", "documents"])
    hashes = [review_hash(item) for item in runtime.records]
    stats = runtime.store.build_items(runtime.records)
    assert (stats["records"], stats["rows"], stats["added"]) == (2, 4, 4)
    assert client.get_collection(name).get(include=["metadatas", "documents"]) == before
    assert [review_hash(item) for item in runtime.records] == hashes


def test_233_build_items_is_idempotent_and_removes_old_rows(make):
    runtime = make(FAR, NEAR_ITEM)
    again = runtime.store.build_items(runtime.records)
    assert (again["added"], again["updated"], again["deleted"]) == (0, 0, 0)
    assert runtime.embedded == []
    runtime.records[1]["facts"] = ["один пункт рамы"]
    assert runtime.items_problem()
    assert runtime.store.build_items(runtime.records)["deleted"] == 2
    assert runtime.items_problem() is None


def test_233_variants_use_different_collections():
    names = set()
    for source in ("answer", "facts"):
        for form in ("with_question", "item_only"):
            for version in ("1", "2"):
                cfg = load_settings(
                    cli_overrides={"QA_ITEM_ROWS": source, "QA_ITEM_TEXT": form, "QA_EMBED_TEXT_VERSION": version}
                )
                name = items_collection_name(cfg, "7f27c1309807")
                assert "__items" in name and len(name) <= 63
                names.add(name)
    assert len(names) == 8


def test_233_cache_signature_changes(tmp_path):
    seen = {}
    for source, form in (("off", "with_question"), ("facts", "with_question"), ("facts", "item_only")):
        cfg = load_settings(cli_overrides={"QA_ITEM_ROWS": source, "QA_ITEM_TEXT": form})
        cache = RAGCache(tmp_path / f"{source}_{form}.db", settings=cfg, index_version="v")
        seen[source, form] = cache._signature("c", "procedure", None, None, "none", None)
    assert seen["off", "with_question"]["qa_hybrid_version"] == "2"
    assert seen["facts", "with_question"]["qa_hybrid_version"] == "3"
    assert len({json.dumps(item, sort_keys=True) for item in seen.values()}) == 3


def test_233_default_is_off_and_values_are_checked():
    cfg = load_settings()
    assert (cfg.QA_ITEM_ROWS, cfg.QA_ITEM_TEXT) == ("off", "with_question")
    with pytest.raises(ConfigError):
        load_settings(cli_overrides={"QA_ITEM_ROWS": "both"})


def test_233_item_line_is_not_shown_to_model():
    cfg = load_settings()
    text = confirm_messages(
        nq(QUESTION), [{"qa_id": "qa001", "matched_kind": "item", "matched_text": "пункт"}], {"qa001": record()}, 100, cfg
    )[1]["content"]
    assert "Найдено по" not in text
