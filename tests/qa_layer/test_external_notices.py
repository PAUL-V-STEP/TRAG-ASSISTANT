from __future__ import annotations

import yaml

from assistant_api.external_docs import qa_record_notices
from assistant_api.qa_layer.matcher import QADecision
from assistant_api.qa_layer.responder import format_direct
from assistant_api.settings import load_settings


def settings_with_catalog(tmp_path, documents):
    path = tmp_path / "missing_docs.yaml"
    path.write_text(
        yaml.safe_dump({"version": 1, "documents": documents}, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "MISSING_DOCS_FILE": str(path),
        }
    )


def test_qa_notices_use_only_known_verified_missing_documents(tmp_path):
    settings = settings_with_catalog(
        tmp_path,
        [
            {"doc_id": "one", "title": "Первый документ", "status": "missing", "verified_by": "owner"},
            {"doc_id": "two", "title": "Второй документ", "status": "missing", "verified_by": "owner"},
            {"doc_id": "three", "title": "Третий документ", "status": "missing", "verified_by": "owner"},
            {"doc_id": "draft", "title": "Черновик", "status": "missing", "verified_by": "draft"},
            {"doc_id": "present", "title": "Уже есть", "status": "in_kb", "verified_by": "owner"},
        ],
    )
    record = {"external_doc_ids": ["unknown", "draft", "present", "one", "one", "two", "three"]}
    notices = qa_record_notices(record, settings)
    assert [notice.doc_id for notice in notices] == ["one", "two"]
    assert all(notice.n is None and notice.source == "qa_record" for notice in notices)
    assert qa_record_notices({}, settings) == []
    assert qa_record_notices({"source": ["4.3.3"]}, settings) == []


def test_direct_notice_is_between_answer_and_source(tmp_path):
    settings = settings_with_catalog(
        tmp_path,
        [{"doc_id": "one", "title": "Первый документ", "status": "missing", "verified_by": "owner"}],
    )
    record = {
        "answer": "Готовый ответ",
        "source": ["4.3.3"],
        "external_doc_ids": ["one"],
    }
    notices = qa_record_notices(record, settings)
    answer = format_direct(QADecision(decision="direct", qa_id="qa001", record=record), ref_notices=notices)
    assert answer.index("Готовый ответ") < answer.index("Примечание.") < answer.index("Источник: п. 4.3.3")
    assert "Первый документ" in answer
    assert notices[0].as_dict() == {
        "notice_identity": "doc:one",
        "doc_id": "one",
        "n": None,
        "source": "qa_record",
    }


def test_current_catalog_covers_all_qa_external_ids():
    settings = load_settings()
    for qa_id, expected in (
        ("qa021", ["battery-instruction"]),
        ("qa024", ["battery-instruction"]),
        ("qa026", ["appendix-3"]),
        ("qa042", ["hydro-pump-re"]),
        ("qa048", ["atego-1518-re", "vehicle-to-ie"]),
    ):
        base = yaml.safe_load(settings.resolve_path("QA_BASE_FILE").read_text(encoding="utf-8"))
        record = next(row for row in base["records"] if row["id"] == qa_id)
        assert [notice.doc_id for notice in qa_record_notices(record, settings)] == expected
