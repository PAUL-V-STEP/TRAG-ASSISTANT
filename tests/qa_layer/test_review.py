import sys
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assistant_api.qa_layer.document import DocumentParts
from assistant_api.qa_layer.loader import load_qa_base
from assistant_api.qa_layer.review import (
    qa_content_version,
    review_hash,
    verified_state,
)


SAMPLE = """4. ТЕХНИЧЕСКОЕ ОБСЛУЖИВАНИЕ

Назначение автолифта. Диапазон −40…+40 °C.

4.1. ОБЩИЕ УКАЗАНИЯ

Общий текст.

4.3. ВИДЫ ТО

4.3.1. ПЕРЕЧЕНЬ

ТО-1 через 250 ч.

4.3.3. ТО-1

Контекст: раздел 4.3.3

Трудоемкость 6 ч.

ПОДРАЗДЕЛ

Промывка 2 ч.

4.3.4. СО

СО 10 ч.

[глоссарий] У1 — умеренный климат. Синонимы и варианты запроса: У 1. Где встречается: п. 4.
"""


class ReviewHashTests(unittest.TestCase):
    def setUp(self):
        self.doc = DocumentParts.parse(SAMPLE)
        self.record = {
            "id": "qa001",
            "question": "Вопрос",
            "paraphrases": [],
            "answer": "Трудоемкость 6 ч",
            "source": ["4.3.3"],
            "intent": "parameter_value",
            "facts": ["6 ч"],
            "status": "active",
            "verified_by": "draft-ai",
            "verified_at": None,
        }

    def test_document_parts_include_nested_text_and_general(self):
        self.assertIn("Промывка 2 ч", self.doc.parts["4.3.3"])
        self.assertNotIn("СО 10 ч", self.doc.parts["4.3.3"])
        self.assertIn("Назначение автолифта", self.doc.parts["Раздел 4. Общие положения"])

    def test_glossary_support_is_only_definition(self):
        key = "Глоссарий: У1"
        self.assertEqual(self.doc.find_fact("умеренный климат", [key]), key)
        self.assertNotEqual(self.doc.find_fact("У 1", [key]), key)

    def test_review_hash_has_all_fields_and_ignores_notes(self):
        before = review_hash(self.record)
        self.record["review_note"] = "комментарий"
        self.record["tags"] = ["новое"]
        self.assertEqual(review_hash(self.record), before)
        self.record["answer"] += "."
        self.assertNotEqual(review_hash(self.record), before)
        self.assertEqual(len(before), 64)

    def test_verified_state_detects_record_and_source_changes(self):
        self.assertEqual(verified_state(self.record, self.doc), "draft")
        self.record["verified_by"] = "Степанов П.В."
        self.assertEqual(verified_state(self.record, self.doc), "draft")
        self.record["verified_hash"] = review_hash(self.record)
        self.record["verified_sections"] = {"4.3.3": self.doc.hash_for("4.3.3")}
        self.assertEqual(verified_state(self.record, self.doc), "verified")
        self.record["answer"] += " Изменено"
        self.assertEqual(verified_state(self.record, self.doc), "stale_record")
        self.record["answer"] = "Трудоемкость 6 ч"
        changed = DocumentParts.parse(SAMPLE.replace("Трудоемкость 6 ч", "Трудоемкость 7 ч"))
        self.assertEqual(verified_state(self.record, changed), "stale_sections")

    def test_disabled_and_invalid_have_distinct_states(self):
        self.record["status"] = "disabled"
        self.assertEqual(verified_state(self.record, self.doc), "disabled")
        self.record["status"] = "invalid"
        self.assertEqual(verified_state(self.record, self.doc), "invalid")

    def test_current_file_content_version_accepts_yaml_dates(self):
        root = Path(__file__).resolve().parents[2]
        data = load_qa_base(root / "assistant_api/data/qa/qa_base.yaml")
        kb = (root / data["kb_file"]).read_text(encoding="utf-8")
        doc = DocumentParts.parse(kb)
        value = qa_content_version(data["records"], doc)
        self.assertEqual(len(value), 64)

    def test_content_version_is_deterministic_for_dates_and_record_order(self):
        first = deepcopy(self.record)
        first["verified_by"] = "owner"
        first["verified_at"] = date(2026, 12, 20)
        first["verified_hash"] = review_hash(first)
        first["verified_sections"] = {"4.3.3": self.doc.hash_for("4.3.3")}
        second = deepcopy(first)
        second["id"] = "qa002"
        second["verified_hash"] = review_hash(second)
        as_string = deepcopy(first)
        as_string["verified_at"] = "2026-12-20"
        self.assertEqual(
            qa_content_version([first], self.doc),
            qa_content_version([as_string], self.doc),
        )
        self.assertEqual(
            qa_content_version([first, second], self.doc),
            qa_content_version([second, first], self.doc),
        )
        changed = deepcopy(first)
        changed["answer"] += " "
        self.assertNotEqual(
            qa_content_version([first], self.doc),
            qa_content_version([changed], self.doc),
        )


if __name__ == "__main__":
    unittest.main()
