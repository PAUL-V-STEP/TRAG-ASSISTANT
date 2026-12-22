"""Тесты 204–205, 211–212, 214–222: способ Б, широкая полоса, перекрытия."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from assistant_api.cache import RAGCache
from assistant_api.context import RequestContext
from assistant_api.normalization.schema import Entities, InputFix, NormalizedQuery
from assistant_api.qa_layer.band import (
    accept_matched,
    confirm_ab_current,
    select_band,
    write_confirm_ab,
)
from assistant_api.qa_layer.confirm import (
    apply_confirm,
    confirm_messages,
    effective_prompt_version,
    load_confirm_prompt,
    require_confirm_prompt,
)
from assistant_api.qa_layer.direct_review import export_direct_packet, select_for_review
from assistant_api.qa_layer.matcher import decide
from assistant_api.qa_layer.overlap import (
    analyze,
    formulation_class,
    report_freshness,
    review_overlap,
    working_band_max,
)
from assistant_api.qa_layer.query_text import embedding_text
from assistant_api.qa_layer.review import review_hash
from assistant_api.qa_layer.store import collapse_hits, collection_name
from assistant_api.request_log import RequestLog
from assistant_api.settings import ConfigError, load_settings

ROOT = Path(__file__).resolve().parents[2]


def settings(**overrides):
    values = {
        "QA_STOP_RULES_ENABLED": False,
        "QA_DIRECT_MAX_DISTANCE": 0.12,
        "QA_HYBRID_MAX_DISTANCE": 0.25,
        "QA_DIRECT_CONFIRM_MAX_DISTANCE": 0.25,
        "QA_CONFIRM_BAND_MAX_DISTANCE": 0.25,
        "QA_MIN_MARGIN": 0.03,
        "QA_REQUIRE_VERIFIED": True,
        "QA_MODE": "full",
        "QA_DIRECT_MODE": "confirmed",
        "QA_CANDIDATE_K": 20,
        "QA_LEXICAL_WEIGHT": 0.3,
        "QA_TOP_K": 5,
        "QA_HYBRID_DRAFT_MODE": "exclude",
        "QA_CONFIRM_SHOW_MATCHED": False,
        "QA_CONFIRM_MATCHED_PROMPT_VERSION": 2,
        "QA_CONFIRM_MATCHED_MAX_CHARS": 300,
        "QA_EMBED_TEXT_VERSION": "1",
        "LEMMA_RULES_VERSION": "2",
        "EMBEDDING_MODEL": "openai/text-embedding-3-small",
        "QA_OVERLAP_ISOLATED_DISTANCE": 0.40,
        "QA_CONFIRM_BAND_SELECTED": False,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def nq(text="Какова трудоемкость ТО-1?", intent="parameter_value", **kwargs):
    entities = kwargs.pop("entities", Entities())
    return NormalizedQuery(
        raw=text,
        cleaned=text,
        input_fix=InputFix(text=text),
        standalone=text,
        canonical="",
        intent=intent,
        entities=entities,
        **kwargs,
    )


def record(rid="qa001", intent="parameter_value", answer="Трудоемкость 2 ч.", **kwargs):
    item = {
        "id": rid,
        "question": "Какова трудоемкость ТО-1?",
        "paraphrases": [],
        "answer": answer,
        "intent": intent,
        "source": ["1.1"],
        "_verified_state": "verified",
        "_canonical": "",
    }
    item.update(kwargs)
    return item


def wide_decision(**kwargs):
    first = record()
    other = record("qa002", question="Другой вопрос", answer="Другой ответ")
    query = nq()
    cfg = settings(QA_CONFIRM_BAND_MAX_DISTANCE=0.40, **kwargs)
    decision = decide(query, [first, other], {"qa001": 0.32, "qa002": 0.50}, cfg)
    return query, decision, {"qa001": first, "qa002": other}, cfg


def test_204_wide_band_outcomes_and_disabled_at_025():
    query, decision, records, _cfg = wide_decision()
    assert decision.needs_confirm
    assert decision.direct_band == "wide"
    assert decision.decision != "direct"
    confirmed = apply_confirm(
        decision,
        {"qa_id": "qa001", "scope": "exact", "intent": "parameter_value"},
        records,
        query,
        band_max=0.40,
    )
    assert confirmed.decision == "direct"
    assert confirmed.reason == "confirmed_wide"
    assert confirmed.direct_band == "wide"

    query, decision, records, _cfg = wide_decision()
    unavailable = apply_confirm(decision, None, records, query, band_max=0.40)
    assert unavailable.decision == "none"
    assert unavailable.reason == "confirm_unavailable"

    query, decision, records, _cfg = wide_decision()
    rejected = apply_confirm(
        decision,
        {"qa_id": "none", "scope": "other", "intent": "other"},
        records,
        query,
        band_max=0.40,
    )
    assert rejected.decision == "none"
    assert rejected.reason == "confirm_reject"

    query, decision, records, _cfg = wide_decision()
    scoped = apply_confirm(
        decision,
        {"qa_id": "qa001", "scope": "broader", "intent": "parameter_value"},
        records,
        query,
        band_max=0.40,
    )
    assert scoped.decision == "hybrid"
    assert scoped.reason == "confirm_scope"

    first = record()
    other = record("qa002", question="Другой вопрос", answer="Другой ответ")
    query = nq()
    plain = decide(query, [first, other], {"qa001": 0.32, "qa002": 0.50}, settings())
    assert plain.decision == "none"
    assert plain.needs_confirm is False


def _run(rows):
    return {"results": rows}


def test_205_band_selection_uses_accepted_prompt_runs():
    def row(qid, d1, decision, expected, false_direct=False, record_correct=True):
        return {
            "id": qid,
            "d1": d1,
            "decision": decision,
            "qa_id": "qa001",
            "expected_decision": expected,
            "false_direct": false_direct,
            "false_direct_if_direct": false_direct,
            "record_correct": record_correct,
        }

    good = [
        _run([row("d1", 0.32, "hybrid", "hybrid"), row("d2", 0.10, "direct", "direct")]),
        _run([row("d1", 0.32, "hybrid", "hybrid"), row("d2", 0.10, "direct", "direct")]),
        _run([row("d1", 0.32, "hybrid", "hybrid"), row("d2", 0.10, "direct", "direct")]),
    ]
    chosen = select_band(good)
    assert chosen["selected"] == 0.40
    bad = [
        _run([row("d1", 0.28, "direct", "none", false_direct=True)]),
        _run([row("d1", 0.28, "direct", "none", false_direct=True)]),
        _run([row("d1", 0.28, "direct", "none", false_direct=True)]),
    ]
    assert select_band(bad)["selected"] == 0.25


def test_211_embed_text_version_strips_product_and_changes_collection():
    settings_v1 = load_settings(cli_overrides={"QA_EMBED_TEXT_VERSION": "1", "PROXYAPI_API_KEY": "sk-test"})
    settings_v2 = load_settings(cli_overrides={"QA_EMBED_TEXT_VERSION": "2", "PROXYAPI_API_KEY": "sk-test"})
    text = "Как часто проводится СО автолифта АЛ 3У-М6?"
    assert "АЛ 3У-М6" in embedding_text(text, settings_v1)
    stripped = embedding_text(text, settings_v2)
    assert "АЛ 3У-М6" not in stripped
    assert "автолифт" not in stripped.lower()
    assert collection_name(settings_v1, "abc") != collection_name(settings_v2, "abc")
    rec = {"id": "qa001", "question": text, "paraphrases": [], "answer": "ответ", "source": ["1.1"], "intent": "periodicity"}
    assert review_hash(rec) == review_hash(dict(rec))


def test_212_direct_review_includes_wide_and_slot_unknown():
    rows = [
        {"request_uuid": "wide-1", "direct_band": "wide", "slot_unknown": 0},
        {"request_uuid": "unk-1", "direct_band": "core", "slot_unknown": 1},
        {"request_uuid": "core-1", "direct_band": "core", "slot_unknown": 0},
    ]
    chosen = select_for_review(rows, reviewed_extended=0, share=0.1, full_limit=200, reviewed_wide=0, reviewed_unknown=0)
    ids = {row["request_uuid"] for row in chosen}
    assert "wide-1" in ids
    assert "unk-1" in ids


def test_214_collapse_keeps_nearest_vid_and_lexicographic_tie():
    hits = [
        {"id": "qa001:paraphrase:1", "qa_id": "qa001", "distance": 0.20},
        {"id": "qa001:question:0", "qa_id": "qa001", "distance": 0.20},
        {"id": "qa002:question:0", "qa_id": "qa002", "distance": 0.11},
    ]
    collapsed = collapse_hits(hits)
    assert collapsed["qa001"]["matched_vid"] == "qa001:paraphrase:1"
    assert collapsed["qa001"]["matched_kind"] == "paraphrase"
    assert collapsed["qa001"]["distance"] == 0.20
    reversed_hits = list(reversed(hits))
    assert collapse_hits(reversed_hits)["qa001"]["matched_vid"] == "qa001:paraphrase:1"
    assert collapse_hits(hits)["qa002"]["matched_kind"] == "question"


def test_215_confirm_message_matched_line_and_v1_golden(monkeypatch, tmp_path):
    query = nq("Исходный вопрос")
    records = {
        "qa001": record(question="Основной вопрос", answer="Ответ один"),
        "qa002": record("qa002", question="Другой вопрос", answer="Ответ два"),
    }
    candidates = [
        {"qa_id": "qa001", "matched_kind": "question", "matched_text": "Основной вопрос"},
        {"qa_id": "qa002", "matched_kind": "paraphrase", "matched_text": "П" * 400},
    ]
    off = settings(QA_CONFIRM_SHOW_MATCHED=False)
    messages = confirm_messages(query, candidates, records, 1500, off)
    assert "Найдено по" not in messages[1]["content"]
    assert messages[0]["content"] == (ROOT / "assistant_api/prompts/qa_confirm_ru_v1.txt").read_text(encoding="utf-8")
    assert effective_prompt_version(off) == "1"

    prompt_dir = tmp_path / "prompts"
    prompt_dir.mkdir()
    (prompt_dir / "qa_confirm_ru_v2.txt").write_text("промпт два", encoding="utf-8")
    monkeypatch.setattr("assistant_api.qa_layer.confirm.PROMPT_DIR", prompt_dir)
    on = settings(QA_CONFIRM_SHOW_MATCHED=True, QA_CONFIRM_MATCHED_MAX_CHARS=300)
    shown = confirm_messages(query, candidates, records, 1500, on)
    body = shown[1]["content"]
    assert "Найдено по: " + ("П" * 300) in body
    assert "qa001" in body and "Найдено по" not in body.split("qa002")[0]
    assert effective_prompt_version(on) == "2"
    assert load_confirm_prompt(on) == "промпт два"
    with pytest.raises(ConfigError):
        load_settings(cli_overrides={"QA_CONFIRM_PROMPT_VERSION": "2", "PROXYAPI_API_KEY": "sk-test"})
    source = (ROOT / "assistant_api/qa_layer/runtime.py").read_text(encoding="utf-8")
    assert "confirm_messages(" in source
    for path in ("scripts/quality_qa.py", "scripts/evaluate_dev.py", "scripts/evaluate_holdout.py"):
        text = (ROOT / path).read_text(encoding="utf-8")
        assert "confirm_messages" not in text or "QARuntime" in text or "RAGPipeline" in text


def test_216_cache_signature_changes_with_matched_flag(tmp_path):
    def cache(**overrides):
        cfg = load_settings(
            cli_overrides={
                "TRAG_DATA_DIR": str(tmp_path),
                "PROXYAPI_API_KEY": "sk-test",
                "SEMANTIC_CACHE_ENABLED": False,
                "QA_CONFIRM_SHOW_MATCHED": False,
                **overrides,
            }
        )
        return RAGCache(db_path=str(tmp_path / "cache.db"), settings=cfg, index_version="index-a")

    first = cache()
    second = cache(QA_CONFIRM_MATCHED_MAX_CHARS=200)
    sig1 = first._signature("вопрос", "procedure", "гидросистема", "ТО-1", "hybrid", "qa001")
    sig2 = second._signature("вопрос", "procedure", "гидросистема", "ТО-1", "hybrid", "qa001")
    assert sig1 != sig2
    assert sig1["qa_confirm_show_matched"] is False
    assert sig1["qa_confirm_prompt_version"] == "1"


def test_217_journal_restore_and_schema_migration(tmp_path):
    base = tmp_path / "qa_base.yaml"
    base.write_text(
        "records:\n- id: qa001\n  question: Основной вопрос\n  paraphrases:\n  - Перефразировка\n  answer: Ответ\n",
        encoding="utf-8",
    )
    cfg = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "PROXYAPI_API_KEY": "sk-test",
            "QA_BASE_FILE": str(base),
            "REQUEST_LOG_DB": str(tmp_path / "requests.db"),
            "LOG_QA_CANDIDATES": True,
        }
    )
    path = cfg.resolve_path("REQUEST_LOG_DB")
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(
            """
            CREATE TABLE requests (
                id INTEGER PRIMARY KEY, request_uuid TEXT UNIQUE, ts_utc TEXT,
                status TEXT, created_utc TEXT, query_raw TEXT
            );
            INSERT INTO requests VALUES (1, 'old', '2026-01-01T00:00:00+00:00', 'ok', '2026-01-01T00:00:00+00:00', 'старый');
            CREATE TABLE qa_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_uuid TEXT NOT NULL,
                request_log_id INTEGER NOT NULL,
                rank INTEGER NOT NULL,
                qa_id TEXT,
                distance REAL,
                match_kind TEXT NOT NULL DEFAULT 'embedding'
            );
            INSERT INTO qa_candidates (request_uuid, request_log_id, rank, qa_id, distance)
            VALUES ('old', 1, 1, 'qa001', 0.2);
            CREATE TABLE spend_daily (
                period TEXT PRIMARY KEY, budget_rub REAL, actual_rub REAL,
                estimated_rub REAL, unknown_count INTEGER, calls_count INTEGER,
                limit_rub REAL, updated_utc TEXT
            );
            INSERT INTO spend_daily VALUES ('2026-12-19', 1, 1, 0, 0, 1, 100, 'old');
            PRAGMA user_version=7;
            """
        )
    log = RequestLog(cfg)
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
        assert conn.execute("SELECT query_raw FROM requests WHERE request_uuid='old'").fetchone()[0] == "старый"
        assert conn.execute("SELECT budget_rub FROM spend_daily").fetchone()[0] == 1
        columns = {row[1] for row in conn.execute("PRAGMA table_info(qa_candidates)")}
        assert {"matched_vid", "matched_kind"} <= columns
        assert "qa_base_sha256" in {row[1] for row in conn.execute("PRAGMA table_info(requests)")}

    context = RequestContext(request_no=1, session_id="console:test")
    log.create_request(context, "Вопрос")
    digest = hashlib.sha256(base.read_bytes()).hexdigest()
    log.finalize(
        context,
        {
            "status": "ok",
            "answer": "Ответ",
            "answer_source": "qa_hybrid",
            "qa_id": "qa001",
            "qa_base_sha256": digest,
            "qa_candidates": [
                {
                    "qa_id": "qa001",
                    "rank": 1,
                    "matched_vid": "qa001:paraphrase:1",
                    "matched_kind": "paraphrase",
                    "distance": 0.2,
                }
            ],
        },
    )
    with sqlite3.connect(path) as conn:
        stored = conn.execute(
            "SELECT matched_vid, matched_kind FROM qa_candidates WHERE request_uuid=?",
            (context.request_uuid,),
        ).fetchone()
        assert stored == ("qa001:paraphrase:1", "paraphrase")
        blob = " ".join(
            str(value)
            for row in conn.execute("SELECT * FROM qa_candidates WHERE request_uuid=?", (context.request_uuid,))
            for value in row
        )
        assert "Перефразировка" not in blob
    restored = log.restore_matched(context.request_uuid)
    assert restored[0]["matched_text"] == "Перефразировка"
    base.write_text(base.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    changed = log.restore_matched(context.request_uuid)
    assert changed[0]["matched_vid"] == "qa001:paraphrase:1"
    assert changed[0]["note"] == "текст базы изменился"
    old = log.restore_matched("old")
    assert old[0]["note"] == "текст базы изменился"


def _stub_run(correct=True, false_direct=False, paraphrase=True, decision="direct"):
    return {
        "results": [
            {
                "id": "q1",
                "question": "вопрос",
                "decision": decision,
                "qa_id": "qa001",
                "decision_correct": correct,
                "false_direct": false_direct,
                "confirm_called": True,
                "expected_in_candidates": True,
                "matched_kind": "paraphrase" if paraphrase else "question",
                "reason": "confirmed",
                "d1": 0.2,
                "expected_decision": "direct",
                "record_correct": True,
            }
        ]
    }


def test_218_confirm_ab_report_and_prompt_invalidation(tmp_path):
    v1 = [_stub_run(), _stub_run(), _stub_run()]
    v2_ok = [_stub_run(), _stub_run(), _stub_run()]
    report = write_confirm_ab(v1, v2_ok, tmp_path, {"v1": "aaa", "v2": "bbb"})
    assert report["verdict"]["accepted"] is True
    assert (tmp_path / Path(report["path"]).name).exists() or Path(report["path"]).exists()
    v2_bad = [_stub_run(false_direct=True), _stub_run(), _stub_run()]
    rejected = accept_matched(v1, v2_bad)
    assert rejected["accepted"] is False
    assert rejected["show_matched"] is False
    assert confirm_ab_current(report, {"v1": "aaa", "v2": "bbb"})
    assert not confirm_ab_current(report, {"v1": "aaa", "v2": "changed"})


def _vec_for(distance_from_origin_angle: float) -> list[float]:
    return [math.cos(distance_from_origin_angle), math.sin(distance_from_origin_angle)]


def _angle(distance: float) -> float:
    return math.acos(max(-1.0, min(1.0, 1.0 - distance)))


def test_219_overlap_codes_and_working_band():
    cfg = load_settings(cli_overrides={"PROXYAPI_API_KEY": "sk-test"})
    records = [
        {"id": "qaA", "question": "вопрос A", "paraphrases": ["свой A"], "answer": "ответ A", "intent": "procedure", "status": "active"},
        {"id": "qaB", "question": "вопрос B", "paraphrases": [], "answer": "ответ B", "intent": "procedure", "status": "active"},
        {"id": "qaC", "question": "вопрос C", "paraphrases": [], "answer": "ответ C", "intent": "procedure", "status": "active", "answer_group": "g1"},
        {"id": "qaD", "question": "вопрос D", "paraphrases": [], "answer": "ответ D", "intent": "procedure", "status": "active", "answer_group": "g1"},
    ]
    embeddings = {
        "qaA:question:0": _vec_for(0.0),
        "qaA:paraphrase:1": _vec_for(_angle(0.10)),
        "qaB:question:0": _vec_for(_angle(0.20)),
        "qaC:question:0": _vec_for(_angle(0.50)),
        "qaD:question:0": _vec_for(_angle(0.51)),
    }
    report = analyze(records, embeddings, cfg, 0.40)
    assert report["pair_count"] == 10
    row = next(
        item
        for pair in report["pairs"]
        for item in pair["rows"]
        if item["vid"] == "qaA:question:0" and item["foreign_id"] == "qaB"
    )
    assert "O-04" in row["codes"]
    assert "O-03" not in row["codes"]
    lone = [
        {"id": "qaX", "question": "один", "paraphrases": [], "answer": "x", "intent": "procedure"},
        {"id": "qaY", "question": "два", "paraphrases": [], "answer": "y", "intent": "procedure"},
    ]
    lone_emb = {"qaX:question:0": _vec_for(0.0), "qaY:question:0": _vec_for(_angle(0.20))}
    lone_report = analyze(lone, lone_emb, cfg, 0.25)
    codes = [code for pair in lone_report["pairs"] for row in pair["rows"] for code in row["codes"]]
    assert "O-03" in codes
    assert working_band_max(settings(QA_CONFIRM_BAND_SELECTED=False)) == 0.40
    assert working_band_max(settings(QA_CONFIRM_BAND_SELECTED=True, QA_CONFIRM_BAND_MAX_DISTANCE=0.25)) == 0.25
    with pytest.raises(ValueError):
        from assistant_api.qa_layer.overlap import build_overlap_report

        class Dummy:
            settings = cfg
            kb_version = "kb"
            name = "missing"
            client = SimpleNamespace(get_collection=lambda name: (_ for _ in ()).throw(RuntimeError("no")))

        build_overlap_report(cfg, Dummy(), band_max=0.10)


def test_220_pair_classes_and_switch_risk():
    cfg = load_settings(cli_overrides={"PROXYAPI_API_KEY": "sk-test"})
    left = {"id": "qa1", "question": "Как часто проводится ТО-1?", "answer": "Раз в год", "intent": "periodicity", "paraphrases": []}
    right = {"id": "qa2", "question": "Как часто проводится СО?", "answer": "Раз в год", "intent": "procedure", "paraphrases": []}
    assert formulation_class(left, right, left["question"], right["question"], cfg, False) == "group"
    proc = {"id": "qa3", "question": "Как заменить фильтр?", "answer": "Снимите фильтр", "intent": "procedure", "paraphrases": [], "part": "фильтр"}
    period = {"id": "qa4", "question": "Как часто менять масло?", "answer": "Раз в год", "intent": "periodicity", "paraphrases": [], "part": "масло"}
    assert formulation_class(proc, period, proc["question"], period["question"], cfg, False) == "separable"
    same_a = {"id": "qa5", "question": "Как заменить фильтр насоса?", "answer": "Снимите фильтр насоса", "intent": "procedure", "paraphrases": []}
    same_b = {"id": "qa6", "question": "Как заменить фильтр бака?", "answer": "Снимите фильтр бака", "intent": "procedure", "paraphrases": []}
    assert formulation_class(same_a, same_b, same_a["question"], same_b["question"], cfg, True) == "rewrite"
    assert formulation_class(same_a, same_b, same_a["question"], same_b["question"], cfg, False) == "confirm_only"

    records = [
        {**proc, "status": "active", "answer_group": "g-proc"},
        {
            "id": "qa3b",
            "question": "Как заменить фильтр насоса?",
            "answer": "Снимите фильтр",
            "intent": "procedure",
            "paraphrases": [],
            "part": "фильтр",
            "status": "active",
            "answer_group": "g-proc",
        },
        {**period, "status": "active", "answer_group": "g-period"},
        {
            "id": "qa4b",
            "question": "Как часто менять масло в баке?",
            "answer": "Раз в год",
            "intent": "periodicity",
            "paraphrases": [],
            "part": "масло",
            "status": "active",
            "answer_group": "g-period",
        },
    ]
    embeddings = {
        "qa3:question:0": _vec_for(0.0),
        "qa3b:question:0": _vec_for(_angle(0.32)),
        "qa4:question:0": _vec_for(_angle(0.33)),
        "qa4b:question:0": _vec_for(_angle(0.34)),
    }
    report = analyze(records, embeddings, cfg, 0.40)
    pair = next(item for item in report["pairs"] if item["overlap_key"] == "O:qa3:qa4")
    assert pair["class"] == "separable"
    assert pair["switch_risk"] == "near"
    far_report = analyze(records, embeddings, cfg, 0.25)
    far_pair = next((item for item in far_report["pairs"] if item["overlap_key"] == "O:qa3:qa4"), None)
    assert far_pair is None or far_pair["switch_risk"] is None


def test_221_review_overlap_requires_fresh_report(tmp_path):
    base = tmp_path / "qa_base.yaml"
    base.write_text(
        "records:\n"
        "- id: qa001\n  question: Как заменить фильтр?\n  paraphrases: []\n  answer: Снимите фильтр\n  intent: procedure\n  source: ['1.1']\n"
        "- id: qa002\n  question: Как часто менять масло?\n  paraphrases: []\n  answer: Раз в год\n  intent: periodicity\n  source: ['1.1']\n",
        encoding="utf-8",
    )
    reports = tmp_path / "reports"
    reports.mkdir()
    manifest = tmp_path / "manifest.json"
    review_log = tmp_path / "review.jsonl"
    cfg = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "PROXYAPI_API_KEY": "sk-test",
            "QA_BASE_FILE": str(base),
            "QA_MANIFEST_FILE": str(manifest),
            "QA_REPORTS_DIR": str(reports),
            "QA_REVIEW_LOG": str(review_log),
            "QA_CONFIRM_BAND_SELECTED": False,
        }
    )
    digest = hashlib.sha256(base.read_bytes()).hexdigest()
    report = {
        "pairs": [
            {
                "overlap_key": "O:qa001:qa002",
                "qa_id1": "qa001",
                "qa_id2": "qa002",
                "pair_sha256": "abc",
                "class": "rewrite",
                "rows": [{"codes": ["O-03"], "vid": "qa001:question:0", "foreign_vid": "qa002:question:0"}],
            }
        ]
    }
    json_path = reports / "overlap_test.json"
    md_path = reports / "overlap_test.md"
    json_path.write_text(json.dumps(report), encoding="utf-8")
    md_path.write_text("отчёт", encoding="utf-8")
    manifest.write_text(
        json.dumps({"overlap_report": {"path": str(md_path), "qa_base_sha256": digest, "band_max": 0.40}}),
        encoding="utf-8",
    )
    fresh, _reason = report_freshness(cfg, json.loads(manifest.read_text(encoding="utf-8")))
    assert fresh
    review_overlap(cfg, "O:qa001:qa002", "accepted", "Степанов П.В.", "допустимо")
    lines = review_log.read_text(encoding="utf-8").splitlines()
    assert any('"phase": "done"' in line and "overlap_reviewed" in line for line in lines)
    stale = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "PROXYAPI_API_KEY": "sk-test",
            "QA_BASE_FILE": str(base),
            "QA_MANIFEST_FILE": str(manifest),
            "QA_REPORTS_DIR": str(reports),
            "QA_REVIEW_LOG": str(review_log),
            "QA_CONFIRM_BAND_SELECTED": True,
            "QA_CONFIRM_BAND_MAX_DISTANCE": 0.30,
        }
    )
    before = review_log.read_text(encoding="utf-8")
    manifest_before = manifest.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="неактуален"):
        review_overlap(stale, "O:qa001:qa002", "accepted", "Степанов П.В.", "повтор")
    assert review_log.read_text(encoding="utf-8") == before
    assert manifest.read_text(encoding="utf-8") == manifest_before


def test_222_startup_and_summary_overlap_status(tmp_path):
    from assistant_api.admin_summary import AdminSummary
    from assistant_api.rag_pipeline import RAGPipeline

    cfg = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "PROXYAPI_API_KEY": "sk-test",
            "TG_ADMIN_IDS": "1",
            "QA_MANIFEST_FILE": str(tmp_path / "manifest.json"),
            "QA_BASE_FILE": str(tmp_path / "qa_base.yaml"),
        }
    )
    (tmp_path / "qa_base.yaml").write_text("records: []\n", encoding="utf-8")
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    fresh, reason = report_freshness(cfg, {})
    assert not fresh
    summary = AdminSummary.__new__(AdminSummary)
    summary.settings = cfg
    line = summary._overlap_line()
    assert "неактуален" in line
    assert reason
    assert hasattr(RAGPipeline, "_log_overlap_status")


def test_startup_requires_prompt_file(monkeypatch, tmp_path):
    monkeypatch.setattr("assistant_api.qa_layer.confirm.PROMPT_DIR", tmp_path)
    with pytest.raises(RuntimeError):
        require_confirm_prompt(settings(QA_CONFIRM_SHOW_MATCHED=False))
