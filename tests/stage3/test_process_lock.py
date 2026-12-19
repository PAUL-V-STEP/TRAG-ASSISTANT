from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from assistant_api.process_lock import DataDirectoryLocked, ProcessLock


def test_second_process_lock_is_rejected_with_diagnostic(tmp_path):
    first = ProcessLock(tmp_path, "console").acquire()
    try:
        with pytest.raises(DataDirectoryLocked) as caught:
            ProcessLock(tmp_path, "batch").acquire()
        message = str(caught.value)
        assert "console" in message
        assert str(os.getpid()) in message
        assert "запущен" in message
    finally:
        first.release()
    second = ProcessLock(tmp_path, "batch").acquire()
    second.release()


def test_lock_survives_stale_file_but_not_live_process(tmp_path):
    path = tmp_path / "trag.run.lock"
    path.write_text('{"pid": 999999, "mode": "old"}', encoding="utf-8")
    lock = ProcessLock(tmp_path, "eval").acquire()
    lock.release()
    assert path.exists()


def test_forced_process_termination_releases_lock_without_cleanup(tmp_path):
    root = Path(__file__).resolve().parents[2]
    code = (
        "import sys,time; "
        f"sys.path.insert(0, {str(root)!r}); "
        "from assistant_api.process_lock import ProcessLock; "
        f"lock=ProcessLock({str(tmp_path)!r}, 'console').acquire(); "
        "print('ready', flush=True); time.sleep(30)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        line = process.stdout.readline().strip()
        assert line == "ready", process.stderr.read()
        with pytest.raises(DataDirectoryLocked):
            ProcessLock(tmp_path, "batch").acquire()
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                check=True,
                capture_output=True,
            )
        else:
            process.kill()
        process.wait(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
    recovered = ProcessLock(tmp_path, "batch").acquire()
    recovered.release()
