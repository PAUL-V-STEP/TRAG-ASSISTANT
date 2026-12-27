"""Атомарное резервное копирование SQLite/Chroma/JSONL/trace по ТЗ 11.4."""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import uuid as uuid_module
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable

from assistant_api.disk_guard import DiskGuard

logger = logging.getLogger(__name__)

_UUID_RE = re.compile(
    r"(?<![0-9a-f])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![0-9a-f])",
    re.IGNORECASE,
)
_SQLITE_SUFFIXES = {".db", ".sqlite", ".sqlite3"}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _identity(stat_result) -> dict[str, int]:
    return {"st_dev": int(stat_result.st_dev), "st_ino": int(stat_result.st_ino)}


def _same_identity(left: dict[str, int] | None, right) -> bool:
    return left is not None and left == _identity(right)


def _safe_relative(value: str | Path) -> Path:
    path = Path(value)
    pure = PurePosixPath(path.as_posix())
    if path.is_absolute() or path.drive or pure.is_absolute() or not pure.parts or ".." in pure.parts or "." in pure.parts:
        raise ValueError(f"Небезопасный относительный путь в manifest.json: {value}")
    return Path(*pure.parts)


def verify_backup_manifest(backup: str | Path) -> dict:
    """Проверяет состав, размеры и SHA-256 всех payload-файлов копии."""
    source = Path(backup)
    manifest_path = source / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("manifest.json отсутствует")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        raise ValueError("manifest.json не содержит хешируемый список files")

    expected: dict[str, dict] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Элемент files manifest.json должен быть объектом")
        relative = _safe_relative(entry["path"])
        key = relative.as_posix()
        if key in expected:
            raise ValueError(f"Повтор пути в manifest.json: {key}")
        size = entry.get("size")
        sha256 = entry.get("sha256")
        if not isinstance(size, int) or size < 0 or not isinstance(sha256, str) or len(sha256) != 64:
            raise ValueError(f"Некорректные size/sha256 для {key}")
        expected[key] = entry

    actual = {
        path.relative_to(source).as_posix(): path
        for path in source.rglob("*")
        if path.is_file() and path != manifest_path
    }
    if set(actual) != set(expected):
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        raise ValueError(f"Состав backup не совпадает с manifest.json: missing={missing}, extra={extra}")
    for key, entry in expected.items():
        path = actual[key]
        if path.stat().st_size != entry["size"] or _file_sha256(path) != entry["sha256"]:
            raise ValueError(f"Несовпадение размера/SHA-256: {key}")
    return manifest


class _RotationChanged(RuntimeError):
    pass


class _BackupInconsistent(RuntimeError):
    def __init__(self, details: dict) -> None:
        super().__init__("JSONL не согласован со снимком requests")
        self.details = details


