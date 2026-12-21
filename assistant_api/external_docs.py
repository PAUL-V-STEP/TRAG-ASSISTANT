"""Каталог внешних документов и уведомления для проверенных Q-A ответов."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class RefNotice:
    notice_identity: str
    doc_id: str
    n: int | None
    source: str
    title: str

    @property
    def text(self) -> str:
        return (
            "Примечание. Дополнительная информация может содержаться "
            f"в документе «{self.title}», которого нет в моей базе знаний."
        )

    def as_dict(self) -> dict:
        return {
            "notice_identity": self.notice_identity,
            "doc_id": self.doc_id,
            "n": self.n,
            "source": self.source,
        }


def load_missing_documents(settings) -> dict[str, dict]:
    path: Path | None = settings.resolve_path("MISSING_DOCS_FILE")
    if not path or not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    documents = data.get("documents") or []
    return {
        str(row["doc_id"]): row
        for row in documents
        if isinstance(row, dict) and row.get("doc_id")
    }


def qa_record_notices(record: dict | None, settings) -> list[RefNotice]:
    """Только подтверждённые external_doc_ids; автоматический вывод из source запрещён."""
    if not record:
        return []
    catalog = load_missing_documents(settings)
    result: list[RefNotice] = []
    seen: set[str] = set()
    limit = getattr(settings, "REF_NOTICE_MAX", 2)
    for value in record.get("external_doc_ids") or []:
        doc_id = str(value)
        if doc_id in seen:
            continue
        seen.add(doc_id)
        document = catalog.get(doc_id)
        if (
            not document
            or document.get("status") != "missing"
            or not document.get("title")
            or document.get("verified_by") in (None, "", "draft", "draft-ai")
        ):
            continue
        result.append(
            RefNotice(
                notice_identity=f"doc:{doc_id}",
                doc_id=doc_id,
                n=None,
                source="qa_record",
                title=str(document["title"]),
            )
        )
        if len(result) >= limit:
            break
    return result


def format_ref_notices(notices: list[RefNotice]) -> str:
    return "\n\n".join(notice.text for notice in notices)
