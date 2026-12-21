from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
from collections import namedtuple
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import assistant_api.backup as backup_module
from assistant_api.backup import BackupManager, verify_backup_manifest
from assistant_api.cache import RAGCache
from assistant_api.context import RequestContext
from assistant_api.disk_guard import DiskGuard
from assistant_api.index_registry import IndexRegistry
from assistant_api.request_log import RequestLog
from assistant_api.settings import load_settings
from scripts.restore_backup import staged_restore

Usage = namedtuple("Usage", "total used free")


def make_settings(tmp_path, **overrides):
    return load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "PROXYAPI_API_KEY": "test-key",
            **overrides,
        }
    )


def make_request(log, number=1, status="ok"):
    context = RequestContext(request_no=number, session_id="backup-test")
    log.create_request(context, f"question {number}")
    if status != "in_progress":
        with sqlite3.connect(log.db_path) as connection:
            connection.execute(
                "UPDATE requests SET status=?, finalized_utc=? WHERE request_uuid=?",
                (status, datetime.now(timezone.utc).isoformat(), context.request_uuid),
            )
    return context.request_uuid


def prepare(tmp_path, **overrides):
    settings = make_settings(tmp_path, **overrides)
    log = RequestLog(settings)
    IndexRegistry(settings.resolve_path("INDEX_REGISTRY_DB"))
    RAGCache(
        db_path=str(settings.resolve_path("CACHE_DIR") / "cache__idx.db"),
        settings=settings,
        index_version="idx",
    )
    settings.chroma_dir().mkdir(parents=True, exist_ok=True)
    (settings.chroma_dir() / "data.bin").write_bytes(b"chroma")
    return settings, log


def manager_for(settings, notifications=None):
    return BackupManager(
        settings,
        disk_guard=DiskGuard(settings, disk_usage=lambda _: Usage(10**9, 10**8, 9 * 10**8)),
        notifier=notifications.append if notifications is not None else None,
    )


def write_pipeline(settings, records, *, tail=b""):
    path = settings.resolve_path("PIPELINE_LOG_FILE")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = b"".join(
        json.dumps(record, ensure_ascii=False).encode("utf-8") + b"\n" for record in records
    )
    path.write_bytes(payload + tail)
    return path


def test_cutoff_prefix_manifest_hashes_and_trace_filtering(tmp_path):
    settings, log = prepare(tmp_path)
    finished = make_request(log, 1, "ok")
    running = make_request(log, 2, "in_progress")
    partial = b'{"request_uuid":"unfinished"'
    pipeline = write_pipeline(
        settings,
        [{"request_uuid": finished, "event": "done"}, {"request_uuid": running}],
        tail=partial,
    )
    trace = settings.resolve_path("TRACE_FILE")
    trace.write_text(
        json.dumps({"request_uuid": finished, "block": "finished"}) + "\n"
        + json.dumps({"request_uuid": running, "block": "running"}) + "\n",
        encoding="utf-8",
    )
    trace.with_suffix(".md").write_text(
        f"ЗАПРОСА #{finished}\nfinished\n\nЗАПРОСА #{running}\nrunning\n\n",
        encoding="utf-8",
    )

    original = pipeline.read_bytes()
    result = manager_for(settings).create_backup(quiesced=True)
    assert result["created"], result
    backup = Path(result["path"])
    manifest = verify_backup_manifest(backup)
    copied = (backup / "logs" / "pipeline.jsonl").read_bytes()
    assert copied == original[:-len(partial)]
    assert pipeline.read_bytes() == original
    assert manifest["pipeline_jsonl"]["N"] == len(original)
    assert manifest["pipeline_jsonl"]["copied_bytes"] == len(copied)
    identity = pipeline.stat()
    assert manifest["pipeline_jsonl"]["source_identity"] == {
        "st_dev": identity.st_dev,
        "st_ino": identity.st_ino,
    }
    assert manifest["pipeline_jsonl"]["cutoff_utc"] <= manifest["sqlite_snapshot_utc"]
    assert not list((settings.data_dir() / "backups").glob(".tmp_*"))

    copied_trace = (backup / "logs" / "trace.jsonl").read_text(encoding="utf-8")
    assert finished in copied_trace
    assert running not in copied_trace
    copied_markdown = (backup / "logs" / "trace.md").read_text(encoding="utf-8")
    assert finished in copied_markdown
    assert running not in copied_markdown
    for entry in manifest["files"]:
        payload = (backup / entry["path"]).read_bytes()
        assert entry["size"] == len(payload)
        assert entry["sha256"] == hashlib.sha256(payload).hexdigest()


