from __future__ import annotations

import json
from pathlib import Path

import pytest

from assistant_api.qa_layer.commands import (
    adopt_record,
    disable_record,
    invalidate_record,
    review_recover,
    review_similarity,
    review_similarity_from,
    review_status,
    unverify_record,
    verify_from,
    verify_record,
)
from assistant_api.qa_layer.document import DocumentParts
from assistant_api.qa_layer.loader import load_qa_base
from assistant_api.qa_layer.review import review_hash, verified_state
from assistant_api.qa_layer.validator import QAValidator, validate_qa
from assistant_api.qa_layer.yaml_edit import update_record
from assistant_api.settings import PROJECT_ROOT, load_settings
from assistant_api.kb import load_kb_text


@pytest.fixture
def command_settings(tmp_path):
    base = tmp_path / "qa_base.yaml"
    source = PROJECT_ROOT / "assistant_api/data/qa/qa_base.yaml"
    legacy_text = source.read_text(encoding="utf-8")
    for record in load_qa_base(source)["records"]:
        legacy_text = update_record(
            legacy_text,
            record["id"],
            {"verified_hash": None, "verified_sections": None},
        )
    base.write_text(legacy_text, encoding="utf-8")
    tests = tmp_path / "qa_tests.yaml"
    tests.write_bytes((PROJECT_ROOT / "assistant_api/data/qa/qa_tests.yaml").read_bytes())
    reviewers = tmp_path / "reviewers.yaml"
    reviewers.write_text(
        "reviewers:\n  - name: Степанов П.В.\n    role: owner\n    since: 2026-12-20\n",
        encoding="utf-8",
    )
    settings = load_settings(
        cli_overrides={
            "TRAG_DATA_DIR": str(tmp_path),
            "QA_BASE_FILE": str(base),
            "QA_TESTS_FILE": str(tests),
            "QA_REVIEWERS_FILE": str(reviewers),
            "QA_REVIEW_LOG": str(tmp_path / "review_log.jsonl"),
            "QA_REVIEW_DIR": str(tmp_path / "review"),
            "QA_REPORTS_DIR": str(tmp_path / "reports"),
            "QA_TOOL_CONFIRM": False,
        }
    )
    return settings


def _record(settings, qa_id="qa001"):
    path = settings.resolve_path("QA_BASE_FILE")
    return next(r for r in load_qa_base(path)["records"] if r["id"] == qa_id)


def _document(settings):
    return DocumentParts.parse(load_kb_text(settings)[0])


def test_adopt_and_unverify_preserve_hashes_and_comments(command_settings):
    settings = command_settings
    path = settings.resolve_path("QA_BASE_FILE")
    original = path.read_text(encoding="utf-8")
    adopt_record(settings, "qa001", "Степанов П.В.", "Историческая проверка")
    record = _record(settings)
    assert record["verified_by"] == "Степанов П.В."
    assert record["verified_at"].isoformat() == "2026-12-20"
    assert record["verified_hash"] == review_hash(record)
    assert record["verified_sections"]
    assert verified_state(record, _document(settings)) == "verified"
    updated = path.read_text(encoding="utf-8")
    assert "# База проверенных вопросов-ответов" in updated
    assert updated.count("- id: qa001") == 1
    assert original.split("- id: qa002", 1)[1] == updated.split("- id: qa002", 1)[1]

    unverify_record(settings, "qa001", "Степанов П.В.", "Повторная проверка")
    record = _record(settings)
    assert record["verified_by"] == "draft-ai"
    assert record["verified_at"] is None
    assert record["verified_hash"] is None
    assert record["verified_sections"] is None


def test_verify_disable_and_invalidate_recompute_new_status(command_settings):
    settings = command_settings
    verify_from_path = settings.resolve_path("QA_REVIEW_DIR") / "manual.md"
    verify_from_path.parent.mkdir(parents=True, exist_ok=True)
    verify_from_path.write_text(
        "## qa001\n\n"
        "Проверяющий: Степанов П.В.\n"
        "Решение: принять\n"
        "Контрольный список: [да, да, да, да, да, да, да, да, да, да, да, да, не применимо]\n"
        "Комментарий: Проверено\n",
        encoding="utf-8",
    )
    verify_from(settings, verify_from_path)
    assert _record(settings)["verified_hash"] == review_hash(_record(settings))

    disable_record(settings, "qa001", "Степанов П.В.", "Не используется")
    disabled = _record(settings)
    assert disabled["status"] == "disabled"
    assert disabled["verified_hash"] == review_hash(disabled)
    assert verified_state(disabled, _document(settings)) == "disabled"

    invalidate_record(settings, "qa001", "Степанов П.В.", "not_in_document", "Нет опоры")
    invalid = _record(settings)
    assert invalid["status"] == "invalid"
    assert invalid["invalid_reason"] == "not_in_document"
    assert "answer_group" not in invalid
    assert invalid["verified_hash"] == review_hash(invalid)
    assert verified_state(invalid, _document(settings)) == "invalid"


