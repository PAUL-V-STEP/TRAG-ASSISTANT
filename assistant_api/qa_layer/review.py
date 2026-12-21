"""Детерминированные отпечатки и состояние проверки Q-A записей."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime

from assistant_api.qa_layer.document import DocumentParts, source_hashes


REVIEW_HASH_VERSION = 1
QA_SOURCE_HASH_VERSION = 1
REVIEW_FIELDS = (
    "id",
    "question",
    "paraphrases",
    "answer",
    "source",
    "intent",
    "node",
    "maintenance_level",
    "condition",
    "period",
    "answer_group",
    "facts",
    "derived",
    "external_doc_ids",
    "status",
)


def canonical_json(value) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def review_hash(record: dict) -> str:
    payload = {name: record.get(name) for name in REVIEW_FIELDS}
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def _date_text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, str):
        return value
    raise TypeError("verified_at должен быть датой или строкой")


def verified_sections_current(record: dict, document: DocumentParts) -> dict[str, str]:
    sources = record.get("source") or []
    return source_hashes(
        sources,
        document,
        existing_only=record.get("status") == "invalid",
    )


def verified_state(record: dict, document: DocumentParts) -> str:
    status = record.get("status") or "active"
    if status in {"disabled", "invalid"}:
        return status
    reviewer = record.get("verified_by")
    if reviewer in (None, "draft-ai"):
        return "draft"
    expected_hash = record.get("verified_hash")
    expected_sections = record.get("verified_sections")
    if not expected_hash and not expected_sections:
        # Историческая проверка до появления инструментов, а не stale-правка.
        return "draft"
    if expected_hash != review_hash(record):
        return "stale_record"
    if expected_sections != verified_sections_current(record, document):
        return "stale_sections"
    return "verified"


def is_verified(record: dict, document: DocumentParts) -> bool:
    return verified_state(record, document) == "verified"


def qa_content_version(records: list[dict], document: DocumentParts) -> str:
    payload = []
    for record in sorted(records, key=lambda r: r["id"]):
        payload.append(
            {
                "id": record["id"],
                "review_hash": review_hash(record),
                "verified_by": record.get("verified_by"),
                "verified_at": _date_text(record.get("verified_at")),
                "verified_hash": record.get("verified_hash"),
                "verified_sections": record.get("verified_sections"),
                "verified_state": verified_state(record, document),
            }
        )
    return hashlib.sha256(canonical_json(payload)).hexdigest()
