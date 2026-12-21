import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assistant_api.normalization.canonicalizer import canonicalize


class CanonicalCollisionTests(unittest.TestCase):
    def test_seasonal_operations_have_distinct_residuals(self):
        questions = {
            "qa026": "Какова трудоемкость проверки затяжки резьбовых соединений при СО?",
            "qa028": "Какова трудоемкость осмотра роликов передвижной и выдвижной площадок при СО?",
            "qa029": "Какова трудоемкость проверки и восстановления окраски оборудования при СО?",
        }
        canonicals = [canonicalize(q)["canonical"] for q in questions.values()]
        self.assertEqual(len(set(canonicals)), len(questions))

    def test_general_seasonal_labor_has_no_operation_collision(self):
        general = canonicalize("Какова трудоемкость сезонного технического обслуживания (СО)?")
        specific = canonicalize("Какова трудоемкость проверки затяжки резьбовых соединений при СО?")
        self.assertNotEqual(general["canonical"], specific["canonical"])

    def test_winter_condition_is_preserved(self):
        winter = canonicalize("Какова трудоемкость ЕО зимой?")
        self.assertIn("зима", winter["canonical"])


if __name__ == "__main__":
    unittest.main()
