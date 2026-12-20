from __future__ import annotations

import gzip
import json
import sqlite3
from collections import namedtuple
from pathlib import Path

from assistant_api.backup import BackupManager
from assistant_api.cache import RAGCache
from assistant_api.context import RequestContext
from assistant_api.disk_guard import DiskGuard
from assistant_api.index_registry import IndexRegistry
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.request_log import RequestLog
from assistant_api.settings import load_settings
from assistant_api.telegram_bot import IncomingMessage, TelegramBotService

Usage = namedtuple("Usage", "total used free")


def settings_for(tmp_path, **overrides):
    return load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "PROXYAPI_API_KEY": "test-key",
            **overrides,
        }
    )


def test_disk_transitions_notify_only_on_changes_and_resume_below_warn(tmp_path):
    ratios = iter([0.79, 0.80, 0.85, 0.95, 0.85, 0.79])
    settings = settings_for(tmp_path)
    notifications = []
    guard = DiskGuard(
        settings,
        disk_usage=lambda _: Usage(1000, int(next(ratios) * 1000), 0),
        notifier=notifications.append,
    )
    states = [guard.check() for _ in range(6)]
    assert states == ["normal", "warn", "warn", "critical", "critical", "normal"]
    assert len(notifications) == 3
    assert guard.refusals_current == 0


def test_critical_disk_refusals_do_not_write_sqlite_jsonl_or_trace(tmp_path):
    settings = settings_for(
        tmp_path,
        APP_MODE="telegram",
        TG_BOT_TOKEN="test-token",
        TG_ADMIN_IDS="1",
    )
    log = RequestLog(settings)
    guard = DiskGuard(settings)
    guard.state = "critical"
    guard.ratio = 0.95

    class Pipeline:
        request_log = log
        disk_guard = guard
        calls = []

        def query(self, *args, **kwargs):
            raise AssertionError("paid pipeline must not run")

    pipeline = Pipeline()
    service = TelegramBotService(settings, pipeline)
    first = service._process_incoming(IncomingMessage(1, 1, "user", "question"))
    second = service._process_incoming(IncomingMessage(1, 1, "user", "question2"))
    assert first["error_code"] == second["error_code"] == "TRAG-402"
    assert guard.refusals_current == 2
    with sqlite3.connect(log.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM requests").fetchone()[0] == 0
    assert not settings.resolve_path("PIPELINE_LOG_FILE").exists()
    assert not settings.resolve_path("TRACE_FILE").exists()


def test_console_pipeline_disk_refusal_skips_operation(tmp_path):
    settings = settings_for(tmp_path)
    guard = DiskGuard(settings)
    guard.state = "critical"
    pipeline = RAGPipeline.__new__(RAGPipeline)
    pipeline.disk_guard = guard
    pipeline.request_log = None
    context = RequestContext(request_no=1, session_id="console:test")
    result = pipeline._execute(
        context,
        "question",
        lambda: (_ for _ in ()).throw(AssertionError("operation must not run")),
    )
    assert result["error_code"] == "TRAG-402"
    assert result["request_log_finalized"] is False


def prepare_backup_data(tmp_path):
    settings = settings_for(tmp_path)
    log = RequestLog(settings)
    context = RequestContext(request_no=1, session_id="test")
    log.create_request(context, "question")
    IndexRegistry(settings.resolve_path("INDEX_REGISTRY_DB"))
    RAGCache(
        db_path=str(settings.resolve_path("CACHE_DIR") / "cache__idx.db"),
        settings=settings,
        index_version="idx",
    )
    chroma = settings.chroma_dir()
    chroma.mkdir(parents=True, exist_ok=True)
    (chroma / "data.bin").write_bytes(b"chroma-test-data")
    return settings


def test_backup_creates_consistent_sqlite_and_chroma_copy(tmp_path):
    settings = prepare_backup_data(tmp_path)
    guard = DiskGuard(settings, disk_usage=lambda _: Usage(1000000, 100000, 900000))
    manager = BackupManager(settings, disk_guard=guard)
    assert manager.create_backup(quiesced=False)["created"] is False
    result = manager.create_backup(quiesced=True)
    assert result["created"] is True
    destination = Path(result["path"])
    assert (destination / "requests.db").exists()
    assert (destination / "index_registry.sqlite").exists()
    assert (destination / "cache" / "cache__idx.db").exists()
    assert (destination / "chroma_db" / "data.bin").read_bytes() == b"chroma-test-data"
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["rpo_hours"] == 24
    with sqlite3.connect(destination / "requests.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM requests").fetchone()[0] == 1


def test_backup_is_skipped_when_disk_space_is_insufficient(tmp_path):
    settings = prepare_backup_data(tmp_path)
    guard = DiskGuard(settings, disk_usage=lambda _: Usage(1000, 950, 50))
    guard.state = "critical"
    notifications = []
    manager = BackupManager(settings, disk_guard=guard, notifier=notifications.append)
    result = manager.create_backup(quiesced=True)
    assert result["created"] is False
    assert not (settings.data_dir() / "backups").exists()
    assert notifications


def test_daily_retention_keeps_seven_and_monthly_forever(tmp_path):
    root = tmp_path / "backups"
    for index in range(9):
        (root / f"daily-2026-12-{index + 1:02d}-000000").mkdir(parents=True)
    (root / "monthly-2026-11-01-000000").mkdir()
    BackupManager.prune_daily(root)
    daily = sorted(path.name for path in root.iterdir() if path.name.startswith("daily-"))
    assert len(daily) == 7
    assert daily[0].startswith("daily-2026-12-03")
    assert (root / "monthly-2026-11-01-000000").exists()


def test_pipeline_jsonl_rotates_to_gzip_without_deleting_history(tmp_path):
    settings = settings_for(tmp_path, PIPELINE_LOG_MAX_BYTES=200)
    pipeline = RAGPipeline.__new__(RAGPipeline)
    pipeline.settings = settings
    pipeline.kb_version = "kb"
    pipeline.index_version = "idx"
    context = RequestContext(request_no=1, session_id="test")
    result = {"query": "question", "status": "ok", "normalized": None}
    pipeline._write_pipeline_log(context, result)
    context2 = RequestContext(request_no=2, session_id="test")
    pipeline._write_pipeline_log(context2, result)

    path = settings.resolve_path("PIPELINE_LOG_FILE")
    rotated = list(path.parent.glob("pipeline-*.jsonl.gz"))
    assert len(rotated) == 1
    assert path.exists()
    with gzip.open(rotated[0], "rt", encoding="utf-8") as file:
        old = json.loads(file.readline())
    assert old["request_uuid"] == context.request_uuid
    assert json.loads(path.read_text(encoding="utf-8"))["request_uuid"] == context2.request_uuid