def test_invalid_lines_group_by_content_with_gzip_offsets_and_dedup(tmp_path):
    settings, log = prepare(tmp_path)
    request_uuid = make_request(log)
    damaged = b"{not-json"
    valid = json.dumps({"request_uuid": request_uuid}).encode() + b"\n"
    pipeline = settings.resolve_path("PIPELINE_LOG_FILE")
    pipeline.parent.mkdir(parents=True, exist_ok=True)
    pipeline.write_bytes(valid + damaged + b"\n" + damaged + b"\n")
    rotated = pipeline.with_name("pipeline-20261220T000000000000Z-deadbeef.jsonl.gz")
    with gzip.open(rotated, "wb") as file:
        file.write(valid + damaged + b"\n")

    first_notifications = []
    first = manager_for(settings, first_notifications).create_backup(quiesced=True)
    assert first["created"], first
    first_manifest = json.loads((Path(first["path"]) / "manifest.json").read_text(encoding="utf-8"))
    assert len(first_manifest["invalid_lines"]) == 1
    group = first_manifest["invalid_lines"][0]
    assert group["damage_key"] == hashlib.sha256(damaged).hexdigest()
    assert len(group["locations"]) == 3
    gzip_location = next(item for item in group["locations"] if item["file"].endswith(".gz"))
    assert gzip_location["offset"] == len(valid)
    assert gzip_location["length"] == len(damaged)
    assert set(gzip_location["source_identity"]) == {"st_dev", "st_ino"}
    assert len(first_notifications) == 1
    assert damaged not in first_notifications[0].encode()
    with sqlite3.connect(log.db_path) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM incidents WHERE kind='jsonl_damaged'"
        ).fetchone()[0] == 1

    second_notifications = []
    second = manager_for(settings, second_notifications).create_backup(quiesced=True)
    assert second["created"], second
    second_path = Path(second["path"])
    second_manifest = verify_backup_manifest(second_path)
    assert len(second_manifest["invalid_lines"]) == 1
    assert len(second_manifest["invalid_lines"][0]["locations"]) == 3
    assert second_manifest["rotated_parts"][0]["reused"] is True
    assert second_notifications == []
    with sqlite3.connect(log.db_path) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM incidents WHERE kind='jsonl_damaged'"
        ).fetchone()[0] == 1


def test_only_exact_request_log_create_failed_exception_is_allowed(tmp_path):
    settings, log = prepare(tmp_path)
    allowed_uuid = "00000000-0000-0000-0000-000000000001"
    write_pipeline(
        settings,
        [{
            "request_uuid": allowed_uuid,
            "event": "request_log_create_failed",
            "no_request_row": True,
            "error_code": "TRAG-401",
            "request_log_id": None,
        }],
    )
    result = manager_for(settings).create_backup(quiesced=True)
    assert result["created"], result


@pytest.mark.parametrize(
    "record",
    [
        {"event": "ordinary"},
        {"event": "other", "no_request_row": True, "error_code": "TRAG-401"},
        {"event": "request_log_create_failed", "no_request_row": True, "error_code": "WRONG"},
        {
            "event": "request_log_create_failed",
            "no_request_row": True,
            "error_code": "TRAG-401",
            "request_log_id": 12,
        },
    ],
)
def test_missing_request_row_other_than_exact_exception_fails(tmp_path, record):
    settings, log = prepare(tmp_path)
    request_uuid = "00000000-0000-0000-0000-000000000099"
    write_pipeline(settings, [{"request_uuid": request_uuid, **record}])
    notifications = []
    result = manager_for(settings, notifications).create_backup(quiesced=True)
    assert result["created"] is False
    assert not list((settings.data_dir() / "backups").glob("daily-*"))
    with sqlite3.connect(log.db_path) as connection:
        rows = connection.execute(
            "SELECT details_json FROM incidents WHERE kind='backup_inconsistent'"
        ).fetchall()
    assert len(rows) == 1
    details = json.loads(rows[0][0])
    assert details["request_uuids"] == [request_uuid]
    assert notifications


