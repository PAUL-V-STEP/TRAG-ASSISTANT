"""Тест 201: сверка слотов в трёх состояниях."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from scripts.slots_diff import (
    WATCH,
    _false_level,
    _label,
    _questions,
    _slots,
    glossary_files_sha256,
    glossary_sha256,
    load_reviews,
    question_sha256,
    review_accepts,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "glossary_383c34a"
CONTROL = "9304b8b285120587891ec5766699ca36c58885d99512d39e29853c092b44d126"
CANON = "5038baecb272359c4574dc6fabba2593a322bc50d99641fe366f6febe1329ba9"
EXTRA = "c9025a06b2a1207826450f297bf44f63d0c82df7f67a253a892b31bc763e6ddf"


def test_slots_diff_covers_294_questions_and_watch_ids():
    rows = _questions()
    assert len(rows) == 294
    by_id = {qid: question for _source, qid, question in rows}
    assert WATCH <= set(by_id)
    for qid in sorted(WATCH):
        slots = _slots(by_id[qid], "v2")
        assert not _false_level(by_id[qid], slots.get("maintenance_level")), qid
    changed = 0
    for _source, qid, question in rows:
        off = _slots(question, "off")
        lemma = _slots(question, "lemma")
        rules = _slots(question, "v2")
        for before, after in ((off, lemma), (off, rules)):
            label, reason = _label(question, before, after)
            assert label in {"верно", "ложно"}, qid
            assert reason, qid
        if off != lemma or off != rules:
            changed += 1
    assert changed > 0


def test_glossary_hash_fixture_and_transforms(tmp_path):
    canon = (FIXTURE / "glossary_canonical.yaml").read_bytes()
    extra = (FIXTURE / "glossary_extra.yaml").read_bytes()
    assert glossary_sha256(canon, extra) == CONTROL
    assert glossary_files_sha256(FIXTURE / "glossary_canonical.yaml", FIXTURE / "glossary_extra.yaml") == (
        CANON,
        EXTRA,
        CONTROL,
    )
    assert glossary_sha256(canon + b"\n# comment\n", extra) != CONTROL
    assert glossary_sha256(canon, extra + b"\n# comment\n") != CONTROL
    assert glossary_sha256(extra, canon) != CONTROL
    assert glossary_sha256(canon.replace(b"\n", b"\r\n"), extra.replace(b"\n", b"\r\n")) == CONTROL
    missing = tmp_path / "missing.yaml"
    with pytest.raises(FileNotFoundError):
        glossary_files_sha256(missing, FIXTURE / "glossary_extra.yaml")


def _review(**overrides):
    item = {
        "set": "H2",
        "id": "h2-35",
        "question_sha256": question_sha256("вопрос"),
        "slot": "part",
        "old_value": "гидрожидкость",
        "new_value": "бак гидросистемы",
        "decision": "confirmed",
        "by": "Степанов П.В.",
        "date": "2026-12-22",
        "note": "fixture",
        "lemma_rules_version": "2",
        "glossary_sha256": CONTROL,
    }
    item.update(overrides)
    return item


def test_slots_review_confirmation_rules(tmp_path):
    path = tmp_path / "slots_review.yaml"
    path.write_text(yaml.safe_dump([_review()], allow_unicode=True), encoding="utf-8")
    reviews = load_reviews(path)
    assert review_accepts("вопрос", "H2", "h2-35", "part", "гидрожидкость", "бак гидросистемы", CONTROL, reviews)
    assert not review_accepts("вопрос", "H2", "h2-35", "part", "гидрожидкость", "бак гидросистемы", CONTROL, [])
    rejected = load_reviews(_write(tmp_path / "rejected.yaml", [_review(decision="rejected")]))
    assert not review_accepts("вопрос", "H2", "h2-35", "part", "гидрожидкость", "бак гидросистемы", CONTROL, rejected)
    other_q = load_reviews(_write(tmp_path / "question.yaml", [_review(question_sha256="0" * 64)]))
    assert not review_accepts("вопрос", "H2", "h2-35", "part", "гидрожидкость", "бак гидросистемы", CONTROL, other_q)
    other_g = load_reviews(_write(tmp_path / "glossary.yaml", [_review(glossary_sha256="1" * 64)]))
    assert not review_accepts("вопрос", "H2", "h2-35", "part", "гидрожидкость", "бак гидросистемы", CONTROL, other_g)
    other_v = load_reviews(_write(tmp_path / "version.yaml", [_review(lemma_rules_version="1")]))
    assert not review_accepts("вопрос", "H2", "h2-35", "part", "гидрожидкость", "бак гидросистемы", CONTROL, other_v)
    incomplete = tmp_path / "incomplete.yaml"
    incomplete.write_text("- set: H2\n  id: h2-35\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_reviews(incomplete)
    duplicate = tmp_path / "duplicate.yaml"
    duplicate.write_text(yaml.safe_dump([_review(), _review()], allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError):
        load_reviews(duplicate)


def _write(path: Path, rows: list[dict]) -> Path:
    path.write_text(yaml.safe_dump(rows, allow_unicode=True), encoding="utf-8")
    return path
