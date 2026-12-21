"""Команды ручной проверки и транзакционный журнал qa_base.yaml."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from assistant_api.kb import load_kb_text
from assistant_api.qa_layer.document import DocumentParts
from assistant_api.qa_layer.loader import load_qa_base, load_qa_tests
from assistant_api.qa_layer.review import review_hash, verified_sections_current, verified_state
from assistant_api.qa_layer.validator import QAValidator, validate_qa
from assistant_api.qa_layer.yaml_edit import update_record
from assistant_api.settings import PROJECT_ROOT


logger = logging.getLogger(__name__)

QA_ADOPT_REF_BASE = "fd1b6402c7712ad8ee7877dca8c504ad54bcd4dd"
QA_ADOPT_REF_BASE_SHA256 = "1323513cc94903eec44616cb6f1aea053bb268182cc5606f5b9e04304de0c79d"
REPEAT_REVIEW_IDS = {"qa014", "qa021", "qa043", "qa047"}
FACTS_SOURCE_ONLY_IDS = {
    "qa007", "qa008", "qa049", "qa050", "qa009", "qa010", "qa011", "qa020",
    "qa041", "qa042", "qa044", "qa045", "qa046",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _document(settings) -> DocumentParts:
    text, _, _ = load_kb_text(settings)
    return DocumentParts.parse(text)


def _reviewers(settings) -> set[str]:
    path = settings.resolve_path("QA_REVIEWERS_FILE")
    if not path or not path.exists():
        return set()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rows = data if isinstance(data, list) else data.get("reviewers") or []
    return {row.get("name") for row in rows if isinstance(row, dict) and row.get("name")}


def _require_reviewer(settings, name: str) -> None:
    if name not in _reviewers(settings):
        raise ValueError(f"проверяющий {name!r} отсутствует в reviewers.yaml")


def _journal_record(settings, **overrides) -> dict:
    fields = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "op_id": None,
        "phase": None,
        "recovered": None,
        "action": None,
        "qa_id": None,
        "by": None,
        "review_hash": None,
        "sections": None,
        "checklist": None,
        "checklist_source": None,
        "adopt_basis": None,
        "metadata_added": None,
        "invalid_reason": None,
        "similarity_key": None,
        "related_id": None,
        "score": None,
        "pair_sha256": None,
        "decision": None,
        "note": None,
        "kb_version": None,
        "sha_before": None,
        "sha_after": None,
    }
    fields.update(overrides)
    return fields


def _append_journal(settings, record: dict) -> None:
    path = settings.resolve_path("QA_REVIEW_LOG")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _pending_operations(settings) -> list[dict]:
    path = settings.resolve_path("QA_REVIEW_LOG")
    if not path or not path.exists():
        return []
    phases: dict[str, str] = {}
    records: dict[str, dict] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            op_id = row.get("op_id")
            if not op_id:
                continue
            records[op_id] = row
            phases[op_id] = row.get("phase")
    return [records[op_id] for op_id, phase in phases.items() if phase == "intent"]


def _ensure_no_pending(settings) -> None:
    pending = _pending_operations(settings)
    if pending:
        raise ValueError(f"есть незавершённая операция {pending[0].get('op_id')}; выполните review recover")


def _pre_errors(settings, qa_id: str, action: str, updated_text: str) -> list[str]:
    """Проверяет prospective-состояние до intent и до изменения основного файла."""
    text, path, _ = load_kb_text(settings)
    data = yaml.safe_load(updated_text)
    validator = QAValidator(settings, text, path.name)
    validator.run(data=data)
    errors, _, _ = validator.result(strict=False, ids={qa_id})
    result = []
    for error in errors:
        parts = error.split()
        code = parts[1]
        if code in {"V-22", "V-23", "W-01"} and action in {"verify", "adopt"}:
            continue
        if action == "unverify" and code != "V-01":
            continue
        if code == "V-01" or parts[2] == f"{qa_id}:":
            result.append(error)
    return result


def _post_errors(settings, qa_id: str) -> list[str]:
    text, path, _ = load_kb_text(settings)
    errors, _, _ = validate_qa(settings, text, path.name, strict=True, ids={qa_id})
    allowed = {"V-01", "V-21", "V-22", "V-23", "V-25"}
    return [
        error for error in errors
        if error.split()[1] in allowed and (error.split()[1] == "V-01" or error.split()[2] == f"{qa_id}:")
    ]


def _write_text_atomic(path: Path, text: str) -> None:
    temp = path.with_name(path.name + f".tmp-{uuid.uuid4().hex}")
    with temp.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)
    if os.name == "posix":
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def _record_from_text(text: str, qa_id: str) -> dict:
    data = yaml.safe_load(text)
    for record in data.get("records") or []:
        if record.get("id") == qa_id:
            return record
    raise ValueError(f"запись {qa_id} не найдена после изменения")


def _add_verification(text: str, qa_id: str, document: DocumentParts) -> str:
    record = _record_from_text(text, qa_id)
    return update_record(
        text,
        qa_id,
        {
            "verified_hash": review_hash(record),
            "verified_sections": verified_sections_current(record, document),
        },
    )


def _confirmation(settings, record: dict, basis: str | None = None) -> None:
    if not settings.QA_TOOL_CONFIRM:
        return
    logger.info("%s", json.dumps({k: v for k, v in record.items() if not k.startswith("verified_")}, ensure_ascii=False, indent=2))
    if basis:
        logger.info("adopt_basis: %s", basis)
    answer = input("Подтвердите действие (да/yes): ").strip().lower()
    if answer not in {"да", "yes", "y"}:
        raise ValueError("действие не подтверждено")


def _transact(
    settings,
    *,
    action: str,
    qa_id: str,
    by: str,
    note: str | None,
    updates: dict,
    remove: tuple[str, ...] = (),
    extra: dict | None = None,
    compute_verification: bool = True,
) -> None:
    _ensure_no_pending(settings)
    path = settings.resolve_path("QA_BASE_FILE")
    before = path.read_text(encoding="utf-8")
    sha_before = hashlib.sha256(before.encode("utf-8")).hexdigest()
    updated = update_record(before, qa_id, updates, remove)
    if compute_verification:
        updated = _add_verification(updated, qa_id, _document(settings))
    errors = _pre_errors(settings, qa_id, action, updated)
    if errors:
        raise ValueError("проверка перед записью: " + "; ".join(errors))
    sha_after = hashlib.sha256(updated.encode("utf-8")).hexdigest()
    op_id = str(uuid.uuid4())
    record_after = _record_from_text(updated, qa_id)
    journal = _journal_record(
        settings,
        op_id=op_id,
        phase="intent",
        action=action,
        qa_id=qa_id,
        by=by,
        review_hash=record_after.get("verified_hash"),
        sections=record_after.get("verified_sections"),
        note=note,
        kb_version=load_kb_text(settings)[2],
        sha_before=sha_before,
        sha_after=sha_after,
        **(extra or {}),
    )
    _append_journal(settings, journal)
    backup = path.with_name(path.name + ".bak")
    backup.write_text(before, encoding="utf-8")
    try:
        _write_text_atomic(path, updated)
        errors = _post_errors(settings, qa_id)
        if errors:
            raise ValueError("проверка после записи: " + "; ".join(errors))
    except Exception:
        if backup.exists() and hashlib.sha256(backup.read_bytes()).hexdigest() == sha_before:
            _write_text_atomic(path, before)
        _append_journal(settings, _journal_record(settings, op_id=op_id, phase="aborted", action=action, qa_id=qa_id, by=by, note=note, sha_before=sha_before, sha_after=sha_after))
        raise
    _append_journal(settings, _journal_record(settings, op_id=op_id, phase="done", action=action, qa_id=qa_id, by=by, review_hash=record_after.get("verified_hash"), sections=record_after.get("verified_sections"), note=note, kb_version=load_kb_text(settings)[2], sha_before=sha_before, sha_after=sha_after, **(extra or {})))


def unverify_record(settings, qa_id: str, by: str, reason: str) -> None:
    _require_reviewer(settings, by)
    path = settings.resolve_path("QA_BASE_FILE")
    record = next(r for r in load_qa_base(path)["records"] if r["id"] == qa_id)
    if record.get("verified_by") == "draft-ai":
        raise ValueError(f"{qa_id} уже draft-ai")
    _transact(
        settings,
        action="unverify",
        qa_id=qa_id,
        by=by,
        note=reason,
        updates={
            "verified_by": "draft-ai",
            "verified_at": None,
            "verified_hash": None,
            "verified_sections": None,
        },
        extra={"checklist_source": "none"},
        compute_verification=False,
    )


def disable_record(settings, qa_id: str, by: str, note: str, *, checklist=None) -> None:
    _require_reviewer(settings, by)
    _transact(
        settings,
        action="disable",
        qa_id=qa_id,
        by=by,
        note=note,
        updates={
            "status": "disabled",
            "verified_by": by,
            "verified_at": datetime.now(ZoneInfo(settings.DISPLAY_TZ)).date().isoformat(),
            "review_note": note,
        },
        extra={"checklist": checklist, "checklist_source": "review_package" if checklist else "none"},
    )


def _tests_to_no_match(settings, qa_id: str) -> list[str]:
    path = settings.resolve_path("QA_TESTS_FILE")
    if not path or not path.exists():
        return []
    data = load_qa_tests(path)
    result = []
    for test in data.get("tests") or []:
        if test.get("type") == "no_match":
            continue
        if test.get("expected_id") == qa_id or qa_id in (test.get("accept_ids") or []):
            result.append(test["id"])
    return result


def _convert_test_to_no_match(text: str, test_id: str) -> str:
    inline = re.compile(rf"(?m)^(\s*- \{{id: {re.escape(test_id)},[^\n]*)$")
    match = inline.search(text)
    if not match:
        raise ValueError(f"тест {test_id} не найден для перевода в no_match")
    line = match.group(1)
    updated = re.sub(r"type:\s*[^\s,}]+", "type: no_match", line, count=1)
    updated = re.sub(r"expected_id:\s*[^\s,}]+", "expected_id: none", updated, count=1)
    updated = re.sub(r",\s*accept_ids:\s*\[[^\]]*\]", "", updated, count=1)
    return text[: match.start(1)] + updated + text[match.end(1) :]


def _apply_test_conversions(settings, qa_id: str, test_ids: list[str]) -> None:
    if not test_ids:
        return
    path = settings.resolve_path("QA_TESTS_FILE")
    text = path.read_text(encoding="utf-8")
    for test_id in test_ids:
        text = _convert_test_to_no_match(text, test_id)
    path.write_text(text, encoding="utf-8")


def invalidate_record(settings, qa_id: str, by: str, reason: str, note: str, *, checklist=None) -> None:
    _require_reviewer(settings, by)
    if reason not in {"no_source", "not_in_document", "external_document", "contradicts_document"}:
        raise ValueError(f"недопустимая invalid_reason {reason}")
    test_ids = _tests_to_no_match(settings, qa_id)
    tests_path = settings.resolve_path("QA_TESTS_FILE")
    original_tests = tests_path.read_bytes() if tests_path and tests_path.exists() else None
    try:
        _apply_test_conversions(settings, qa_id, test_ids)
        _transact(
            settings,
            action="invalidate",
            qa_id=qa_id,
            by=by,
            note=note,
            updates={
                "status": "invalid",
                "verified_by": by,
                "verified_at": datetime.now(ZoneInfo(settings.DISPLAY_TZ)).date().isoformat(),
                "invalid_reason": reason,
                "review_note": note,
            },
            remove=("answer_group",),
            extra={
                "checklist": checklist,
                "checklist_source": "review_package" if checklist else "none",
                "invalid_reason": reason,
            },
        )
    except Exception:
        if original_tests is not None:
            tests_path.write_bytes(original_tests)
        raise
    for test_id in test_ids:
        _journal_only(
            settings,
            action="test_to_no_match",
            qa_id=qa_id,
            by=by,
            note=f"Тест {test_id} переведён в no_match: {note}",
            checklist_source="none",
        )


def verify_record(settings, qa_id: str, by: str, note: str | None, *, checklist=None) -> None:
    _require_reviewer(settings, by)
    _transact(
        settings,
        action="verify",
        qa_id=qa_id,
        by=by,
        note=note,
        updates={
            "status": "active",
            "verified_by": by,
            "verified_at": datetime.now(ZoneInfo(settings.DISPLAY_TZ)).date().isoformat(),
            **({"review_note": note} if note else {}),
        },
        extra={"checklist": checklist, "checklist_source": "review_package"},
    )


def _reference_record(qa_id: str) -> dict:
    result = subprocess.run(
        ["git", "show", f"{QA_ADOPT_REF_BASE}:assistant_api/data/qa/qa_base.yaml"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise ValueError("не удалось получить базовый qa_base.yaml через git")
    content = result.stdout
    if hashlib.sha256(content).hexdigest() != QA_ADOPT_REF_BASE_SHA256:
        raise ValueError("SHA-256 базового qa_base.yaml не совпадает")
    data = yaml.safe_load(content.decode("utf-8"))
    return next(r for r in data["records"] if r["id"] == qa_id)


def _adopt_basis(record: dict) -> str:
    qa_id = record["id"]
    if qa_id in REPEAT_REVIEW_IDS:
        raise ValueError(f"{qa_id} требует повторной проверки verify --from")
    reference = _reference_record(qa_id)
    original = reference.get("answer") or ""
    current = record.get("answer") or ""
    stripped = re.sub(r"\s*\((?:п|пп)\.[^)]*\)", "", original)
    if current == stripped and current != original:
        return "ref_removal_1155f31"
    if current == original and qa_id in FACTS_SOURCE_ONLY_IDS:
        return "facts_source_only"
    if current == original:
        return "unchanged"
    raise ValueError(f"{qa_id}: изменения после проверки не допускают adopt")


def adopt_record(settings, qa_id: str, by: str, note: str) -> None:
    _require_reviewer(settings, by)
    path = settings.resolve_path("QA_BASE_FILE")
    record = next(r for r in load_qa_base(path)["records"] if r["id"] == qa_id)
    if record.get("verified_by") in (None, "draft-ai"):
        raise ValueError(f"{qa_id} не имеет исторической отметки проверки")
    if record.get("verified_hash") or record.get("verified_sections"):
        raise ValueError(f"{qa_id} уже имеет отпечатки")
    basis = _adopt_basis(record)
    metadata_added = ["external_doc_ids"] if record.get("external_doc_ids") is not None else None
    _confirmation(settings, record, basis)
    _transact(
        settings,
        action="adopt",
        qa_id=qa_id,
        by=by,
        note=note,
        updates={},
        extra={
            "checklist_source": "historical_attestation",
            "adopt_basis": basis,
            "metadata_added": metadata_added,
        },
    )


def _parse_review_sections(text: str) -> list[tuple[str, str]]:
    matches = list(re.finditer(r"(?m)^## (qa\d{3})\s*$", text))
    result = []
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        result.append((match.group(1), text[match.start() : end]))
    return result


def _field(section: str, name: str) -> str:
    match = re.search(rf"(?m)^{re.escape(name)}(?:\s*\([^)]*\))?:\s*(.*)$", section)
    return match.group(1).strip() if match else ""


def _checklist(section: str) -> list[str]:
    raw = _field(section, "Контрольный список")
    values = [x.strip() for x in raw.strip().strip("[]").split(",") if x.strip()]
    if len(values) != 13 or any(x not in {"да", "нет", "не применимо"} for x in values):
        raise ValueError("контрольный список должен содержать 13 значения: да/нет/не применимо")
    return values


def verify_from(settings, path: Path, ids: set[str] | None = None, by: str | None = None) -> None:
    text = path.read_text(encoding="utf-8")
    sections = _parse_review_sections(text)
    if not sections:
        raise ValueError("в пакете нет записей")
    for qa_id, section in sections:
        if ids and qa_id not in ids:
            continue
        reviewer = by or _field(section, "Проверяющий")
        _require_reviewer(settings, reviewer)
        checklist = _checklist(section)
        decision = _field(section, "Решение").lower()
        note = _field(section, "Комментарий") or None
        if decision in {"принять", "accept", "verify"}:
            if any(value == "нет" for value in checklist):
                raise ValueError(f"{qa_id}: для решения «принять» все применимые пункты должны быть «да»")
            verify_record(settings, qa_id, reviewer, note, checklist=checklist)
        elif decision in {"отключить", "disable"}:
            disable_record(settings, qa_id, reviewer, note or "Отключено при проверке", checklist=checklist)
        elif decision in {"исправить", "needs_fix"}:
            _journal_only(settings, action="needs_fix", qa_id=qa_id, by=reviewer, note=note, checklist=checklist, checklist_source="review_package")
        elif decision in {"ошибочная", "признать ошибочной", "invalid", "invalidate"}:
            reason = _field(section, "invalid_reason") or "not_in_document"
            invalidate_record(settings, qa_id, reviewer, reason, note or "Ошибочная запись", checklist=checklist)
        else:
            raise ValueError(f"{qa_id}: не заполнено решение")


def _journal_only(settings, **fields) -> None:
    _ensure_no_pending(settings)
    op_id = str(uuid.uuid4())
    base = _journal_record(settings, op_id=op_id, phase="intent", **fields)
    _append_journal(settings, base)
    fields["phase"] = "done"
    _append_journal(settings, _journal_record(settings, op_id=op_id, **fields))


def review_recover(settings) -> None:
    pending = _pending_operations(settings)
    if not pending:
        logger.info("Незавершённых операций нет")
        return
    path = settings.resolve_path("QA_BASE_FILE")
    for intent in pending:
        op_id = intent["op_id"]
        current_sha = _sha(path)
        if current_sha != intent.get("sha_after") and current_sha != intent.get("sha_before"):
            raise ValueError(f"журнал и файл расходятся для {op_id}; требуется ручной разбор")
        if current_sha == intent.get("sha_before") and current_sha != intent.get("sha_after"):
            _append_journal(settings, _journal_record(settings, op_id=op_id, phase="aborted", recovered=True, action=intent.get("action"), qa_id=intent.get("qa_id"), by=intent.get("by"), sha_before=intent.get("sha_before"), sha_after=intent.get("sha_after")))
            continue
        qa_id = intent.get("qa_id")
        try:
            errors = _post_errors(settings, qa_id)
            if errors:
                raise ValueError("проверка после восстановления: " + "; ".join(errors))
        except Exception:
            backup = path.with_name(path.name + ".bak")
            if not backup.exists() or hashlib.sha256(backup.read_bytes()).hexdigest() != intent.get("sha_before"):
                raise ValueError(f"резервная копия для {op_id} не соответствует sha_before")
            _write_text_atomic(path, backup.read_text(encoding="utf-8"))
            _append_journal(settings, _journal_record(settings, op_id=op_id, phase="aborted", recovered=True, action=intent.get("action"), qa_id=qa_id, by=intent.get("by"), sha_before=intent.get("sha_before"), sha_after=intent.get("sha_after")))
            continue
        _append_journal(settings, _journal_record(settings, op_id=op_id, phase="done", recovered=True, action=intent.get("action"), qa_id=qa_id, by=intent.get("by"), review_hash=intent.get("review_hash"), sections=intent.get("sections"), sha_before=intent.get("sha_before"), sha_after=intent.get("sha_after")))


def review_status(settings) -> str:
    path = settings.resolve_path("QA_BASE_FILE")
    records = load_qa_base(path)["records"]
    document = _document(settings)
    states = {r["id"]: verified_state(r, document) for r in records}
    lines = ["state | count | qa_id"]
    for state in sorted(set(states.values())):
        ids = sorted(rid for rid, value in states.items() if value == state)
        lines.append(f"{state} | {len(ids)} | {', '.join(ids)}")
    return "\n".join(lines)


def review_export(settings, ids=None, batch: int | None = None, unverified_only: bool = False) -> Path:
    path = settings.resolve_path("QA_BASE_FILE")
    records = load_qa_base(path)["records"]
    document = _document(settings)
    if ids:
        wanted = set(ids)
        records = [r for r in records if r["id"] in wanted]
        if len(records) != len(wanted):
            raise ValueError("в --ids есть неизвестный qa_id")
    if unverified_only:
        records = [
            record for record in records
            if record.get("status") == "active" and verified_state(record, document) != "verified"
        ]
    if batch is not None:
        start = (batch - 1) * 10
        records = records[start : start + 10]
    validator = QAValidator(settings, document.text, path.name)
    validator.run()
    messages = [issue.format() for issue in validator.issues]
    tests = load_qa_tests(settings.resolve_path("QA_TESTS_FILE")).get("tests") or []
    out_dir = settings.resolve_path("QA_REVIEW_DIR")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"review_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{batch or 0}.md"
    lines = ["# Пакет проверки qa_base.yaml", ""]
    for record in records:
        rid = record["id"]
        record_messages = [
            m for m in messages if re.search(r"V-0[6-9]|V-10", m) and f"{rid}:" in m
        ]
        lines += [
            f"## {rid}",
            "",
            "### Поля записи",
            "```yaml",
            yaml.safe_dump(record, allow_unicode=True, sort_keys=False).rstrip(),
            "```",
            "",
            "### Текст опоры",
            "```text",
            "\n\n".join(document.text_for(source) for source in record.get("source") or []).rstrip(),
            "```",
            "",
            "### Результаты V-06…V-10",
            *(record_messages or ["Нарушений нет"]),
            "",
            "### Тесты",
        ]
        related_tests = [t for t in tests if t.get("type") in {"match", "contrast"} and rid in json.dumps(t)]
        for test in related_tests:
            lines.append(f"- {test.get('id')} ({test.get('type')}): {test.get('question')}")
        lines += [
            "",
            "Проверяющий: ",
            "Решение: ",
            "invalid_reason: ",
            "Контрольный список: [ , , , , , , , , , , , , ]",
            "Комментарий: ",
            "",
        ]
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def _similarity_issue(settings, similarity_key: str, expected_pair_sha256: str | None = None):
    text, path, _ = load_kb_text(settings)
    validator = QAValidator(settings, text, path.name)
    validator.run()
    matches = [issue for issue in validator.issues if issue.similarity_key == similarity_key]
    if expected_pair_sha256 is not None:
        matches = [issue for issue in matches if issue.pair_sha256 == expected_pair_sha256]
    if len(matches) != 1:
        raise ValueError(f"текущая пара {similarity_key} не найдена, ниже порога или неоднозначна")
    return matches[0]


def _last_similarity_row(settings, similarity_key: str) -> dict | None:
    path = settings.resolve_path("QA_REVIEW_LOG")
    if not path or not path.exists():
        return None
    result = None
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("action") == "similarity_reviewed" and row.get("similarity_key") == similarity_key and row.get("phase") == "done" and row.get("by") in _reviewers(settings):
                result = row
    return result


def review_similarity(
    settings,
    similarity_key: str,
    decision: str,
    by: str,
    note: str,
    *,
    expected_pair_sha256: str | None = None,
) -> str:
    if decision not in {"false_positive", "fix"}:
        raise ValueError("decision должен быть false_positive или fix")
    _require_reviewer(settings, by)
    _ensure_no_pending(settings)
    issue = _similarity_issue(settings, similarity_key, expected_pair_sha256)
    if expected_pair_sha256 is not None and issue.pair_sha256 != expected_pair_sha256:
        raise ValueError("pair_sha256 пакета не совпадает с текущей парой")
    previous = _last_similarity_row(settings, similarity_key)
    if previous and previous.get("decision") == decision and previous.get("pair_sha256") == issue.pair_sha256:
        return "already_applied"
    related_id = next((rid for rid in issue.related if rid != issue.qa_id), None)
    if related_id is None and issue.related:
        related_id = issue.related[0]
    _confirmation(
        settings,
        {
            "similarity_key": similarity_key,
            "forms": issue.forms,
            "score": issue.score,
            "pair_sha256": issue.pair_sha256,
            "decision": decision,
        },
    )
    op_id = str(uuid.uuid4())
    path = settings.resolve_path("QA_BASE_FILE")
    sha_before = _sha(path)
    extra = {
        "similarity_key": similarity_key,
        "related_id": related_id,
        "score": issue.score,
        "pair_sha256": issue.pair_sha256,
        "decision": decision,
        "checklist_source": "none",
    }
    _append_journal(
        settings,
        _journal_record(
            settings,
            op_id=op_id,
            phase="intent",
            action="similarity_reviewed",
            qa_id=issue.qa_id,
            by=by,
            note=note,
            kb_version=load_kb_text(settings)[2],
            sha_before=sha_before,
            sha_after=sha_before,
            **extra,
        ),
    )
    try:
        current = _similarity_issue(settings, similarity_key, issue.pair_sha256)
        if current.pair_sha256 != issue.pair_sha256 or _sha(path) != sha_before:
            raise ValueError("пара или qa_base.yaml изменились во время операции")
    except Exception:
        _append_journal(settings, _journal_record(settings, op_id=op_id, phase="aborted", action="similarity_reviewed", qa_id=issue.qa_id, by=by, note=note, sha_before=sha_before, sha_after=sha_before, **extra))
        raise
    _append_journal(
        settings,
        _journal_record(
            settings,
            op_id=op_id,
            phase="done",
            action="similarity_reviewed",
            qa_id=issue.qa_id,
            by=by,
            note=note,
            kb_version=load_kb_text(settings)[2],
            sha_before=sha_before,
            sha_after=sha_before,
            **extra,
        ),
    )
    return "accepted"


def _similarity_sections(text: str) -> list[tuple[str, str]]:
    matches = list(re.finditer(r"(?m)^##\s+(.+?)\s*$", text))
    result = []
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        result.append((match.group(1), text[match.start() : end]))
    return result


def review_similarity_from(settings, path: Path, by: str | None) -> int:
    reviewer = by
    if reviewer:
        _require_reviewer(settings, reviewer)
    _ensure_no_pending(settings)
    sections = _similarity_sections(path.read_text(encoding="utf-8"))
    if not reviewer:
        for _, section in sections:
            actor = _field(section, "Проверяющий")
            if actor:
                _require_reviewer(settings, actor)
    counts = {"accepted": 0, "rejected": 0, "skipped": 0, "already_applied": 0}
    details = []
    for key, section in sections:
        actor = reviewer or _field(section, "Проверяющий")
        decision = _field(section, "Решение")
        note = _field(section, "Комментарий")
        if not decision:
            counts["skipped"] += 1
            details.append(f"{key}: skipped (пустое решение)")
            continue
        try:
            outcome = review_similarity(
                settings,
                key,
                decision,
                actor,
                note,
                expected_pair_sha256=_field(section, "pair_sha256"),
            )
            counts[outcome] += 1
            details.append(f"{key}: {outcome}")
        except ValueError as exc:
            counts["rejected"] += 1
            details.append(f"{key}: rejected ({exc})")
    out_dir = settings.resolve_path("QA_REVIEW_DIR")
    out_dir.mkdir(parents=True, exist_ok=True)
    report = out_dir / f"similarity_result_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    report.write_text(
        "# Результат similarity review\n\n"
        + "\n".join(f"- {name}: {value}" for name, value in counts.items())
        + "\n\n"
        + "\n".join(details)
        + "\n",
        encoding="utf-8",
    )
    return 1 if counts["rejected"] or counts["skipped"] else 0


def similarity_export(settings) -> Path:
    text, path, _ = load_kb_text(settings)
    validator = QAValidator(settings, text, path.name)
    validator.run()
    issues = [
        issue for issue in validator.issues
        if issue.code in {"V-13", "V-18"}
        and validator.similarity_decisions.get((issue.similarity_key, issue.pair_sha256)) != "false_positive"
    ]
    out_dir = settings.resolve_path("QA_REVIEW_DIR")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"similarity_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    lines = ["# Проверка сходства формулировок", ""]
    for issue in issues:
        forms = issue.forms or ("", "")
        lines += [
            f"## {issue.similarity_key}",
            "",
            f"score: {issue.text}",
            f"pair_sha256: {issue.pair_sha256}",
            f"Формулировка 1: {forms[0]}",
            f"Формулировка 2: {forms[1]}",
            "Проверяющий: ",
            "Решение (false_positive/fix): ",
            "Комментарий: ",
            "",
        ]
    out.write_text("\n".join(lines), encoding="utf-8")
    return out
