from __future__ import annotations

import sqlite3
from collections import namedtuple
from pathlib import Path

import pytest

from assistant_api.backup import BackupManager
from assistant_api.cache import RAGCache
from assistant_api.context import RequestContext
from assistant_api.disk_guard import DiskGuard
from assistant_api.index_registry import IndexRegistry
from assistant_api.request_log import RequestLog
from assistant_api.restore import restore_backup
from assistant_api.settings import load_settings

Usage = namedtuple("Usage", "total used free")


def make_backup(tmp_path):
    settings = load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path / "source")})
    log = RequestLog(settings)
    context = RequestContext(request_no=1, session_id="test")
    log.create_request(context, "restore question")
    IndexRegistry(settings.resolve_path("INDEX_REGISTRY_DB"))
    RAGCache(
        db_path=str(settings.resolve_path("CACHE_DIR") / "cache__idx.db"),
        settings=settings,
        index_version="idx",
    )
    chroma = settings.chroma_dir()
    chroma.mkdir(parents=True, exist_ok=True)
    (chroma / "data.bin").write_bytes(b"chroma")
    guard = DiskGuard(settings, disk_usage=lambda _: Usage(1000000, 100000, 900000))
    result = BackupManager(settings, disk_guard=guard).create_backup(quiesced=True)
    assert result["created"]
    return settings, Path(result["path"])


def test_backup_is_verified_and_restored_to_empty_directory(tmp_path):
    settings, backup = make_backup(tmp_path)
    target = tmp_path / "restored"
    verified = restore_backup(settings, backup, target, verify_only=True)
    assert verified["verified"] is True
    assert not target.exists()

    result = restore_backup(settings, backup, target)
    assert result["restored"] is True
    with sqlite3.connect(target / "logs" / "requests.db") as conn:
        assert conn.execute("SELECT query_raw FROM requests").fetchone()[0] == "restore question"
    assert (target / "data" / "chroma_db" / "data.bin").read_bytes() == b"chroma"
    with pytest.raises(FileExistsError):
        restore_backup(settings, backup, target)


def test_corrupt_sqlite_backup_is_rejected_before_copy(tmp_path):
    settings, backup = make_backup(tmp_path)
    (backup / "requests.db").write_bytes(b"not sqlite")
    target = tmp_path / "must-not-exist"
    with pytest.raises(sqlite3.DatabaseError):
        restore_backup(settings, backup, target)
    assert not target.exists()
