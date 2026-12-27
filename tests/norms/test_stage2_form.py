"""Этап 2: форма слушает только localhost и не затирает чужую правку."""

from __future__ import annotations

import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from assistant_api.norms.form import NormsForm
from assistant_api.norms.store import NormsStore
from assistant_api.norms.ui import serve


def _seed(store: NormsStore) -> None:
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
        text="4.1. РАЗДЕЛ\n\nПрогрев не менее 15 мин. Прогрев не менее 20 мин.\n",
    )
    store.add_topic("t-1", "время прогрева")
    text = store.revision_text("rev-1")
    for norm_id, quote, number in (
        ("n-15", "не менее 15 мин.", 15),
        ("n-20", "не менее 20 мин.", 20),
    ):
        start = text.find(quote)
        store.add_draft(
            norm_id=norm_id,
            revision_id="rev-1",
            section_id=store.section_for("rev-1", start),
            quote=quote,
            char_start=start,
            char_end=start + len(quote),
            norm_type="значение",
            topic_id="t-1",
            value={"operator": ">=", "number": number, "unit": "мин"},
        )


def test_form_listens_locally_and_rejects_stale_decision(tmp_path):
    store = NormsStore(tmp_path / "norms.db")
    _seed(store)
    form = NormsForm(store)
    server = serve(tmp_path / "norms.db", "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert server.server_address[0] == "127.0.0.1"
        base = f"http://127.0.0.1:{server.server_port}"
        page = urlopen(base + "/").read().decode("utf-8")
        token = page.split('const csrf = "', 1)[1].split('"', 1)[0]
        topic = json.loads(urlopen(base + "/api/topic?id=t-1").read().decode("utf-8"))
        assert "отличается" in topic["preview"] or topic["differing"]

        stale = Request(
            base + "/api/decision",
            data=json.dumps(
                {
                    "topic_id": "t-1",
                    "kind": "отложено",
                    "basis": "проверка",
                    "actor": "Степанов П.В.",
                    "stamp": "устаревшая",
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-CSRF-Token": token},
            method="POST",
        )
        try:
            urlopen(stale)
            raise AssertionError("устаревшее решение должно быть отклонено")
        except HTTPError as exc:
            assert exc.code == 400

        foreign = Request(
            base + "/api/decision",
            data=json.dumps(
                {
                    "topic_id": "t-1",
                    "kind": "отложено",
                    "basis": "проверка",
                    "actor": "Степанов П.В.",
                    "stamp": topic["stamp"],
                }
            ).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-CSRF-Token": token,
                "Origin": "http://example.com",
            },
            method="POST",
        )
        try:
            urlopen(foreign)
            raise AssertionError("чужой запрос должен быть отклонён")
        except HTTPError as exc:
            assert exc.code == 403

        saved = Request(
            base + "/api/decision",
            data=json.dumps(
                {
                    "topic_id": "t-1",
                    "kind": "допустимы разные значения",
                    "basis": "проверка",
                    "actor": "Степанов П.В.",
                    "stamp": topic["stamp"],
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-CSRF-Token": token},
            method="POST",
        )
        result = json.loads(urlopen(saved).read().decode("utf-8"))
        assert result["state"] == "допустимы разные значения"
        assert form.topic("t-1")["history"]
    finally:
        server.shutdown()
        store.close()


def test_different_topics_are_no_longer_shown_together(tmp_path):
    store = NormsStore(tmp_path / "norms.db")
    _seed(store)
    form = NormsForm(store)
    topic = form.topic("t-1")
    result = form.save_decision(
        topic_id="t-1",
        kind="разные предметы",
        basis="это разные предметы",
        actor="Степанов П.В.",
        stamp=topic["stamp"],
    )
    assert result["separated"] is True
    topics = {item["topic_id"] for item in result["topics"]}
    assert len(topics) == 2
    quotes = []
    for item in result["topics"]:
        shown = form.topic(item["topic_id"])
        assert len(shown["norms"]) == 1
        quotes.append(shown["norms"][0]["quote"])
    assert "не менее 15 мин." in quotes
    assert "не менее 20 мин." in quotes
    assert form.topic_stamp("t-1") == ""
    store.close()


def test_decision_without_basis_is_rejected(tmp_path):
    store = NormsStore(tmp_path / "norms.db")
    _seed(store)
    form = NormsForm(store)
    topic = form.topic("t-1")
    try:
        form.save_decision(
            topic_id="t-1",
            kind="отложено",
            basis="",
            actor="Степанов П.В.",
            stamp=topic["stamp"],
        )
        raise AssertionError("решение без основания не сохраняется")
    except Exception as exc:
        assert "комментарий" in str(exc).lower() or "основан" in str(exc).lower()
    store.close()