class BackupManager:
    def __init__(self, settings, *, disk_guard: DiskGuard | None = None, notifier: Callable[[str], None] | None = None) -> None:
        self.settings = settings
        self.disk_guard = disk_guard or DiskGuard(settings)
        self.notifier = notifier

    def _output_relative(self, setting_name: str, fallback: str) -> Path:
        raw = Path(self.settings.values[setting_name])
        try:
            return _safe_relative(raw)
        except ValueError:
            return Path(fallback)

    def _rotated_paths(self, pipeline: Path) -> list[Path]:
        if not pipeline.parent.exists():
            return []
        return sorted(pipeline.parent.glob(f"{pipeline.stem}-*.jsonl.gz"), key=lambda path: path.name)

    def _trace_paths(self) -> list[Path]:
        configured = self.settings.resolve_path("TRACE_FILE")
        if configured.is_dir():
            return sorted((path for path in configured.rglob("*") if path.is_file()), key=lambda path: str(path))
        paths = []
        for path in (configured, configured.with_suffix(".md")):
            if path.is_file():
                paths.append(path)
        return paths

    def _previous_manifest(self, root: Path) -> tuple[Path, dict] | None:
        if not root.exists():
            return None
        candidates = []
        for directory in root.iterdir():
            if not directory.is_dir() or directory.name.startswith(".tmp_"):
                continue
            if not (directory.name.startswith("daily-") or directory.name.startswith("monthly-")):
                continue
            manifest_path = directory / "manifest.json"
            if not manifest_path.is_file():
                continue
            try:
                manifest = verify_backup_manifest(directory)
                created = datetime.fromisoformat(manifest["created_utc"])
                candidates.append((created, directory, manifest))
            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
                continue
        if not candidates:
            return None
        _, directory, manifest = max(candidates, key=lambda item: item[0])
        return directory, manifest

    def _files_to_copy(self) -> list[Path]:
        """Источники для консервативной оценки места (включая WAL, JSONL и trace)."""
        files: list[Path] = []
        for path in (
            self.settings.resolve_path("REQUEST_LOG_DB"),
            self.settings.resolve_path("INDEX_REGISTRY_DB"),
        ):
            if path.is_file():
                files.append(path)
                wal = Path(str(path) + "-wal")
                if wal.is_file():
                    files.append(wal)
        cache_dir = self.settings.resolve_path("CACHE_DIR")
        if cache_dir.exists():
            for path in cache_dir.iterdir():
                if (
                    path.is_file()
                    and path.name.startswith(self.settings.CACHE_INDEX_PREFIX)
                    and path.suffix in _SQLITE_SUFFIXES
                ):
                    files.append(path)
                    wal = Path(str(path) + "-wal")
                    if wal.is_file():
                        files.append(wal)
        chroma = self.settings.chroma_dir()
        if chroma.exists():
            files.extend(path for path in chroma.rglob("*") if path.is_file())

        root = self.settings.data_dir() / "backups"
        previous = self._previous_manifest(root)
        old_rotated = set()
        if previous:
            old_rotated = {
                item.get("source_name")
                for item in previous[1].get("rotated_parts", [])
                if isinstance(item, dict)
            }
        pipeline = self.settings.resolve_path("PIPELINE_LOG_FILE")
        if pipeline.is_file():
            files.append(pipeline)
        files.extend(path for path in self._rotated_paths(pipeline) if path.name not in old_rotated)
        files.extend(self._trace_paths())
        unique = []
        seen = set()
        for path in files:
            key = os.path.normcase(str(path.absolute()))
            if key not in seen:
                seen.add(key)
                unique.append(path)
        return unique

    def expected_bytes(self) -> int:
        total = 0
        for path in self._files_to_copy():
            try:
                total += path.stat().st_size
            except FileNotFoundError:
                # WAL может исчезнуть при checkpoint между обходом и stat().
                continue
        return total

    def create_backup(self, *, quiesced: bool = False, now: datetime | None = None) -> dict:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        if not quiesced:
            return self._failed("Для согласованной копии Chroma остановите запись/службу и получите ProcessLock")
        self.disk_guard.check()
        expected = self.expected_bytes()
        allowed, reason = self.disk_guard.backup_allowed(expected)
        if not allowed:
            return self._failed(reason)
        self._record_stale_if_needed(current)

        from zoneinfo import ZoneInfo

        local_date = current.astimezone(ZoneInfo(self.settings.DISPLAY_TZ)).date()
        kind = "monthly" if local_date.day == 1 else "daily"
        timestamp = local_date.isoformat() + "-" + current.strftime("%H%M%S")
        root = self.settings.data_dir() / "backups"
        root.mkdir(parents=True, exist_ok=True)
        self._remove_incomplete(root)
        previous = self._previous_manifest(root)
        destination = root / f"{kind}-{timestamp}"
        if destination.exists():
            destination = destination.with_name(destination.name + "-" + current.strftime("%f"))

        for attempt in range(1, 4):
            temporary = root / f".tmp_{local_date.isoformat()}_{uuid_module.uuid4().hex}"
            temporary.mkdir(parents=True, exist_ok=False)
            try:
                manifest = self._assemble(temporary, current, expected, kind, previous)
                self._write_and_verify_manifest(temporary, manifest)
                temporary.rename(destination)
                self.prune_daily(root)
                self._record_backup_recovered(current)
                return {
                    "created": True,
                    "path": str(destination),
                    "bytes": expected,
                    "actual_bytes": sum(item["size"] for item in manifest["files"]),
                    "kind": kind,
                    "attempt": attempt,
                }
            except _RotationChanged:
                shutil.rmtree(temporary, ignore_errors=True)
                if attempt < 3:
                    continue
                return self._failed("Backup не создан: JSONL ротируется после 3 попыток", incident_kind=None)
            except _BackupInconsistent as exc:
                shutil.rmtree(temporary, ignore_errors=True)
                self._record_live_incident("backup_inconsistent", exc.details, notified=True)
                self._notify("Backup inconsistent: " + json.dumps(exc.details, ensure_ascii=False))
                return self._failed("Backup не создан: несогласованность JSONL и requests", incident_kind=None)
            except Exception as exc:
                logger.exception("Backup не удался")
                shutil.rmtree(temporary, ignore_errors=True)
                return self._failed(f"Backup не создан: {type(exc).__name__}", incident_kind=None)
        raise AssertionError("unreachable")

    def _assemble(
        self,
        temporary: Path,
        current: datetime,
        expected: int,
        kind: str,
        previous: tuple[Path, dict] | None,
    ) -> dict:
        pipeline = self.settings.resolve_path("PIPELINE_LOG_FILE")
        pipeline_output = self._output_relative("PIPELINE_LOG_FILE", "pipeline.jsonl")
        source = pipeline.open("rb") if pipeline.exists() else None
        try:
            if source is not None:
                descriptor_stat = os.fstat(source.fileno())
                cutoff_size = int(descriptor_stat.st_size)
                source_identity = _identity(descriptor_stat)
            else:
                cutoff_size = 0
                source_identity = None
            rotated_snapshot = self._rotated_paths(pipeline)
            rotated_names = [path.name for path in rotated_snapshot]
            cutoff_utc = datetime.now(timezone.utc).isoformat()

            # Отсечка и список ротаций зафиксированы до любого SQLite snapshot.
            self._backup_sqlite(self.settings.resolve_path("REQUEST_LOG_DB"), temporary / "requests.db")
            self._backup_sqlite(self.settings.resolve_path("INDEX_REGISTRY_DB"), temporary / "index_registry.sqlite")
            norms_db = self.settings.data_dir() / "data" / "norms.db"
            if norms_db.exists():
                self._backup_sqlite(norms_db, temporary / "norms.db")
            cache_dir = self.settings.resolve_path("CACHE_DIR")
            cache_out = temporary / "cache"
            cache_out.mkdir(exist_ok=True)
            if cache_dir.exists():
                for path in cache_dir.iterdir():
                    if (
                        path.is_file()
                        and path.name.startswith(self.settings.CACHE_INDEX_PREFIX)
                        and path.suffix in _SQLITE_SUFFIXES
                    ):
                        self._backup_sqlite(path, cache_out / path.name)
            sqlite_snapshot_utc = datetime.now(timezone.utc).isoformat()

            chroma = self.settings.chroma_dir()
            if chroma.exists():
                shutil.copytree(chroma, temporary / "chroma_db")

            current_bytes = b""
            if source is not None:
                current_bytes = source.read(cutoff_size)
                if len(current_bytes) != cutoff_size:
                    raise OSError("Прочитано меньше N байт текущего pipeline.jsonl")
                last_newline = current_bytes.rfind(b"\n")
                current_bytes = current_bytes[: last_newline + 1] if last_newline >= 0 else b""
            current_path = temporary / pipeline_output
            current_path.parent.mkdir(parents=True, exist_ok=True)
            if source is not None:
                current_path.write_bytes(current_bytes)

            known_damage = self._known_damage_keys(temporary / "requests.db", previous)
            invalid: dict[str, list[dict]] = {}
            journal_records: list[dict] = []
            if source is not None:
                self._scan_jsonl(
                    current_bytes,
                    pipeline_output.as_posix(),
                    source_identity,
                    invalid,
                    journal_records,
                )

            previous_parts = {}
            if previous:
                previous_parts = {
                    item.get("source_name"): item
                    for item in previous[1].get("rotated_parts", [])
                    if isinstance(item, dict) and item.get("source_name")
                }
            rotated_entries = []
            for rotated in rotated_snapshot:
                entry = self._copy_rotated_part(
                    rotated,
                    temporary / pipeline_output.parent / rotated.name,
                    pipeline_output.parent / rotated.name,
                    previous,
                    previous_parts.get(rotated.name),
                    invalid,
                    journal_records,
                )
                rotated_entries.append(entry)

            requests = self._request_rows(temporary / "requests.db")
            self._check_journal_consistency(journal_records, requests)
            self._record_new_damage(invalid, known_damage, temporary / "requests.db", current)
            trace_entries = self._copy_trace_files(temporary, requests)

            # Проверка после копирования: текущий файл и весь список ротаций неизменны.
            try:
                current_stat = pipeline.stat()
            except FileNotFoundError:
                current_stat = None
            if source is None:
                if current_stat is not None:
                    raise _RotationChanged()
            elif current_stat is None or not _same_identity(source_identity, current_stat):
                raise _RotationChanged()
            if [path.name for path in self._rotated_paths(pipeline)] != rotated_names:
                raise _RotationChanged()

            # Снимки не должны зависеть от WAL/SHM, появившихся при чтении/записи incidents.
            self._checkpoint_copied_sqlite(temporary)

            manifest = {
                "created_utc": current.isoformat(),
                "kind": kind,
                "status": "success",
                "expected_bytes": expected,
                "pipeline_jsonl": {
                    "path": pipeline_output.as_posix() if source is not None else None,
                    "N": cutoff_size,
                    "copied_bytes": len(current_bytes),
                    "source_identity": source_identity,
                    "cutoff_utc": cutoff_utc,
                },
                "sqlite_snapshot_utc": sqlite_snapshot_utc,
                "rotated_parts": rotated_entries,
                "trace_files": trace_entries,
                "invalid_lines": [
                    {"damage_key": key, "locations": invalid[key]} for key in sorted(invalid)
                ],
                "rpo_hours": 24,
                "rto_hours": 2,
                "same_vps": True,
            }
            manifest["files"] = self._manifest_files(temporary)
            return manifest
        finally:
            if source is not None:
                source.close()

    def _copy_rotated_part(
        self,
        source: Path,
        destination: Path,
        relative: Path,
        previous: tuple[Path, dict] | None,
        previous_entry: dict | None,
        invalid: dict[str, list[dict]],
        journal_records: list[dict],
    ) -> dict:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with source.open("rb") as source_file:
            source_identity = _identity(os.fstat(source_file.fileno()))
            reused = False
            if previous and previous_entry:
                old_path = previous[0] / _safe_relative(previous_entry["path"])
                if (
                    old_path.is_file()
                    and old_path.stat().st_size == previous_entry.get("size")
                    and _file_sha256(old_path) == previous_entry.get("sha256")
                ):
                    try:
                        os.link(old_path, destination)
                    except OSError:
                        shutil.copyfile(old_path, destination)
                    with gzip.open(old_path, "rb") as compressed:
                        uncompressed = compressed.read()
                    reused = True
            if not reused:
                with gzip.GzipFile(fileobj=source_file, mode="rb") as compressed:
                    uncompressed = compressed.read()
                source_file.seek(0)
                with destination.open("wb") as target:
                    shutil.copyfileobj(source_file, target)
        self._scan_jsonl(
            uncompressed,
            relative.as_posix(),
            source_identity,
            invalid,
            journal_records,
        )
        return {
            "source_name": source.name,
            "path": relative.as_posix(),
            "source_identity": source_identity,
            "size": destination.stat().st_size,
            "sha256": _file_sha256(destination),
            "reused": reused,
        }

    @staticmethod
    def _scan_jsonl(
        content: bytes,
        copied_file: str,
        source_identity: dict[str, int] | None,
        invalid: dict[str, list[dict]],
        journal_records: list[dict],
    ) -> None:
        offset = 0
        while offset < len(content):
            newline = content.find(b"\n", offset)
            if newline < 0:
                line = content[offset:]
                next_offset = len(content)
            else:
                line = content[offset:newline]
                next_offset = newline + 1
            length = len(line)
            try:
                record = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                damage_key = _sha256(line)
                invalid.setdefault(damage_key, []).append(
                    {
                        "file": copied_file,
                        "source_identity": source_identity,
                        "offset": offset,
                        "length": length,
                    }
                )
            else:
                if isinstance(record, dict):
                    journal_records.append(record)
            offset = next_offset

    @staticmethod
    def _request_rows(snapshot: Path) -> dict[str, str]:
        if not snapshot.exists():
            return {}
        connection = sqlite3.connect(f"file:{snapshot.as_posix()}?mode=ro", uri=True)
        try:
            return {
                str(row[0]): str(row[1])
                for row in connection.execute("SELECT request_uuid, status FROM requests")
            }
        finally:
            connection.close()

    @staticmethod
    def _check_journal_consistency(records: Iterable[dict], requests: dict[str, str]) -> None:
        problems = []
        for record in records:
            request_uuid = record.get("request_uuid")
            if not request_uuid or request_uuid in requests:
                continue
            allowed = (
                record.get("event") == "request_log_create_failed"
                and record.get("no_request_row") is True
                and record.get("error_code") == "TRAG-401"
                and record.get("request_log_id") is None
            )
            if not allowed:
                problems.append({"request_uuid": str(request_uuid), "event": str(record.get("event"))})
        if problems:
            unique = sorted({(item["request_uuid"], item["event"]) for item in problems})
            raise _BackupInconsistent(
                {
                    "items": [{"request_uuid": request_uuid, "event": event} for request_uuid, event in unique],
                    "request_uuids": sorted({item[0] for item in unique}),
                    "events": sorted({item[1] for item in unique}),
                }
            )

    @staticmethod
    def _known_damage_keys(snapshot: Path, previous: tuple[Path, dict] | None) -> set[str]:
        known = set()
        if snapshot.exists():
            connection = sqlite3.connect(f"file:{snapshot.as_posix()}?mode=ro", uri=True)
            try:
                rows = connection.execute(
                    "SELECT details_json FROM incidents WHERE kind='jsonl_damaged'"
                ).fetchall()
            finally:
                connection.close()
            for (payload,) in rows:
                try:
                    details = json.loads(payload)
                except (TypeError, json.JSONDecodeError):
                    continue
                if isinstance(details, dict) and details.get("damage_key"):
                    known.add(str(details["damage_key"]))
        if previous:
            for group in previous[1].get("invalid_lines", []):
                if isinstance(group, dict) and group.get("damage_key"):
                    known.add(str(group["damage_key"]))
        return known

    def _record_new_damage(
        self,
        invalid: dict[str, list[dict]],
        known: set[str],
        snapshot: Path,
        current: datetime,
    ) -> None:
        for damage_key in sorted(set(invalid) - known):
            details = {"damage_key": damage_key, "locations": invalid[damage_key]}
            self._insert_incident(snapshot, "jsonl_damaged", details, current, notified=True)
            live = self.settings.resolve_path("REQUEST_LOG_DB")
            if live.exists():
                self._insert_incident(live, "jsonl_damaged", details, current, notified=True)
            self._notify("Обнаружено повреждение JSONL: " + json.dumps(details, ensure_ascii=False))

    def _trace_output_relative(self, source: Path) -> Path:
        configured = self.settings.resolve_path("TRACE_FILE")
        if configured.is_dir():
            try:
                return self._output_relative("TRACE_FILE", "trace") / source.relative_to(configured)
            except ValueError:
                pass
        raw = Path(self.settings.values["TRACE_FILE"])
        if source == configured.with_suffix(".md"):
            raw = raw.with_suffix(".md")
        try:
            return _safe_relative(raw)
        except ValueError:
            return Path("trace") / source.name

    def _copy_trace_files(self, temporary: Path, requests: dict[str, str]) -> list[dict]:
        copied = []
        for source in self._trace_paths():
            relative = self._trace_output_relative(source)
            destination = temporary / relative
            for attempt in range(1, 4):
                original = source.read_bytes()
                filtered = self._filter_trace(original, source, requests)
                if filtered is None:
                    break
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(filtered)
                copied_size = destination.stat().st_size
                copied_hash = _file_sha256(destination)
                if copied_size != len(filtered) or copied_hash != _sha256(filtered):
                    if attempt < 3:
                        continue
                    raise OSError(f"Trace не прошёл проверку после 3 попыток: {source.name}")
                # Источник должен остаться тем же за время фильтрации и копирования.
                if _file_sha256(source) != _sha256(original):
                    if attempt < 3:
                        continue
                    raise OSError(f"Trace изменился после 3 попыток: {source.name}")
                copied.append(
                    {
                        "source_name": source.name,
                        "path": relative.as_posix(),
                        "size": copied_size,
                        "sha256": copied_hash,
                    }
                )
                break
            else:
                raise OSError(f"Trace не скопирован после 3 попыток: {source.name}")
        return copied

    @staticmethod
    def _filter_trace(content: bytes, source: Path, requests: dict[str, str]) -> bytes | None:
        completed = {request_uuid for request_uuid, status in requests.items() if status != "in_progress"}
        if source.suffix == ".jsonl":
            kept = []
            for line in content.splitlines(keepends=True):
                if not line.strip():
                    continue
                record = json.loads(line.decode("utf-8"))
                request_uuid = record.get("request_uuid") if isinstance(record, dict) else None
                if request_uuid in completed:
                    kept.append(line)
            return b"".join(kept) if kept else None
        if source.suffix == ".md":
            blocks = re.split(rb"(?:\r?\n){2,}", content)
            kept = []
            for block in blocks:
                match = _UUID_RE.search(block.decode("utf-8", errors="replace"))
                if match and match.group(0) in completed:
                    kept.append(block)
            return b"\n\n".join(kept) + (b"\n\n" if kept else b"") if kept else None

        name_match = _UUID_RE.search(source.name)
        content_matches = set(_UUID_RE.findall(content.decode("utf-8", errors="replace")))
        candidates = ({name_match.group(0)} if name_match else set()) | content_matches
        if not candidates or not candidates <= completed:
            return None
        return content

    @staticmethod
    def _manifest_files(temporary: Path) -> list[dict]:
        result = []
        for path in sorted(temporary.rglob("*"), key=lambda item: item.as_posix()):
            if path.is_file():
                result.append(
                    {
                        "path": path.relative_to(temporary).as_posix(),
                        "size": path.stat().st_size,
                        "sha256": _file_sha256(path),
                    }
                )
        return result

    @staticmethod
    def _write_and_verify_manifest(temporary: Path, manifest: dict) -> None:
        manifest_path = temporary / "manifest.json"
        with manifest_path.open("x", encoding="utf-8") as file:
            json.dump(manifest, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        verify_backup_manifest(temporary)

    @staticmethod
    def _remove_incomplete(root: Path) -> None:
        for path in root.iterdir():
            if path.is_dir() and path.name.startswith(".tmp_"):
                shutil.rmtree(path)

    @staticmethod
    def _backup_sqlite(source_path: Path, destination: Path) -> None:
        if not source_path.exists():
            return
        destination.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(f"file:{source_path.as_posix()}?mode=ro", uri=True, timeout=5)
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()

    @staticmethod
    def prune_daily(root: Path) -> None:
        if not root.exists():
            return
        daily = sorted(
            (path for path in root.iterdir() if path.is_dir() and path.name.startswith("daily-")),
            key=lambda path: path.name,
        )
        for old in daily[:-7]:
            shutil.rmtree(old)

    @staticmethod
    def _checkpoint_copied_sqlite(temporary: Path) -> None:
        for path in list(temporary.rglob("*")):
            if not path.is_file() or path.suffix not in _SQLITE_SUFFIXES:
                continue
            connection = sqlite3.connect(path)
            try:
                connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                connection.execute("PRAGMA journal_mode=DELETE")
            finally:
                connection.close()
        for path in list(temporary.rglob("*")):
            if path.is_file() and (path.name.endswith("-wal") or path.name.endswith("-shm")):
                path.unlink()

    @staticmethod
    def _insert_incident(database: Path, kind: str, details: dict, now: datetime, *, notified: bool) -> None:
        connection = sqlite3.connect(database, timeout=5)
        try:
            with connection:
                connection.execute(
                    "INSERT INTO incidents (ts_utc, kind, request_uuid, details_json, notified) "
                    "VALUES (?, ?, NULL, ?, ?)",
                    (now.isoformat(), kind, json.dumps(details, ensure_ascii=False), int(notified)),
                )
        finally:
            connection.close()

    def _record_live_incident(self, kind: str, details: dict, *, notified: bool) -> bool:
        path = self.settings.resolve_path("REQUEST_LOG_DB")
        if not path.exists():
            return False
        try:
            self._insert_incident(path, kind, details, datetime.now(timezone.utc), notified=notified)
            return True
        except (OSError, sqlite3.Error):
            logger.exception("Не удалось записать incident %s", kind)
            return False

    def _record_stale_if_needed(self, current: datetime) -> None:
        previous = self._previous_manifest(self.settings.data_dir() / "backups")
        if not previous:
            return
        try:
            created = datetime.fromisoformat(previous[1]["created_utc"])
        except (KeyError, TypeError, ValueError):
            return
        if current - created > timedelta(hours=24):
            self._record_backup_stale(current, "Последняя успешная копия старше 24 часов")

    def _record_backup_recovered(self, current: datetime) -> None:
        path = self.settings.resolve_path("REQUEST_LOG_DB")
        if not path.exists():
            return
        try:
            connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
            try:
                row = connection.execute(
                    "SELECT details_json FROM incidents WHERE kind='backup_stale' ORDER BY id DESC LIMIT 1"
                ).fetchone()
            finally:
                connection.close()
            if not row:
                return
            details = json.loads(row[0])
            if details.get("state") != "stale":
                return
            self._record_live_incident(
                "backup_stale",
                {"state": "resolved", "reason": "Успешный backup завершил stale-состояние"},
                notified=False,
            )
        except (sqlite3.Error, TypeError, json.JSONDecodeError):
            logger.exception("Не удалось закрыть состояние backup_stale")

    def _record_backup_stale(self, current: datetime, reason: str) -> None:
        path = self.settings.resolve_path("REQUEST_LOG_DB")
        if not path.exists():
            self._notify("backup_stale: " + reason)
            return
        try:
            connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
            try:
                row = connection.execute(
                    "SELECT ts_utc, details_json FROM incidents WHERE kind='backup_stale' ORDER BY id DESC LIMIT 1"
                ).fetchone()
            finally:
                connection.close()
            if row:
                try:
                    last_time = datetime.fromisoformat(row[0])
                    details = json.loads(row[1])
                except (TypeError, ValueError, json.JSONDecodeError):
                    last_time = None
                    details = {}
                if (
                    last_time is not None
                    and details.get("state") == "stale"
                    and current - last_time <= timedelta(hours=24)
                ):
                    return
        except sqlite3.Error:
            logger.exception("Не удалось проверить backup_stale")
        inserted = self._record_live_incident(
            "backup_stale", {"state": "stale", "reason": reason}, notified=True
        )
        if inserted:
            self._notify("backup_stale: " + reason)

    def _notify(self, message: str) -> None:
        if self.notifier:
            try:
                self.notifier(message)
            except Exception:
                logger.exception("Не удалось уведомить администратора")

    def _failed(self, reason: str, *, incident_kind: str | None = "backup_skipped") -> dict:
        logger.warning("%s", reason)
        if incident_kind:
            self._record_live_incident(incident_kind, {"reason": reason}, notified=True)
        self._notify(reason)
        self._record_backup_stale(datetime.now(timezone.utc), reason)
        return {"created": False, "reason": reason}
