"""SQLite-реестр норм. Текст редакции после загрузки не меняется."""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from assistant_api.norms.markup import markup_working_text
from assistant_api.norms.sections import split_sections
from assistant_api.norms.text import normalize_newlines, overlaps_context, sha256_text, working_text
from assistant_api.norms.tokens import count_tokens

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    execution TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    title TEXT NOT NULL,
    doc_type TEXT NOT NULL,
    publisher TEXT NOT NULL DEFAULT '',
    product_id TEXT NOT NULL,
    execution TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS revisions (
    revision_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    label TEXT NOT NULL,
    source_name TEXT NOT NULL,
    file_sha256 TEXT NOT NULL,
    text TEXT NOT NULL,
    state TEXT NOT NULL,
    effective_on TEXT NOT NULL,
    working_tokens INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sections (
    section_id TEXT PRIMARY KEY,
    revision_id TEXT NOT NULL,
    title TEXT NOT NULL,
    path TEXT NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    text_sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS markup_spans (
    revision_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    text TEXT NOT NULL,
    lead_in_starts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS topics (
    topic_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS norms (
    norm_id TEXT PRIMARY KEY,
    topic_id TEXT,
    current_version INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS norm_versions (
    norm_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    revision_id TEXT NOT NULL,
    section_id TEXT NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    quote TEXT NOT NULL,
    quote_sha256 TEXT NOT NULL,
    lead_ins TEXT NOT NULL,
    ban_words TEXT,
    show_topic INTEGER,
    shortened INTEGER NOT NULL DEFAULT 0,
    norm_type TEXT NOT NULL,
    value_json TEXT,
    applies_when TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL,
    approved_by TEXT,
    approved_at TEXT,
    approval_sha256 TEXT,
    PRIMARY KEY (norm_id, version)
);
CREATE TABLE IF NOT EXISTS decisions (
    decision_id TEXT PRIMARY KEY,
    topic_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    norm_versions TEXT NOT NULL,
    state TEXT NOT NULL,
    decided_by TEXT NOT NULL,
    decided_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS question_forms (
    form_id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    normalized TEXT NOT NULL,
    topic_ids TEXT NOT NULL,
    product_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review_log (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS publications (
    publication_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    state TEXT NOT NULL,
    snapshot_sha256 TEXT NOT NULL
);
"""


class NormsError(ValueError):
    pass


@dataclass(frozen=True)
class QuoteCheck:
    ok: bool
    reason: str


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class NormsStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def load_revision(
        self,
        *,
        product_id: str,
        product_name: str,
        document_id: str,
        code: str,
        title: str,
        doc_type: str,
        revision_id: str,
        label: str,
        source_name: str,
        text: str,
        publisher: str = "",
        execution: str = "",
        state: str = "действует",
        effective_on: str = "",
    ) -> dict:
        body = normalize_newlines(text)
        digest = sha256_text(body)
        existing = self._conn.execute(
            "SELECT file_sha256, text FROM revisions WHERE revision_id = ?",
            (revision_id,),
        ).fetchone()
        if existing is not None:
            if existing["file_sha256"] != digest or existing["text"] != body:
                raise NormsError("Текст редакции после загрузки не изменяется")
            return {"revision_id": revision_id, "created": False, "sha256": digest}

        active = self._conn.execute(
            """
            SELECT revisions.revision_id
            FROM revisions
            JOIN documents ON documents.document_id = revisions.document_id
            WHERE revisions.document_id = ?
              AND documents.product_id = ?
              AND documents.execution = ?
              AND revisions.state = 'действует'
            """,
            (document_id, product_id, execution),
        ).fetchone()
        if state == "действует" and active is not None:
            raise NormsError("У документа уже есть действующая редакция")

        work = working_text(body)
        self._conn.execute(
            "INSERT OR IGNORE INTO products(product_id, name, execution) VALUES (?, ?, ?)",
            (product_id, product_name, execution),
        )
        self._conn.execute(
            """
            INSERT OR IGNORE INTO documents(
                document_id, code, title, doc_type, publisher, product_id, execution
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (document_id, code, title, doc_type, publisher, product_id, execution),
        )
        self._conn.execute(
            """
            INSERT INTO revisions(
                revision_id, document_id, label, source_name, file_sha256, text,
                state, effective_on, working_tokens
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                revision_id,
                document_id,
                label,
                source_name,
                digest,
                body,
                state,
                effective_on or _now(),
                count_tokens(work),
            ),
        )
        for section in split_sections(revision_id, body):
            self._conn.execute(
                """
                INSERT INTO sections(
                    section_id, revision_id, title, path, char_start, char_end, text_sha256
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    section.section_id,
                    section.revision_id,
                    section.title,
                    section.path,
                    section.start,
                    section.end,
                    section.text_sha256,
                ),
            )
        markup = markup_working_text(body)
        for span in markup.spans:
            self._conn.execute(
                """
                INSERT INTO markup_spans(
                    revision_id, kind, char_start, char_end, text, lead_in_starts
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    revision_id,
                    span.kind,
                    span.start,
                    span.end,
                    span.text,
                    json.dumps(list(span.lead_in_starts)),
                ),
            )
        self._log("load_revision", revision_id)
        self._conn.commit()
        return {
            "revision_id": revision_id,
            "created": True,
            "sha256": digest,
            "sections": len(split_sections(revision_id, body)),
            "lead_ins": len(markup.lead_ins()),
            "working_tokens": count_tokens(work),
        }

    def replace_revision(self, document_id: str, old_revision_id: str) -> None:
        self._conn.execute(
            "UPDATE revisions SET state = 'заменена' WHERE revision_id = ? AND document_id = ?",
            (old_revision_id, document_id),
        )
        self._conn.commit()

    def revision_text(self, revision_id: str) -> str:
        row = self._conn.execute(
            "SELECT text FROM revisions WHERE revision_id = ?",
            (revision_id,),
        ).fetchone()
        if row is None:
            raise NormsError("Редакция не найдена")
        return row["text"]

    def lead_in_texts(self, revision_id: str) -> list[str]:
        rows = self._conn.execute(
            """
            SELECT text FROM markup_spans
            WHERE revision_id = ? AND kind = 'lead_in'
            ORDER BY char_start
            """,
            (revision_id,),
        ).fetchall()
        return [row["text"] for row in rows]

    def check_quote(
        self,
        revision_id: str,
        section_id: str,
        quote: str,
        char_start: int,
        char_end: int,
    ) -> QuoteCheck:
        revision = self._conn.execute(
            "SELECT text FROM revisions WHERE revision_id = ?",
            (revision_id,),
        ).fetchone()
        if revision is None:
            return QuoteCheck(False, "unknown_revision")
        section = self._conn.execute(
            "SELECT revision_id, char_start, char_end FROM sections WHERE section_id = ?",
            (section_id,),
        ).fetchone()
        if section is None or section["revision_id"] != revision_id:
            return QuoteCheck(False, "unknown_reference")
        text = revision["text"]
        if char_start < 0 or char_end > len(text) or char_start >= char_end:
            return QuoteCheck(False, "unknown_reference")
        if text[char_start:char_end] != quote:
            return QuoteCheck(False, "inexact_quote")
        if quote not in text:
            return QuoteCheck(False, "inexact_quote")
        if overlaps_context(text, char_start, char_end):
            return QuoteCheck(False, "context_line")
        if char_start < section["char_start"] or char_end > section["char_end"]:
            return QuoteCheck(False, "outside_section")
        work = working_text(text)
        if char_end > len(work):
            return QuoteCheck(False, "outside_working_text")
        return QuoteCheck(True, "ok")

    def find_quote(self, revision_id: str, quote: str) -> tuple[int, int] | None:
        text = self.revision_text(revision_id)
        start = text.find(quote)
        if start < 0:
            return None
        return start, start + len(quote)

    def section_for(self, revision_id: str, char_start: int) -> str | None:
        row = self._conn.execute(
            """
            SELECT section_id FROM sections
            WHERE revision_id = ? AND char_start <= ? AND char_end > ?
            ORDER BY char_start DESC
            """,
            (revision_id, char_start, char_start),
        ).fetchone()
        return None if row is None else row["section_id"]

    def add_draft(
        self,
        *,
        norm_id: str,
        revision_id: str,
        section_id: str,
        quote: str,
        char_start: int,
        char_end: int,
        norm_type: str,
        topic_id: str | None = None,
        lead_ins: list[str] | None = None,
        value: dict | None = None,
        applies_when: str = "",
    ) -> None:
        checked = self.check_quote(revision_id, section_id, quote, char_start, char_end)
        if not checked.ok:
            raise NormsError(checked.reason)
        for lead in lead_ins or []:
            if lead not in self.revision_text(revision_id):
                raise NormsError("inexact_lead_in")
        self._conn.execute(
            "INSERT INTO norms(norm_id, topic_id, current_version) VALUES (?, ?, 1)",
            (norm_id, topic_id),
        )
        self._conn.execute(
            """
            INSERT INTO norm_versions(
                norm_id, version, revision_id, section_id, char_start, char_end,
                quote, quote_sha256, lead_ins, ban_words, show_topic, shortened,
                norm_type, value_json, applies_when, state
            ) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, 0, ?, ?, ?, 'черновик')
            """,
            (
                norm_id,
                revision_id,
                section_id,
                char_start,
                char_end,
                quote,
                sha256_text(quote),
                json.dumps(lead_ins or [], ensure_ascii=False),
                norm_type,
                None if value is None else json.dumps(value, ensure_ascii=False),
                applies_when,
            ),
        )
        self._conn.commit()

    def approve(
        self,
        norm_id: str,
        *,
        actor: str,
        ban_words: str | None,
        show_topic: bool | None,
        shortened: bool = False,
    ) -> None:
        row = self._current(norm_id)
        checked = self.check_quote(
            row["revision_id"], row["section_id"], row["quote"], row["char_start"], row["char_end"]
        )
        if not checked.ok:
            raise NormsError(checked.reason)
        if row["norm_type"] == "запрет" and not (ban_words or "").strip():
            raise NormsError("Для запрета укажите слова запрета из цитаты или вводной строки")
        if ban_words:
            haystack = row["quote"] + "\n" + "\n".join(json.loads(row["lead_ins"]))
            if ban_words not in haystack:
                raise NormsError("Слова запрета должны встречаться в цитате или во вводной строке")
        if show_topic is None:
            raise NormsError("Ответьте «да» или «нет»: видно ли из ответа, к чему относится норма")
        if shortened:
            show_topic = True
        payload = "|".join(
            [row["quote"], row["lead_ins"], row["norm_type"], row["value_json"] or "", str(int(show_topic))]
        )
        self._conn.execute(
            """
            UPDATE norm_versions
            SET state = 'утверждена', ban_words = ?, show_topic = ?, shortened = ?,
                approved_by = ?, approved_at = ?, approval_sha256 = ?
            WHERE norm_id = ? AND version = ?
            """,
            (
                ban_words,
                int(show_topic),
                int(shortened),
                actor,
                _now(),
                sha256_text(payload),
                norm_id,
                row["version"],
            ),
        )
        self._conn.commit()

    def change_quote(self, norm_id: str, quote: str, char_start: int, char_end: int) -> int:
        row = self._current(norm_id)
        checked = self.check_quote(row["revision_id"], row["section_id"], quote, char_start, char_end)
        if not checked.ok:
            raise NormsError(checked.reason)
        version = int(row["version"]) + 1
        self._conn.execute(
            """
            INSERT INTO norm_versions(
                norm_id, version, revision_id, section_id, char_start, char_end,
                quote, quote_sha256, lead_ins, ban_words, show_topic, shortened,
                norm_type, value_json, applies_when, state
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, 0, ?, ?, ?, 'требует проверки')
            """,
            (
                norm_id,
                version,
                row["revision_id"],
                row["section_id"],
                char_start,
                char_end,
                quote,
                sha256_text(quote),
                row["lead_ins"],
                row["norm_type"],
                row["value_json"],
                row["applies_when"],
            ),
        )
        self._conn.execute(
            "UPDATE norms SET current_version = ? WHERE norm_id = ?",
            (version, norm_id),
        )
        topic = self._conn.execute(
            "SELECT topic_id FROM norms WHERE norm_id = ?",
            (norm_id,),
        ).fetchone()
        if topic and topic["topic_id"]:
            self._conn.execute(
                "UPDATE decisions SET state = 'устарело' WHERE topic_id = ? AND state = 'действует'",
                (topic["topic_id"],),
            )
            self._conn.execute(
                "UPDATE topics SET state = 'очередь' WHERE topic_id = ?",
                (topic["topic_id"],),
            )
        self._conn.commit()
        return version

    def add_topic(self, topic_id: str, title: str) -> None:
        self._conn.execute(
            "INSERT INTO topics(topic_id, title, state) VALUES (?, ?, 'очередь')",
            (topic_id, title),
        )
        self._conn.commit()

    def add_decision(self, decision_id: str, topic_id: str, kind: str, norm_versions: list, actor: str) -> None:
        self._conn.execute(
            """
            INSERT INTO decisions(
                decision_id, topic_id, kind, norm_versions, state, decided_by, decided_at
            ) VALUES (?, ?, ?, ?, 'действует', ?, ?)
            """,
            (decision_id, topic_id, kind, json.dumps(norm_versions), actor, _now()),
        )
        self._conn.execute(
            "UPDATE topics SET state = 'решено' WHERE topic_id = ?",
            (topic_id,),
        )
        self._conn.commit()

    def topic_state(self, topic_id: str) -> str:
        row = self._conn.execute(
            "SELECT state FROM topics WHERE topic_id = ?",
            (topic_id,),
        ).fetchone()
        if row is None:
            raise NormsError("Предмет не найден")
        return row["state"]

    def decision_state(self, decision_id: str) -> str:
        row = self._conn.execute(
            "SELECT state FROM decisions WHERE decision_id = ?",
            (decision_id,),
        ).fetchone()
        if row is None:
            raise NormsError("Решение не найдено")
        return row["state"]

    def norms_for_answer(self, product_id: str) -> list[sqlite3.Row]:
        return list(
            self._conn.execute(
                """
                SELECT norm_versions.*
                FROM norm_versions
                JOIN norms ON norms.norm_id = norm_versions.norm_id
                  AND norms.current_version = norm_versions.version
                JOIN revisions ON revisions.revision_id = norm_versions.revision_id
                JOIN documents ON documents.document_id = revisions.document_id
                WHERE documents.product_id = ?
                  AND revisions.state = 'действует'
                  AND norm_versions.state = 'утверждена'
                """,
                (product_id,),
            )
        )

    def _current(self, norm_id: str) -> sqlite3.Row:
        row = self._conn.execute(
            """
            SELECT norm_versions.*
            FROM norm_versions
            JOIN norms ON norms.norm_id = norm_versions.norm_id
              AND norms.current_version = norm_versions.version
            WHERE norm_versions.norm_id = ?
            """,
            (norm_id,),
        ).fetchone()
        if row is None:
            raise NormsError("Норма не найдена")
        return row

    def _log(self, action: str, detail: str) -> None:
        self._conn.execute(
            "INSERT INTO review_log(at, actor, action, detail) VALUES (?, 'system', ?, ?)",
            (_now(), action, detail),
        )

    def log_review(self, actor: str, action: str, detail: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO review_log(at, actor, action, detail) VALUES (?, ?, ?, ?)",
                (_now(), actor, action, detail),
            )
            self._conn.commit()
