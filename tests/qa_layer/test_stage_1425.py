"""Тесты 247–252 ТЗ 1.4.25: отсылка записи Q-A к отсутствующему приложению."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

import assistant_api.qa_layer.absent_ref as absent_ref
from assistant_api.cache import RAGCache
from assistant_api.normalization.intent_rules import detect_intent
from assistant_api.qa_layer.absent_ref import absent_subjects, asks_absent
from assistant_api.qa_layer.loader import load_qa_base
from assistant_api.qa_layer.store import collection_name, items_collection_name
from assistant_api.settings import load_settings
from tests.qa_layer.test_stage3_1412 import nq, record
from tests.qa_layer.test_stage_1422 import Model, make  # noqa: F401 — фикстура

DATA = Path(__file__).resolve().parents[2] / "assistant_api" / "data" / "qa"
BASE = {item["id"]: item for item in load_qa_base(DATA / "qa_base.yaml")["records"]}
N03 = "Какой момент затяжки резьбовых соединений рамы?"
FIRES = [
    N03,
    "С каким моментом затягивать болты рамы?",
    "С каким усилием затягивать болты рамы?",
    "Каким моментом закручивать болты рамы?",
    "С каким усилием закрутить болты рамы?",
]
KEEPS = [
    "Сколько времени занимает проверка затяжки и какой момент затяжки?",
    "Сколько времени занимает проверка затяжки и с каким усилием затягивать болты?",
    "В какой момент проверяют затяжку соединений?",
    "В какой момент закручивать болты рамы?",
    "Как проверить затяжку резьбовых соединений?",
    "Как закручивать болты рамы?",
    "Какое усилие нужно на рукоятке?",
]
NEAR = {"qa026": 0.20, "qa900": 0.60}
WIDE = {"qa026": 0.36, "qa900": 0.60}


def _rows(name):
    data = yaml.safe_load((DATA / name).read_text(encoding="utf-8"))
    return data.get("questions") or data.get("tests") or data.get("cases") or data.get("records")


def _question(name, qid):
    return next(row["question"] for row in _rows(name) if row["id"] == qid)


def _records(**changes):
    first = copy.deepcopy(BASE["qa026"])
    first.update({"paraphrases": [], "_verified_state": "verified", "_canonical": "", **changes})
    return [first, record("qa900", question="Обслуживание насоса", facts=["один пункт насоса"])]


def _ask(make, question, model, forms=NEAR, items=None, records=None, **overrides):  # noqa: F811
    runtime = make(forms, items or {}, records=records or _records(), **overrides)
    runtime.vs._create_embedding = lambda *_args, **_kwargs: [1.0, 0.0, 0.0]
    return runtime.lookup(nq(question, intent=detect_intent(question)[0]), llm_client=model)


def _log(tmp_path):
    return json.loads((tmp_path / "qa.jsonl").read_text(encoding="utf-8").splitlines()[-1])


# --- 247: отсылка в записи --------------------------------------------------------


def test_247_only_qa026_has_reference():
    found = {qa_id: absent_subjects(item["answer"]) for qa_id, item in BASE.items()}
    assert {qa_id: item for qa_id, item in found.items() if item} == {
        "qa026": (frozenset({"момент", "затяжка"}),)
    }


def test_247_rule_depends_on_text_not_on_id_or_number():
    answer = "Давление проверяют. Нормы давления указаны в приложении 7, которое отсутствует в базе знаний."
    assert asks_absent("Какие нормы давления?", answer)
    assert not asks_absent("Какие нормы нагрева?", answer)
    assert not asks_absent("Какие нормы давления?", "Давление проверяют.")
    assert not asks_absent(N03, BASE["qa026"]["answer"].split(" Моменты")[0])


def test_247_other_notes_are_not_references():
    for qa_id in ("qa021", "qa024", "qa042", "qa048"):
        assert absent_subjects(BASE[qa_id]["answer"]) == ()


# --- 248: срабатывание --------------------------------------------------------------


@pytest.mark.parametrize("forms", [NEAR, WIDE])
@pytest.mark.parametrize("scope", ["exact", "narrower", "broader"])
@pytest.mark.parametrize("question", FIRES)
def test_248_record_is_not_used_for_any_model_reply(make, tmp_path, question, scope, forms):  # noqa: F811
    model = Model("qa026", scope)
    decision = _ask(make, question, model, forms)
    assert (decision.decision, decision.qa_id, decision.record, decision.reason) == ("none", None, None, "ref_absent")
    assert decision.qa_direct_basis is None
    assert len(model.calls) == 1
    assert _log(tmp_path)["ref_replaced"]["qa_id"] == "qa026"


@pytest.mark.parametrize("question", FIRES)
def test_248_unavailable_confirmation(make, tmp_path, question):  # noqa: F811
    decision = _ask(make, question, Model(raw="не JSON"))
    assert (decision.decision, decision.reason) == ("none", "ref_absent")
    assert _log(tmp_path)["ref_replaced"] == {
        "decision": "hybrid", "qa_id": "qa026", "reason": "confirm_unavailable",
    }


# --- 249: несрабатывание ------------------------------------------------------------


def test_249_known_questions_and_forms_are_not_changed():
    questions = [
        *(_question("qa_tests.yaml", qid) for qid in ("t026", "t042", "t043")),
        _question("qa_dev.yaml", "d026"),
        *(form for qa_id in ("qa026", "qa043") for form in (BASE[qa_id]["question"], *BASE[qa_id]["paraphrases"])),
        *KEEPS,
    ]
    for question in questions:
        for item in BASE.values():
            assert not asks_absent(question, item["answer"]), (question, item["id"])


@pytest.mark.parametrize("question", [_question("qa_tests.yaml", "t026"), KEEPS[0], KEEPS[1]])
def test_249_record_stays_in_answer(make, tmp_path, question):  # noqa: F811
    decision = _ask(make, question, Model("qa026", "narrower"))
    assert (decision.decision, decision.qa_id, decision.reason) == ("hybrid", "qa026", "confirm_scope")
    assert _log(tmp_path)["ref_replaced"] is None


# --- 250: общая точка и журнал --------------------------------------------------------

ITEM_FACTS = ["проверить затяжку резьбовых соединений", "подтянуть резьбовые соединения рамы"]


def test_250_second_step(make, tmp_path):  # noqa: F811
    decision = _ask(
        make, N03, Model("qa026", "narrower"), {"qa026": 0.55, "qa900": 0.70}, {"qa026": 0.30},
        _records(facts=ITEM_FACTS),
    )
    assert (decision.decision, decision.reason, decision.step) == ("none", "ref_absent", 2)
    assert _log(tmp_path)["ref_replaced"]["reason"] == "confirm_item"


def test_250_record_chosen_by_model(make, tmp_path):  # noqa: F811
    model = Model("qa026", "exact")
    decision = _ask(
        make, N03, model, {"qa026": 0.50, "qa900": 0.33}, {"qa026": 0.38}, _records(facts=ITEM_FACTS),
    )
    assert (decision.decision, decision.reason, decision.step) == ("none", "ref_absent", 1)
    assert _log(tmp_path)["ref_replaced"]["reason"] == "confirm_item_switch"
    assert len(model.calls) == 1


def test_250_none_keeps_its_reason(make, tmp_path):  # noqa: F811
    decision = _ask(make, N03, Model("none", "other"), WIDE)
    assert (decision.decision, decision.reason) == ("none", "confirm_reject")
    assert _log(tmp_path)["ref_replaced"] is None


@pytest.mark.parametrize("mode", ["full", "hybrid_only", "shadow"])
def test_250_log_keeps_model_reply(make, tmp_path, mode):  # noqa: F811
    decision = _ask(make, N03, Model("qa026", "narrower"), WIDE, QA_MODE=mode)
    entry = _log(tmp_path)
    assert decision.reason == entry["reason"] == "ref_absent"
    assert entry["ref_replaced"] == {"decision": "hybrid", "qa_id": "qa026", "reason": "confirm_scope"}
    first = entry["candidates"][0]
    assert (first["confirm_qa_id"], first["confirm_scope"], first["decision_reason"]) == (
        "qa026", "narrower", "ref_absent",
    )


# --- 251: кеш -------------------------------------------------------------------------


def test_251_version_is_signed_and_collections_are_the_same(tmp_path, monkeypatch):
    cfg = load_settings(cli_overrides={"QA_ITEM_ROWS": "facts"})
    cache = RAGCache(tmp_path / "cache.db", settings=cfg, index_version="v")
    names = (collection_name(cfg, "kb"), items_collection_name(cfg, "kb"))
    before = cache._signature("c", "other", None, None, "none", None)
    assert before["qa_ref_rules_version"] == "1"
    monkeypatch.setattr(absent_ref, "QA_REF_RULES_VERSION", "2")
    after = cache._signature("c", "other", None, None, "none", None)
    assert {key for key in after if after[key] != before[key]} == {"qa_ref_rules_version"}
    assert (collection_name(cfg, "kb"), items_collection_name(cfg, "kb")) == names


# --- 252: рабочие наборы (H1, H2 и H3 не читаются) ----------------------------------------


def test_252_only_n03_fires_on_working_sets():
    total, fired = 0, []
    for name in (
        "qa_tests.yaml", "qa_dev.yaml", "qa_dev_ext.yaml", "qa_dev2.yaml", "ragas_cases.yaml", "qa_base.yaml",
    ):
        for row in _rows(name):
            for question in (row["question"], *(row.get("paraphrases") or [])):
                total += 1
                fired += [
                    (name, row["id"], qa_id) for qa_id, item in BASE.items() if asks_absent(question, item["answer"])
                ]
    assert total == 573
    assert fired == [("qa_tests.yaml", "n03", "qa026")]