def test_recover_marks_matching_intent_done(command_settings):
    settings = command_settings
    adopt_record(settings, "qa001", "Степанов П.В.", "Проверка")
    log_path = settings.resolve_path("QA_REVIEW_LOG")
    op_id = "test-recovery"
    sha = __import__("hashlib").sha256(settings.resolve_path("QA_BASE_FILE").read_bytes()).hexdigest()
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"op_id": op_id, "phase": "intent", "action": "verify", "qa_id": "qa001", "by": "Степанов П.В.", "sha_before": sha, "sha_after": sha}) + "\n")
    review_recover(settings)
    rows = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    assert any(row.get("op_id") == op_id and row.get("phase") == "done" and row.get("recovered") for row in rows)


def test_similarity_false_positive_controls_strict_pair(command_settings):
    settings = command_settings
    key = "V-13:qa021:qa024"
    assert review_similarity(settings, key, "false_positive", "Степанов П.В.", "Вложенные формулировки") == "accepted"
    assert review_similarity(settings, key, "false_positive", "Степанов П.В.", "Повтор") == "already_applied"
    text, path, _ = load_kb_text(settings)
    errors, warns, _ = validate_qa(settings, text, path.name, strict=True, ids={"qa021", "qa024"})
    pair_messages = [
        message for message in errors + warns
        if "V-13" in message and "qa021:" in message and "qa024" in message
    ]
    assert pair_messages
    assert pair_messages == [x for x in pair_messages if x.startswith("WARN")]
    status = review_status(settings)
    assert "draft" in status


def test_preflight_rejects_invalid_record_before_intent(command_settings):
    settings = command_settings
    path = settings.resolve_path("QA_BASE_FILE")
    original = path.read_bytes()
    updated = update_record(
        original.decode("utf-8"),
        "qa001",
        {"facts": ["факт, которого нет в руководстве"]},
    )
    path.write_text(updated, encoding="utf-8")
    before_adopt = path.read_bytes()
    with pytest.raises(ValueError, match="проверка перед записью"):
        verify_record(settings, "qa001", "Степанов П.В.", "Не должно быть принято", checklist=["да"] * 13)
    assert path.read_bytes() == before_adopt
    log_path = settings.resolve_path("QA_REVIEW_LOG")
    assert not log_path.exists() or not log_path.read_text(encoding="utf-8")


def test_similarity_batch_checks_exported_hash_and_is_repeatable(command_settings):
    settings = command_settings
    text, path, _ = load_kb_text(settings)
    validator = QAValidator(settings, text, path.name)
    validator.run()
    issue = next(i for i in validator.issues if i.similarity_key == "V-13:qa021:qa024")
    package = settings.resolve_path("QA_REVIEW_DIR") / "similarity.md"
    package.parent.mkdir(parents=True, exist_ok=True)

    def write_package(pair_hash):
        package.write_text(
            f"## {issue.similarity_key}\n\n"
            f"pair_sha256: {pair_hash}\n"
            "Проверяющий: Степанов П.В.\n"
            "Решение (false_positive/fix): false_positive\n"
            "Комментарий: Вложенные формулировки\n",
            encoding="utf-8",
        )

    write_package("0" * 64)
    assert review_similarity_from(settings, package, None) == 1
    assert not settings.resolve_path("QA_REVIEW_LOG").exists()

    write_package(issue.pair_sha256)
    assert review_similarity_from(settings, package, None) == 0
    assert review_similarity_from(settings, package, None) == 0
    rows = [json.loads(line) for line in settings.resolve_path("QA_REVIEW_LOG").read_text(encoding="utf-8").splitlines()]
    assert sum(row.get("phase") == "done" for row in rows) == 1


def test_similarity_decisions_remain_independent_per_pair_hash(command_settings):
    settings = command_settings
    text, path, _ = load_kb_text(settings)
    validator = QAValidator(settings, text, path.name)
    validator.run()
    issues = [issue for issue in validator.issues if issue.similarity_key == "V-18:dg2:qa040"]
    assert len(issues) >= 2
    assert len({issue.pair_sha256 for issue in issues}) == len(issues)
    for issue in issues[:2]:
        assert review_similarity(
            settings,
            issue.similarity_key,
            "false_positive",
            "Степанов П.В.",
            "Независимые формы одной пары",
            expected_pair_sha256=issue.pair_sha256,
        ) == "accepted"
    errors, warns, _ = validate_qa(settings, text, path.name, strict=True, ids={"qa040"})
    pair_messages = [message for message in errors + warns if "V-18" in message]
    assert pair_messages
    assert all(message.startswith("WARN") for message in pair_messages)
