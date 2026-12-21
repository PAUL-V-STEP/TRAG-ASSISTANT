import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.settings import get_settings


class DependentLLMClient:
    def chat(self, *, messages, **kwargs):
        question = messages[0]["content"].split("Вопрос:")[-1].strip().splitlines()[0]
        return SimpleNamespace(
            content=json.dumps(
                {
                    "standalone": question,
                    "depends_on_history": True,
                    "topic_switch": False,
                    "needs_clarification": False,
                    "clarification_question": None,
                },
                ensure_ascii=False,
            )
        )


class SelfContainedLLMClient:
    def chat(self, **kwargs):
        return SimpleNamespace(
            content=json.dumps(
                {
                    "standalone": "Какова трудоемкость ТО-1?",
                    "depends_on_history": True,
                    "topic_switch": False,
                    "needs_clarification": False,
                    "clarification_question": None,
                },
                ensure_ascii=False,
            )
        )


class ContextFallbackTests(unittest.TestCase):
    def setUp(self):
        self.settings = get_settings().with_overrides(
            {
                "INPUT_FIX_ENABLED": False,
                "NORMALIZATION_ENABLED": True,
                "CONTEXTUALIZATION_ENABLED": True,
                "CANONICALIZATION_ENABLED": True,
            }
        )

    def normalize(self, question, pairs, client):
        memory = DialogMemory(self.settings)
        for role, content in pairs:
            if role == "user":
                memory.add_user(content)
            else:
                memory.add_assistant(content)
        return normalize_query(question, memory, client, settings=self.settings)

    def test_dg1_fallback_restores_to1(self):
        nq = self.normalize(
            "А трудоемкость у него какая?",
            [
                ("user", "Как часто проводится ТО-1?"),
                ("assistant", "ТО-1 проводится периодически."),
            ],
            DependentLLMClient(),
        )
        self.assertEqual(nq.rewrite_source, "fallback")
        self.assertEqual(nq.fallback_reason, "dependent_standalone")
        self.assertIn("ТО-1", nq.standalone)
        self.assertNotIn("у него", nq.standalone)
        self.assertFalse(nq.needs_clarification)

    def test_dg5_fallback_restores_warmup(self):
        nq = self.normalize(
            "Не меньше скольки минут?",
            [
                ("user", "Как прогреть рабочую жидкость гидросистемы при отрицательной температуре?"),
                ("assistant", "Дать насосу проработать вхолостую без нагрузки."),
            ],
            DependentLLMClient(),
        )
        self.assertEqual(nq.rewrite_source, "fallback")
        self.assertIn("прогрев рабочей жидкости", nq.standalone)
        self.assertNotEqual(nq.standalone, "Не меньше скольки минут?")

    def test_dg4_ambiguous_topic_requires_clarification(self):
        nq = self.normalize(
            "А какая у него трудоемкость?",
            [
                ("user", "Какие виды ТО предусмотрены?"),
                ("assistant", "ЕО, ТО-1 и СО."),
            ],
            DependentLLMClient(),
        )
        self.assertTrue(nq.needs_clarification)
        self.assertEqual(nq.clarification_kind, "reference")
        self.assertIn("ЕО", nq.clarification_question)
        self.assertIn("ТО-1", nq.clarification_question)
        self.assertIn("СО", nq.clarification_question)

    def test_self_contained_llm_rewrite_is_accepted(self):
        nq = self.normalize(
            "А какая у него трудоемкость?",
            [
                ("user", "Как часто проводится ТО-1?"),
                ("assistant", "Через 2 месяца."),
            ],
            SelfContainedLLMClient(),
        )
        self.assertEqual(nq.rewrite_source, "llm")
        self.assertIsNone(nq.fallback_reason)
        self.assertEqual(nq.standalone, "Какова трудоемкость ТО-1?")


if __name__ == "__main__":
    unittest.main()