def test_rotation_restarts_whole_procedure_and_copies_each_line_once(tmp_path):
    settings, log = prepare(tmp_path)
    first_uuid = make_request(log, 1)
    second_uuid = make_request(log, 2)
    pipeline = write_pipeline(settings, [{"request_uuid": first_uuid, "sequence": 1}])
    manager = manager_for(settings)
    original_backup = manager._backup_sqlite
    rotated_once = False
    rotated = pipeline.with_name("pipeline-20261220T010203040506Z-deadbeef.jsonl.gz")

    def rotate_during_first_snapshot(source, destination):
        nonlocal rotated_once
        if not rotated_once and source == settings.resolve_path("REQUEST_LOG_DB"):
            rotated_once = True
            with gzip.open(rotated, "wb") as file:
                file.write(pipeline.read_bytes())
            write_pipeline(settings, [{"request_uuid": second_uuid, "sequence": 2}])
        return original_backup(source, destination)

    manager._backup_sqlite = rotate_during_first_snapshot
    result = manager.create_backup(quiesced=True)
    assert result["created"], result
    assert result["attempt"] == 2
    backup = Path(result["path"])
    current = [json.loads(line) for line in (backup / "logs" / "pipeline.jsonl").read_text().splitlines()]
    with gzip.open(backup / "logs" / rotated.name, "rt", encoding="utf-8") as file:
        old = [json.loads(line) for line in file if line.strip()]
    assert current == [{"request_uuid": second_uuid, "sequence": 2}]
    assert old == [{"request_uuid": first_uuid, "sequence": 1}]


def test_persistent_rotation_fails_after_three_attempts(tmp_path):
    settings, log = prepare(tmp_path)
    request_uuid = make_request(log)
    pipeline = write_pipeline(settings, [{"request_uuid": request_uuid}])
    manager = manager_for(settings)
    original_backup = manager._backup_sqlite
    calls = 0

    def rotate_every_snapshot(source, destination):
        nonlocal calls
        if source == settings.resolve_path("REQUEST_LOG_DB"):
            calls += 1
            rotated = pipeline.with_name(f"pipeline-retry-{calls}.jsonl.gz")
            with gzip.open(rotated, "wb") as file:
                file.write(b'{"service":true}\n')
        return original_backup(source, destination)

    manager._backup_sqlite = rotate_every_snapshot
    result = manager.create_backup(quiesced=True)
    assert result["created"] is False
    assert calls == 3
    assert not list((settings.data_dir() / "backups").glob("daily-*"))
    assert not list((settings.data_dir() / "backups").glob(".tmp_*"))


def test_free_space_estimate_includes_jsonl_rotated_and_trace(tmp_path):
    settings, log = prepare(tmp_path)
    request_uuid = make_request(log)
    pipeline = write_pipeline(settings, [{"request_uuid": request_uuid}])
    rotated = pipeline.with_name("pipeline-20261220T000000000000Z-deadbeef.jsonl.gz")
    with gzip.open(rotated, "wb") as file:
        file.write(b'{"service":true}\n')
    trace = settings.resolve_path("TRACE_FILE")
    trace.write_text(json.dumps({"request_uuid": request_uuid}) + "\n", encoding="utf-8")
    manager = manager_for(settings)
    estimate = manager.expected_bytes()
    assert estimate >= pipeline.stat().st_size + rotated.stat().st_size + trace.stat().st_size
    first = manager.create_backup(quiesced=True)
    assert first["created"]
    # Existing immutable rotated data is no longer counted as a new source file.
    second_estimate = manager.expected_bytes()
    assert second_estimate == estimate - rotated.stat().st_size


def test_manifest_tamper_is_rejected_before_staged_restore_creates_target(tmp_path):
    settings, log = prepare(tmp_path / "source")
    request_uuid = make_request(log)
    write_pipeline(settings, [{"request_uuid": request_uuid}])
    result = manager_for(settings).create_backup(quiesced=True)
    assert result["created"]
    backup = Path(result["path"])
    copied_pipeline = backup / "logs" / "pipeline.jsonl"
    original = copied_pipeline.read_bytes()
    target = tmp_path / "target"

    copied_pipeline.write_bytes(original + b'{"service":true}\n')
    with pytest.raises(ValueError):
        staged_restore(settings, backup, target)
    assert not target.exists()

    copied_pipeline.write_bytes(original)
    restored = staged_restore(settings, backup, target)
    assert restored["restored"] is True
    assert (target / "logs" / "pipeline.jsonl").read_bytes() == original
    assert not list(target.glob(".restore-staging-*"))


