from __future__ import annotations

import json

import pytest

from assistant_api.norms.form import NormsForm
from assistant_api.norms.forms import normalize_form
from assistant_api.norms.store import NormsError, NormsStore


def _ready(tmp_path) -> NormsForm:
    store = NormsStore(tmp_path / "norms.db")
    store.load_revision(
        product_id="al-3u-m6",
        product_name="АЛ 3У-М6",
        document_id="doc",
        code="ТО",
        title="ТО",
        doc_type="руководство",
        revision_id="rev-1",
        label="1",
        source_name="manual.txt",
        text="4.1. РАЗДЕЛ\n\nПрогрев не менее 15 мин.\n",
    )
    store.add_topic("t-1", "время прогрева")
    text = store.revision_text("rev-1")
    quote = "не менее 15 мин."
    start = text.find(quote)
    store.add_draft(
        norm_id="n-15",
        revision_id="rev-1",
        section_id=store.section_for("rev-1", start),
        quote=quote,
        char_start=start,
        char_end=start + len(quote),
        norm_type="значение",
        topic_id="t-1",
    )
    form = NormsForm(store)
    form._ensure_proposals()
    store._conn.execute(
        """
        INSERT INTO form_proposals(form_id, card_id, text, normalized, topic_ids, state)
        VALUES (?, ?, ?, ?, ?, 'предложение')
        """,
        ("qa-1", "qa001", "Сколько греть?", normalize_form("Сколько греть?"), json.dumps(["t-1"])),
    )
    store._conn.commit()
    return form


def test_confirm_writes_approved_formulation(tmp_path):
    form = _ready(tmp_path)
    shown = form.formulation("qa-1")
    form.confirm_formulation(
        form_id="qa-1",
        topic_ids=["t-1"],
        actor="Степанов П.В.",
        comment="предмет верный",
        stamp=shown["stamp"],
    )
    saved = form.store._conn.execute("SELECT topic_ids FROM question_forms WHERE form_id='qa-1'").fetchone()
    assert json.loads(saved["topic_ids"]) == ["t-1"]
    assert form.formulations() == []


def test_confirm_requires_comment_and_a_topic(tmp_path):
    form = _ready(tmp_path)
    shown = form.formulation("qa-1")
    with pytest.raises(NormsError, match="комментарий"):
        form.confirm_formulation(
            form_id="qa-1",
            topic_ids=["t-1"],
            actor="Степанов П.В.",
            comment="",
            stamp=shown["stamp"],
        )
    with pytest.raises(NormsError, match="предмет"):
        form.confirm_formulation(
            form_id="qa-1",
            topic_ids=[],
            actor="Степанов П.В.",
            comment="без предмета",
            stamp=shown["stamp"],
        )
