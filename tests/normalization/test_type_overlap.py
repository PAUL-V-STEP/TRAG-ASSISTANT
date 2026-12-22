"""Тест 213: пересечение типов глоссария, LEMMA_RULES_VERSION=2."""

from __future__ import annotations

from pathlib import Path

from assistant_api.normalization.canonicalizer import canonicalize
from assistant_api.normalization.glossary import GlossaryTerm
from assistant_api.qa_layer.loader import load_qa_base, load_qa_tests
from assistant_api.settings import PROJECT_ROOT, load_settings

GLASS = "Какие требования предъявляются к мерному стеклу и к уровню масла в баке?"
REPORT = PROJECT_ROOT / "reports" / "qa" / "slots_diff_20261222.md"


def _slots(question: str, mode: str):
    return canonicalize(question, lemma_mode=mode)["entities"]


def _question(qid: str) -> str:
    settings = load_settings()
    if qid.startswith("qa"):
        for item in load_qa_base(settings.resolve_path("QA_BASE_FILE")).get("records") or []:
            if str(item["id"]) == qid:
                return item["question"]
    for item in load_qa_tests(settings.resolve_path("QA_TESTS_FILE")).get("tests") or []:
        if str(item["id"]) == qid:
            return item["question"]
    import yaml

    holdout = yaml.safe_load(settings.resolve_path("QA_HOLDOUT_FILE").read_text(encoding="utf-8"))
    for item in holdout.get("questions") or []:
        if str(item["id"]) == qid:
            return item["question"]
    raise AssertionError(qid)


def test_water_questions_restore_slots_only_in_version_2():
    for qid in ("qa037", "h037"):
        question = _question(qid)
        lost = _slots(question, "v1")
        restored = _slots(question, "v2")
        assert lost.node is None and lost.part is None and lost.operation is None
        assert lost.parameter == "содержание воды"
        assert restored.node == "гидросистема"
        assert restored.part == "гидрожидкость"
        assert restored.operation == "проверка гидрожидкости на воду"
        assert restored.parameter == "содержание воды"


def test_t037_and_c04a_slots_unchanged():
    for qid in ("t037", "c04a"):
        question = _question(qid)
        for mode in ("v1", "v2"):
            entities = _slots(question, mode)
            assert entities.node == "гидросистема"
            assert entities.part == "гидрожидкость"
            assert entities.operation is None


def test_independent_part_is_not_replaced_and_qa041_gets_tank():
    for mode in ("v1", "v2"):
        entities = _slots(GLASS, mode)
        assert entities.part == "мерное стекло"
    qa041 = _slots(_question("qa041"), "v2")
    assert qa041.part == "бак гидросистемы"


def test_two_parts_on_one_token_are_not_both_matched(monkeypatch):
    terms = [
        GlossaryTerm(canonical="деталь альфа", type="part", variants=["уникальныйтокен"]),
        GlossaryTerm(canonical="деталь бета", type="part", variants=["уникальныйтокен"]),
    ]
    monkeypatch.setattr("assistant_api.normalization.canonicalizer.load_glossary", lambda settings: terms)
    entities = _slots("уникальныйтокен", "v2")
    assert entities.part in {"деталь альфа", "деталь бета"}


def test_additional_term_with_contradicting_node_is_skipped(monkeypatch):
    terms = [
        GlossaryTerm(canonical="гидросистема", type="node", variants=["гидросистема"]),
        GlossaryTerm(canonical="уровень", type="parameter", variants=["уровень"]),
        GlossaryTerm(canonical="чужая деталь", type="part", node="фургон", variants=["уровень"]),
    ]
    monkeypatch.setattr("assistant_api.normalization.canonicalizer.load_glossary", lambda settings: terms)
    entities = _slots("гидросистема уровень", "v2")
    assert entities.node == "гидросистема"
    assert entities.parameter == "уровень"
    assert entities.part is None


def test_slots_diff_report_has_zero_false_final_changes():
    text = REPORT.read_text(encoding="utf-8")
    assert "LEMMA_RULES_VERSION=2" in text
    assert "Ложных изменений итогового состояния «без лемм → версия 2»: 0" in text
    assert Path(REPORT).is_file()
