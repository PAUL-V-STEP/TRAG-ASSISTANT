from __future__ import annotations

import sqlite3

from assistant_api.index_registry import IndexRegistry


def test_v1_registry_migration_preserves_rows_and_adds_section_schema(tmp_path):
    path = tmp_path / "registry.sqlite"
    with sqlite3.connect(path) as conn:
        conn.executescript(
            """
            CREATE TABLE index_versions (
                index_version TEXT PRIMARY KEY,
                kb_version TEXT NOT NULL,
                provider TEXT NOT NULL,
                embedding_model TEXT NOT NULL,
                embedding_dimensions INTEGER NOT NULL,
                chunker_version TEXT NOT NULL,
                chunk_size INTEGER NOT NULL,
                overlap INTEGER NOT NULL,
                chunks_count INTEGER NOT NULL DEFAULT 0,
                built_utc TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('building', 'ready'))
            );
            CREATE TABLE chunk_registry (
                index_version TEXT NOT NULL,
                chunk_id TEXT NOT NULL,
                position INTEGER NOT NULL,
                source_path TEXT NOT NULL,
                char_start INTEGER NOT NULL,
                char_end INTEGER NOT NULL,
                text_sha256 TEXT NOT NULL,
                created_utc TEXT NOT NULL,
                PRIMARY KEY(index_version, chunk_id),
                UNIQUE(index_version, position)
            );
            CREATE TABLE index_llm_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                index_version TEXT NOT NULL,
                ts_utc TEXT NOT NULL,
                kind TEXT NOT NULL,
                attempt_no INTEGER NOT NULL,
                model TEXT NOT NULL,
                prompt_tokens INTEGER,
                completion_tokens INTEGER,
                embedding_tokens INTEGER,
                total_tokens INTEGER,
                reasoning_effort TEXT,
                reasoning_tokens INTEGER,
                cost_rub REAL,
                cost_source TEXT NOT NULL,
                budget_amount_rub REAL,
                latency_ms REAL,
                http_status INTEGER,
                error_type TEXT,
                error_message TEXT,
                raw_json TEXT
            );
            CREATE TABLE journal (id INTEGER PRIMARY KEY, body TEXT);
            INSERT INTO journal VALUES (1, 'preserved');
            INSERT INTO index_versions VALUES (
                'old', 'kb-old', 'proxyapi', 'embedding', 1536,
                '1', 500, 100, 1, '2025-01-01', 'ready'
            );
            INSERT INTO chunk_registry VALUES (
                'old', 'chunk-old', 0, 'manual.txt', 0, 10, 'hash', 'created'
            );
            INSERT INTO index_llm_calls (
                index_version, ts_utc, kind, attempt_no, model, cost_source
            ) VALUES ('old', '2025-01-01', 'embed_index', 1, 'embedding', 'actual');
            PRAGMA user_version=1;
            """
        )

    registry = IndexRegistry(path)
    # Повторное открытие не выполняет миграцию повторно и не дублирует данные.
    IndexRegistry(path)

    version = registry.get_version("old")
    assert version["status"] == "ready"
    assert version["section_context_prefix"] == ""
    assert version["ref_extract_version"] == 1
    assert version["missing_docs_sha256"] is None
    chunk = registry.chunks("old")[0]
    assert chunk["chunk_id"] == "chunk-old"
    assert chunk["section_id"] is None
    assert chunk["embedding_text_sha256"] is None
    assert registry.calls("old")[0]["kind"] == "embed_index"
    assert registry.calls("old")[0]["ledger_id"] is None
    assert registry.sections("old") == []

    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
        assert conn.execute("SELECT body FROM journal").fetchone()[0] == "preserved"
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert "section_registry" in tables
        assert "index_alerts" in tables
        indexes = {
            row[1]: bool(row[2])
            for row in conn.execute("PRAGMA index_list(chunk_registry)")
        }
        assert indexes["idx_chunk_registry_section_part"] is True
        ledger_indexes = {
            row[1]: bool(row[2])
            for row in conn.execute("PRAGMA index_list(index_llm_calls)")
        }
        assert ledger_indexes["idx_index_llm_calls_ledger"] is True


def test_index_alert_counter_survives_restart_without_repeat_notification(tmp_path):
    registry = IndexRegistry(tmp_path / "registry.sqlite")
    with sqlite3.connect(registry.db_path) as conn:
        conn.execute(
            """
            INSERT INTO index_versions (
                index_version, kb_version, provider, embedding_model,
                embedding_dimensions, chunker_version, chunk_size, overlap,
                built_utc, status
            ) VALUES ('idx', 'kb', 'proxyapi', 'embedding', 1536, '2', 500, 100, 'now', 'ready')
            """
        )
    first = registry.record_alert("idx", "section_incomplete", ts_utc="2026-12-20T00:00:00+00:00")
    assert first["events_count"] == 1 and first["notified_ts_utc"] is None
    registry.mark_alert_notified("idx", "section_incomplete", ts_utc="2026-12-20T00:01:00+00:00")

    restarted = IndexRegistry(registry.db_path)
    second = restarted.record_alert("idx", "section_incomplete", ts_utc="2026-12-20T01:00:00+00:00")
    assert second["events_count"] == 2
    assert second["first_ts_utc"] == "2026-12-20T00:00:00+00:00"
    assert second["last_ts_utc"] == "2026-12-20T01:00:00+00:00"
    assert second["notified_ts_utc"] == "2026-12-20T00:01:00+00:00"