def test_stale_and_skip_incidents_are_recorded_and_throttled(tmp_path):
    settings, log = prepare(tmp_path)
    now = datetime.now(timezone.utc)
    first = manager_for(settings).create_backup(quiesced=True, now=now - timedelta(hours=25))
    assert first["created"]
    guard = DiskGuard(settings, disk_usage=lambda _: Usage(1000, 950, 50))
    guard.state = "critical"
    manager = BackupManager(settings, disk_guard=guard)
    assert manager.create_backup(quiesced=True, now=now)["created"] is False
    assert manager.create_backup(quiesced=True, now=now + timedelta(hours=1))["created"] is False
    with sqlite3.connect(log.db_path) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM incidents WHERE kind='backup_skipped'"
        ).fetchone()[0] == 2
        assert connection.execute(
            "SELECT COUNT(*) FROM incidents WHERE kind='backup_stale'"
        ).fetchone()[0] == 1


def test_trace_source_change_is_retried_and_rehashed(tmp_path, monkeypatch):
    settings, log = prepare(tmp_path)
    request_uuid = make_request(log)
    write_pipeline(settings, [{"request_uuid": request_uuid}])
    trace = settings.resolve_path("TRACE_FILE")
    first_record = json.dumps({"request_uuid": request_uuid, "sequence": 1}).encode() + b"\n"
    second_record = json.dumps({"request_uuid": request_uuid, "sequence": 2}).encode() + b"\n"
    trace.write_bytes(first_record)
    real_hash = backup_module._file_sha256
    source_checks = 0

    def changing_hash(path):
        nonlocal source_checks
        path = Path(path)
        if path == trace:
            source_checks += 1
            if source_checks == 1:
                trace.write_bytes(first_record + second_record)
        return real_hash(path)

    monkeypatch.setattr(backup_module, "_file_sha256", changing_hash)
    result = manager_for(settings).create_backup(quiesced=True)
    assert result["created"], result
    assert source_checks >= 2
    copied = Path(result["path"]) / "logs" / "trace.jsonl"
    assert copied.read_bytes() == first_record + second_record
    verify_backup_manifest(Path(result["path"]))


def test_post_write_hash_failure_never_publishes_final_directory(tmp_path, monkeypatch):
    settings, log = prepare(tmp_path)
    request_uuid = make_request(log)
    write_pipeline(settings, [{"request_uuid": request_uuid}])
    real_verify = backup_module.verify_backup_manifest
    checked = False

    def tamper_after_first_verify(backup):
        nonlocal checked
        manifest = real_verify(backup)
        if not checked:
            checked = True
            (Path(backup) / "logs" / "pipeline.jsonl").write_bytes(b"{}\n")
            real_verify(backup)
        return manifest

    monkeypatch.setattr(backup_module, "verify_backup_manifest", tamper_after_first_verify)
    result = manager_for(settings).create_backup(quiesced=True)
    assert result["created"] is False
    assert checked is True
    root = settings.data_dir() / "backups"
    assert not list(root.glob("daily-*"))
    assert not list(root.glob(".tmp_*"))
    with sqlite3.connect(log.db_path) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM incidents WHERE kind='backup_stale'"
        ).fetchone()[0] == 1


def test_successful_backup_resolves_stale_without_recovery_notification(tmp_path):
    settings, log = prepare(tmp_path)
    now = datetime.now(timezone.utc)
    request_uuid = make_request(log)
    write_pipeline(settings, [{"request_uuid": request_uuid}])
    first = manager_for(settings).create_backup(quiesced=True, now=now - timedelta(hours=25))
    assert first["created"]

    critical = DiskGuard(settings, disk_usage=lambda _: Usage(1000, 950, 50))
    critical.state = "critical"
    failed = BackupManager(settings, disk_guard=critical).create_backup(quiesced=True, now=now)
    assert not failed["created"]

    notifications = []
    recovered = manager_for(settings, notifications).create_backup(
        quiesced=True,
        now=now + timedelta(hours=1),
    )
    assert recovered["created"]
    assert notifications == []
    with sqlite3.connect(log.db_path) as connection:
        row = connection.execute(
            "SELECT details_json, notified FROM incidents WHERE kind='backup_stale' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert json.loads(row[0])["state"] == "resolved"
    assert row[1] == 0
