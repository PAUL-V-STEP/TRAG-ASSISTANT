"""Тест 201: сверка слотов в трёх состояниях."""

from __future__ import annotations

from scripts.slots_diff import WATCH, _false_level, _label, _questions, _slots


def test_slots_diff_covers_294_questions_and_watch_ids():
    rows = _questions()
    assert len(rows) == 294
    by_id = {qid: question for _source, qid, question in rows}
    assert WATCH <= set(by_id)
    for qid in sorted(WATCH):
        slots = _slots(by_id[qid], "v1")
        assert not _false_level(by_id[qid], slots.get("maintenance_level")), qid
    changed = 0
    for _source, qid, question in rows:
        off = _slots(question, "off")
        lemma = _slots(question, "lemma")
        rules = _slots(question, "v1")
        for before, after in ((off, lemma), (lemma, rules)):
            label, reason = _label(question, before, after)
            assert label in {"верно", "ложно"}, qid
            assert reason, qid
        if off != lemma or lemma != rules:
            changed += 1
    assert changed > 0
