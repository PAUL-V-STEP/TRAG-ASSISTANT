import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assistant_api.normalization.schema import Entities, InputFix, NormalizedQuery
from assistant_api.qa_layer.matcher import decide


def settings(**overrides):
    values = {
        "QA_STOP_RULES_ENABLED": False,
        "QA_DIRECT_MAX_DISTANCE": 0.12,
        "QA_HYBRID_MAX_DISTANCE": 0.25,
        "QA_MIN_MARGIN": 0.03,
        "QA_REQUIRE_VERIFIED": False,
        "QA_MODE": "full",
        "QA_DIRECT_MODE": "distance",
        "QA_CANDIDATE_K": 20,
        "QA_VECTOR_QUERY_K": 60,
        "QA_LEXICAL_WEIGHT": 0.3,
        "QA_TOP_K": 5,
        "TRACE_SHOW_CANDIDATES": 5,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def query(text="Трудоемкость осмотра роликов площадок", operation="осмотр роликов площадок"):
    return NormalizedQuery(
        raw=text,
        cleaned=text,
        input_fix=InputFix(text=text),
        standalone=text,
        canonical="",
        intent="parameter_value",
        entities=Entities(parameter="трудоемкость", operation=operation),
    )


def record(qid, text, **overrides):
    result = {
        "id": qid,
        "question": text,
        "paraphrases": [],
        "answer": "Ответ",
        "intent": "parameter_value",
        "verified_by": "draft-ai",
        "status": "active",
        "_canonical": "",
    }
    result.update(overrides)
    return result


class RerankTests(unittest.TestCase):
    def test_rerank_inversion_selects_lexical_winner_but_blocks_direct(self):
        records = [
            record("qa001", "Трудоемкость окраски оборудования", operation="окраска"),
            record("qa002", "Трудоемкость осмотра роликов площадок", operation="осмотр роликов площадок"),
            record("qa003", "Климатические условия эксплуатации"),
        ]
        dec = decide(
            query(),
            records,
            {"qa001": 0.0, "qa002": 0.1, "qa003": 1.0},
            settings(),
        )
        self.assertEqual(dec.qa_id, "qa002")
        self.assertEqual(dec.decision, "hybrid")
        self.assertEqual(dec.reason, "rerank_inversion")
        self.assertEqual(dec.d1, 0.1)
        self.assertLess(dec.margin, 0)
        best = dec.candidates[0]
        self.assertEqual(best["rank"], 1)
        self.assertEqual(best["rank_vector"], 2)
        self.assertEqual(best["match_kind"], "hybrid")
        self.assertEqual(best["decision_reason"], "rerank_inversion")
        for field in ("raw_distance", "d_eff", "emb_score", "lex_score", "combined_score", "emb_norm", "lex_norm"):
            self.assertIn(field, best)

    def test_unique_canonical_is_added_beyond_vector_pool(self):
        can = "parameter_value|-|СО|-|-|трудоемкость|-|-|-|-|-"
        nq = query()
        nq.canonical = can
        nq.entities = Entities(maintenance_level="СО", parameter="трудоемкость")
        records = [record(f"qa{i:03d}", f"Вопрос {i}") for i in range(1, 21)]
        target = record("qa021", "Трудоемкость СО", _canonical=can, maintenance_level="СО")
        records.append(target)
        distances = {f"qa{i:03d}": 0.1 + i / 100 for i in range(1, 21)}
        dec = decide(nq, records, distances, settings())
        self.assertEqual(dec.qa_id, "qa021")
        self.assertEqual(dec.d1, 0.0)
        self.assertEqual(dec.decision, "direct", dec.reason)
        self.assertEqual(dec.candidates[0]["match_kind"], "canonical_unique")

    def test_canonical_candidate_with_conflicting_slots_is_removed(self):
        can = "parameter_value|-|СО|зима|-|-|-|-"
        nq = query()
        nq.canonical = can
        rec = record("qa001", "Зимняя трудоемкость", _canonical=can, condition="зима")
        dec = decide(nq, [rec], {}, settings())
        self.assertEqual(dec.decision, "none")
        self.assertEqual(dec.reason, "no_candidates")

    def test_stale_record_never_reaches_hybrid(self):
        rec = record(
            "qa001",
            "Трудоемкость осмотра роликов площадок",
            operation="осмотр роликов площадок",
            _verified_state="stale_record",
        )
        dec = decide(query(), [rec], {"qa001": 0.05}, settings(QA_REQUIRE_VERIFIED=True))
        self.assertEqual(dec.decision, "none")
        self.assertEqual(dec.reason, "stale_record")
        self.assertEqual(dec.verified_state, "stale_record")

    def test_draft_exclude_and_labeled_modes(self):
        rec = record(
            "qa001",
            "Трудоемкость осмотра роликов площадок",
            operation="осмотр роликов площадок",
            _verified_state="draft",
        )
        excluded = decide(
            query(), [rec], {"qa001": 0.05},
            settings(QA_REQUIRE_VERIFIED=True, QA_HYBRID_DRAFT_MODE="exclude"),
        )
        self.assertEqual(excluded.decision, "none")
        self.assertEqual(excluded.reason, "draft_excluded")
        labeled = decide(
            query(), [rec], {"qa001": 0.05},
            settings(QA_REQUIRE_VERIFIED=True, QA_HYBRID_DRAFT_MODE="labeled"),
        )
        self.assertEqual(labeled.decision, "hybrid")

    def test_verified_record_can_return_direct(self):
        rec = record(
            "qa001",
            "Трудоемкость осмотра роликов площадок",
            operation="осмотр роликов площадок",
            _verified_state="verified",
        )
        dec = decide(query(), [rec], {"qa001": 0.05}, settings(QA_REQUIRE_VERIFIED=True))
        self.assertEqual(dec.decision, "direct")
        self.assertEqual(dec.verified_state, "verified")

    def test_single_candidate_has_no_nan_and_unlimited_margin(self):
        rec = record("qa001", "Трудоемкость осмотра роликов площадок", operation="осмотр роликов площадок")
        dec = decide(query(), [rec], {"qa001": 0.05}, settings())
        self.assertEqual(dec.decision, "direct")
        self.assertIsNone(dec.margin)
        self.assertEqual(dec.candidates[0]["combined_score"], 0.0)


if __name__ == "__main__":
    unittest.main()
