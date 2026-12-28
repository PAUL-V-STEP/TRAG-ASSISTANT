"""Примечания о внешних документах, которых нет в базе знаний."""

from __future__ import annotations

from dataclasses import dataclass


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


def format_ref_notices(notices: list[RefNotice]) -> str:
    return "\n\n".join(notice.text for notice in notices)
