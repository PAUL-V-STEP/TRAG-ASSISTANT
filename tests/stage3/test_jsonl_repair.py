from __future__ import annotations

import json
import sqlite3

from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.request_log import RequestLog
from assistant_api.settings import load_settings


def pipeline_for(tmp_path):
    settings = load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path)})
    pipeline = RAGPipeline.__new__(RAGPipeline)
    pipeline.settings = settings
    pipeline.request_log = RequestLog(settings)
    pipeline.startup_notifications = []
    return pipeline


def test_complete_json_object_without_newline_is_only_terminated(tmp_path):
    pipeline = pipeline_for(tmp_path)
    path = pipeline.settings.resolve_path("PIPELINE_LOG_FILE")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"event":"ok"}', encoding="utf-8")
    pipeline._repair_pipeline_jsonl()
    assert path.read_bytes().endswith(b"\n")
    with sqlite3.connect(pipeline.request_log.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0] == 0


def test_damaged_jsonl_tail_gets_stable_incident_without_text(tmp_path):
    pipeline = pipeline_for(tmp_path)
    path = pipeline.settings.resolve_path("PIPELINE_LOG_FILE")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'{"event":"ok"}\n{"event":"secret-question"')
    pipeline._repair_pipeline_jsonl()
    assert path.read_bytes().endswith(b"\n")
    with sqlite3.connect(pipeline.request_log.db_path) as conn:
        row = conn.execute("SELECT kind, details_json FROM incidents").fetchone()
    assert row[0] == "jsonl_damaged"
    details = json.loads(row[1])
    assert details["offset"] == 15
    assert details["length"] == len(b'{"event":"secret-question"')
    assert "secret-question" not in row[1]
    assert pipeline.startup_notifications
