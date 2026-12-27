"""Данные и действия экранной формы. Решение пишется только при совпадении версии."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from assistant_api.norms.answer import render_norms
from assistant_api.norms.store import NormsError, NormsStore
from assistant_api.norms.text import working_text
from assistant_api.settings import PROJECT_ROOT

REVIEWERS_PATH = PROJECT_ROOT / "assistant_api" / "data" / "qa" / "reviewers.yaml"

DECISIONS = (
    "совпадают",
    "допустимы разные значения",
    "разные условия",
    "разные предметы",
    "ошибка записи",
    "отложено",
)


def reviewers() -> list[str]:
    data = yaml.safe_load(REVIEWERS_PATH.read_text(encoding="utf-8")) or {}
    return [row["name"] for row in data.get("reviewers") or [] if row.get("name")]


def _require_actor(actor: str, comment: str) -> None:
    if actor not in reviewers():
        raise NormsError("Проверяющий не выбран из списка")
    if not (comment or "").strip():
        raise NormsError("Нужен комментарий")


class NormsForm:
    def __init__(self, store: NormsStore) -> None:
        self.store = store

    def queue(self, product: str = "", document: str = "", kind: str = "", state: str = "") -> list[dict]:
        rows = self._queue_rows()
        if product:
            rows = [row for row in rows if row["product_id"] == product]
        if document:
            rows = [row for row in rows if row["document_id"] == document]
        if kind:
            rows = [row for row in rows if row["kind"] == kind]
        if state:
            rows = [row for row in rows if row["state"] == state]
        order = {"запрет": 0, "расхождение": 1, "норма": 2, "дубль": 3, "устарело": 4, "пробел": 5}
        rows.sort(key=lambda row: (order.get(row["kind"], 9), row["title"]))
        return rows

    def topic(self, topic_id: str) -> dict:
        norms = [self._norm_view(row) for row in self._norms_of_topic(topic_id)]
        if not norms:
            raise NormsError("Предмет не найден")
        decision = self._active_decision(topic_id)
        differing = _differing_fields(norms)
        return {
            "topic_id": topic_id,
            "title": norms[0]["topic_title"],
            "state": "не рассмотрено" if decision is None else decision["kind"],
            "stamp": self.topic_stamp(topic_id),
            "norms": norms,
            "differing": differing,
            "columns": len({row["document_id"] for row in norms}),
            "preview": render_norms(norms, None if decision is None else decision["kind"]),
            "history": self._history(topic_id),
        }

    def norm(self, norm_id: str) -> dict:
        row = self._norm_view(self.store._current(norm_id))
        section = self.store._conn.execute(
            "SELECT title, path, char_start, char_end FROM sections WHERE section_id = ?",
            (row["section_id"],),
        ).fetchone()
        text = self.store.revision_text(row["revision_id"])
        row["section_text"] = text[section["char_start"] : section["char_end"]] if section else ""
        row["section_offset"] = section["char_start"] if section else 0
        row["preview"] = render_norms([row], "совпадают")
        row["stamp"] = str(row["version"])
        return row

    def documents(self) -> list[dict]:
        result = []
        revisions = self.store._conn.execute(
            """
            SELECT revisions.*, documents.title, documents.product_id, documents.document_id
            FROM revisions
            JOIN documents ON documents.document_id = revisions.document_id
            ORDER BY documents.title, revisions.label
            """
        ).fetchall()
        for revision in revisions:
            work = working_text(revision["text"])
            covered = self._covered_chars(revision["revision_id"])
            result.append(
                {
                    "document_id": revision["document_id"],
                    "title": revision["title"],
                    "revision_id": revision["revision_id"],
                    "label": revision["label"],
                    "state": revision["state"],
                    "sha256": revision["file_sha256"],
                    "working_tokens": revision["working_tokens"],
                    "coverage": 0 if not work else round(covered / max(len(work), 1), 3),
                    "uncovered": self._uncovered(revision["revision_id"]),
                }
            )
        return result

    def publication(self) -> dict:
        blockers = self._blockers()
        current = self.store._conn.execute(
            "SELECT * FROM publications WHERE state = 'действует' ORDER BY created_at DESC"
        ).fetchone()
        drafts = self.store._conn.execute(
            """
            SELECT COUNT(*) AS n FROM norm_versions
            JOIN norms ON norms.norm_id = norm_versions.norm_id
              AND norms.current_version = norm_versions.version
            WHERE norm_versions.state != 'утверждена'
            """
        ).fetchone()["n"]
        open_topics = 0
        for topic in self.store._conn.execute("SELECT topic_id, state FROM topics"):
            if topic["state"] != "решено" and len(self._norms_of_topic(topic["topic_id"])) > 1:
                open_topics += 1
        return {
            "blockers": blockers,
            "drafts": drafts,
            "open_discrepancies": open_topics,
            "incomplete": drafts > 0 or bool(self._any_uncovered()),
            "current": None if current is None else dict(current),
            "can_publish": not blockers,
        }

    def save_decision(
        self,
        *,
        topic_id: str,
        kind: str,
        basis: str,
        actor: str,
        stamp: str,
    ) -> dict:
        _require_actor(actor, basis)
        if kind not in DECISIONS:
            raise NormsError("Неизвестное решение")
        if stamp != self.topic_stamp(topic_id):
            raise NormsError("Запись уже изменена в другой вкладке")
        norms = self._norms_of_topic(topic_id)
        if not norms:
            raise NormsError("Предмет не найден")
        for row in norms:
            checked = self.store.check_quote(
                row["revision_id"], row["section_id"], row["quote"], row["char_start"], row["char_end"]
            )
            if not checked.ok:
                raise NormsError("Цитата не найдена")
        versions = [[row["norm_id"], row["version"]] for row in norms]
        decision_id = f"d-{topic_id}-{stamp}"
        with self.store._lock:
            self.store._conn.execute(
                "UPDATE decisions SET state = 'отменено' WHERE topic_id = ? AND state = 'действует'",
                (topic_id,),
            )
            self.store._conn.execute(
                """
                INSERT INTO decisions(
                    decision_id, topic_id, kind, norm_versions, state, decided_by, decided_at
                ) VALUES (?, ?, ?, ?, 'действует', ?, datetime('now'))
                """,
                (decision_id, topic_id, kind, json.dumps(versions), actor),
            )
            self.store._conn.execute(
                "UPDATE topics SET state = 'решено' WHERE topic_id = ?",
                (topic_id,),
            )
            separated = []
            if kind == "разные предметы":
                separated = self._move_to_own_topics(norms)
            self.store._conn.commit()
        self.store.log_review(actor, "decision", json.dumps({"topic_id": topic_id, "kind": kind, "basis": basis}, ensure_ascii=False))
        if separated:
            return {
                "separated": True,
                "topic_id": topic_id,
                "state": kind,
                "topics": separated,
            }
        return self.topic(topic_id)

    def repair_separated_topics(self) -> int:
        """Уже сохранённое решение «разные предметы» разводит нормы по своим предметам."""
        moved = 0
        decisions = self.store._conn.execute(
            """
            SELECT topic_id, norm_versions FROM decisions
            WHERE kind = 'разные предметы' AND state = 'действует'
            """
        ).fetchall()
        with self.store._lock:
            for decision in decisions:
                versions = json.loads(decision["norm_versions"])
                norms = []
                for norm_id, _version in versions:
                    row = self.store._conn.execute(
                        "SELECT topic_id FROM norms WHERE norm_id = ?",
                        (norm_id,),
                    ).fetchone()
                    if row is not None and row["topic_id"] == decision["topic_id"]:
                        norms.append(self.store._current(norm_id))
                if len(norms) > 1:
                    self._move_to_own_topics(norms)
                    moved += len(norms)
            if moved:
                self.store._conn.commit()
        return moved

    def _move_to_own_topics(self, norms) -> list[dict]:
        created = []
        for row in norms:
            section = self.store._conn.execute(
                "SELECT title FROM sections WHERE section_id = ?",
                (row["section_id"],),
            ).fetchone()
            title = section["title"] if section and section["title"] else row["quote"]
            new_id = f"{row['norm_id']}-topic"
            self.store._conn.execute(
                "INSERT OR IGNORE INTO topics(topic_id, title, state) VALUES (?, ?, 'очередь')",
                (new_id, title),
            )
            self.store._conn.execute(
                "UPDATE norms SET topic_id = ? WHERE norm_id = ?",
                (new_id, row["norm_id"]),
            )
            created.append({"norm_id": row["norm_id"], "topic_id": new_id, "title": title})
        return created

    def approve_norm(self, *, norm_id: str, actor: str, comment: str, stamp: str, ban_words: str, show_topic: str) -> dict:
        _require_actor(actor, comment)
        current = self.store._current(norm_id)
        if stamp != str(current["version"]):
            raise NormsError("Запись уже изменена в другой вкладке")
        if show_topic not in ("да", "нет"):
            raise NormsError("Ответьте «да» или «нет»: видно ли из ответа, к чему относится норма")
        self.store.approve(
            norm_id,
            actor=actor,
            ban_words=ban_words or None,
            show_topic=show_topic == "нет",
            shortened=bool(current["shortened"]),
        )
        self.store.log_review(actor, "approve", json.dumps({"norm_id": norm_id, "comment": comment}, ensure_ascii=False))
        return self.norm(norm_id)

    def reject_norm(self, *, norm_id: str, actor: str, comment: str, stamp: str) -> dict:
        _require_actor(actor, comment)
        current = self.store._current(norm_id)
        if stamp != str(current["version"]):
            raise NormsError("Запись уже изменена в другой вкладке")
        with self.store._lock:
            self.store._conn.execute(
                "UPDATE norm_versions SET state = 'отклонена' WHERE norm_id = ? AND version = ?",
                (norm_id, current["version"]),
            )
            self.store._conn.commit()
        self.store.log_review(actor, "reject", json.dumps({"norm_id": norm_id, "comment": comment}, ensure_ascii=False))
        return self.norm(norm_id)

    def save_norm(self, *, norm_id: str, actor: str, comment: str, stamp: str, quote: str, topic_id: str, lead_ins: list[str], ban_words: str) -> dict:
        _require_actor(actor, comment)
        current = self.store._current(norm_id)
        if stamp != str(current["version"]):
            raise NormsError("Запись уже изменена в другой вкладке")
        found = self.store.find_quote(current["revision_id"], quote)
        if found is None:
            raise NormsError("Цитата не найдена")
        section = self.store.section_for(current["revision_id"], found[0])
        if section is None:
            raise NormsError("Такого пункта в руководстве нет")
        if quote != current["quote"]:
            self.store.change_quote(norm_id, quote, found[0], found[1])
        with self.store._lock:
            version = self.store._current(norm_id)["version"]
            self.store._conn.execute(
                "UPDATE norms SET topic_id = ? WHERE norm_id = ?",
                (topic_id or None, norm_id),
            )
            self.store._conn.execute(
                """
                UPDATE norm_versions
                SET lead_ins = ?, ban_words = ?, section_id = ?, state = 'требует проверки',
                    show_topic = NULL, approved_by = NULL, approved_at = NULL
                WHERE norm_id = ? AND version = ?
                """,
                (json.dumps(lead_ins, ensure_ascii=False), ban_words or None, section, norm_id, version),
            )
            self.store._conn.commit()
        self.store.log_review(actor, "edit", json.dumps({"norm_id": norm_id, "comment": comment}, ensure_ascii=False))
        return self.norm(norm_id)

    def split_norm(self, *, norm_id: str, actor: str, comment: str, stamp: str, parts: list[str]) -> dict:
        _require_actor(actor, comment)
        current = self.store._current(norm_id)
        if stamp != str(current["version"]):
            raise NormsError("Запись уже изменена в другой вкладке")
        cleaned = [part.strip() for part in parts if part.strip()]
        if len(cleaned) < 2:
            raise NormsError("Для разделения нужны две части")
        created = []
        for index, part in enumerate(cleaned, start=1):
            if part not in current["quote"]:
                raise NormsError("Часть не входит в исходную цитату")
            found = self.store.find_quote(current["revision_id"], part)
            if found is None:
                raise NormsError("Цитата не найдена")
            new_id = f"{norm_id}-{index}"
            self.store.add_draft(
                norm_id=new_id,
                revision_id=current["revision_id"],
                section_id=current["section_id"],
                quote=part,
                char_start=found[0],
                char_end=found[1],
                norm_type=current["norm_type"],
                topic_id=self._topic_of(norm_id),
                lead_ins=json.loads(current["lead_ins"]),
            )
            created.append(new_id)
        leftover = current["quote"]
        for part in cleaned:
            leftover = leftover.replace(part, "", 1)
        self.reject_norm(norm_id=norm_id, actor=actor, comment=comment, stamp=stamp)
        self.store.log_review(actor, "split", json.dumps({"norm_id": norm_id, "created": created}, ensure_ascii=False))
        return {"created": created, "leftover": leftover.strip()}

    def merge_norms(self, *, norm_id: str, other_id: str, actor: str, comment: str, stamp: str) -> dict:
        _require_actor(actor, comment)
        current = self.store._current(norm_id)
        other = self.store._current(other_id)
        if stamp != str(current["version"]):
            raise NormsError("Запись уже изменена в другой вкладке")
        if current["quote"] != other["quote"]:
            raise NormsError("Объединить можно только одинаковые цитаты")
        self.reject_norm(norm_id=other_id, actor=actor, comment=comment, stamp=str(other["version"]))
        self.store.log_review(actor, "merge", json.dumps({"kept": norm_id, "merged": other_id}, ensure_ascii=False))
        return self.norm(norm_id)

    def publish(self, *, actor: str, comment: str) -> dict:
        _require_actor(actor, comment)
        blockers = self._blockers()
        if blockers:
            raise NormsError("Публикация заблокирована")
        approved = self._approved_payload()
        publication_id = f"p-{len(approved)}-{self.topic_stamp('all')}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}"
        body = json.dumps(approved, ensure_ascii=False)
        with self.store._lock:
            try:
                self.store._conn.execute("BEGIN")
                self.store._conn.execute(
                    "UPDATE publications SET state = 'заменена' WHERE state = 'действует'"
                )
                self.store._conn.execute(
                    """
                    INSERT INTO publications(publication_id, created_at, state, snapshot_sha256)
                    VALUES (?, datetime('now'), 'действует', ?)
                    """,
                    (publication_id, str(len(body))),
                )
                self.store._conn.execute(
                    "CREATE TABLE IF NOT EXISTS publication_snapshots (publication_id TEXT PRIMARY KEY, body TEXT NOT NULL)"
                )
                self.store._conn.execute(
                    "INSERT INTO publication_snapshots(publication_id, body) VALUES (?, ?)",
                    (publication_id, body),
                )
                self.store._conn.commit()
            except Exception:
                self.store._conn.rollback()
                raise
        self.store.log_review(actor, "publish", comment)
        return self.publication()

    def rollback(self, *, actor: str, comment: str) -> dict:
        _require_actor(actor, comment)
        rows = self.store._conn.execute(
            "SELECT publication_id FROM publications ORDER BY created_at DESC"
        ).fetchall()
        if len(rows) < 2:
            raise NormsError("Предыдущей публикации нет")
        with self.store._lock:
            self.store._conn.execute(
                "UPDATE publications SET state = 'заменена' WHERE publication_id = ?",
                (rows[0]["publication_id"],),
            )
            self.store._conn.execute(
                "UPDATE publications SET state = 'действует' WHERE publication_id = ?",
                (rows[1]["publication_id"],),
            )
            self.store._conn.commit()
        self.store.log_review(actor, "rollback", comment)
        return self.publication()

    def formulations(self, pending_only: bool = True) -> list[dict]:
        self._ensure_proposals()
        rows = self.store._conn.execute(
            """
            SELECT form_id, card_id, text, topic_ids, state
            FROM form_proposals
            ORDER BY card_id, form_id
            """
        ).fetchall()
        result = []
        for row in rows:
            if pending_only and row["state"] != "предложение":
                continue
            topic_ids = json.loads(row["topic_ids"])
            result.append(
                {
                    "form_id": row["form_id"],
                    "card_id": row["card_id"],
                    "text": row["text"],
                    "state": row["state"],
                    "topics": len(topic_ids),
                }
            )
        return result

    def formulation(self, form_id: str) -> dict:
        self._ensure_proposals()
        row = self._proposal(form_id)
        topic_ids = json.loads(row["topic_ids"])
        topics = []
        for topic_id in topic_ids:
            title = self.store._conn.execute(
                "SELECT title FROM topics WHERE topic_id = ?",
                (topic_id,),
            ).fetchone()
            quotes = [item["quote"] for item in self._norms_of_topic(topic_id)]
            topics.append(
                {
                    "topic_id": topic_id,
                    "title": title["title"] if title else topic_id,
                    "quotes": quotes,
                }
            )
        return {
            "form_id": row["form_id"],
            "card_id": row["card_id"],
            "text": row["text"],
            "state": row["state"],
            "stamp": self._formulation_stamp(row),
            "topics": topics,
        }

    def confirm_formulation(
        self,
        *,
        form_id: str,
        topic_ids: list[str],
        actor: str,
        comment: str,
        stamp: str,
    ) -> dict:
        _require_actor(actor, comment)
        self._ensure_proposals()
        row = self._proposal(form_id)
        if stamp != self._formulation_stamp(row):
            raise NormsError("Запись уже изменена в другой вкладке")
        if row["state"] != "предложение":
            raise NormsError("Эта формулировка уже рассмотрена")
        proposed = set(json.loads(row["topic_ids"]))
        kept = []
        for topic_id in topic_ids:
            if topic_id not in proposed:
                raise NormsError("Можно оставить только предложенный предмет")
            if topic_id not in kept:
                kept.append(topic_id)
        if not kept:
            raise NormsError("Оставьте хотя бы один предмет")
        kept_json = json.dumps(sorted(kept), ensure_ascii=False)
        conflict = self.store._conn.execute(
            """
            SELECT topic_ids FROM question_forms
            WHERE normalized = ? AND topic_ids != ?
            """,
            (row["normalized"], kept_json),
        ).fetchone()
        if conflict is not None:
            raise NormsError("Такая же формулировка уже указывает на другие предметы")
        product = self.store._conn.execute(
            "SELECT product_id FROM documents LIMIT 1"
        ).fetchone()
        with self.store._lock:
            self.store._conn.execute(
                """
                INSERT OR REPLACE INTO question_forms(
                    form_id, text, normalized, topic_ids, product_id
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    row["form_id"],
                    row["text"],
                    row["normalized"],
                    kept_json,
                    product["product_id"] if product else "",
                ),
            )
            self.store._conn.execute(
                "UPDATE form_proposals SET topic_ids = ?, state = 'утверждена' WHERE form_id = ?",
                (kept_json, form_id),
            )
            self.store._conn.commit()
        self.store.log_review(
            actor,
            "formulation",
            json.dumps({"form_id": form_id, "topic_ids": kept, "comment": comment}, ensure_ascii=False),
        )
        return self.formulation(form_id)

    def reject_formulation(self, *, form_id: str, actor: str, comment: str, stamp: str) -> dict:
        _require_actor(actor, comment)
        self._ensure_proposals()
        row = self._proposal(form_id)
        if stamp != self._formulation_stamp(row):
            raise NormsError("Запись уже изменена в другой вкладке")
        if row["state"] != "предложение":
            raise NormsError("Эта формулировка уже рассмотрена")
        with self.store._lock:
            self.store._conn.execute(
                "UPDATE form_proposals SET state = 'отклонена' WHERE form_id = ?",
                (form_id,),
            )
            self.store._conn.commit()
        self.store.log_review(
            actor,
            "formulation_reject",
            json.dumps({"form_id": form_id, "comment": comment}, ensure_ascii=False),
        )
        return {"form_id": form_id, "state": "отклонена"}

    def _ensure_proposals(self) -> None:
        self.store._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS form_proposals (
                form_id TEXT PRIMARY KEY,
                card_id TEXT NOT NULL,
                text TEXT NOT NULL,
                normalized TEXT NOT NULL,
                topic_ids TEXT NOT NULL,
                state TEXT NOT NULL
            )
            """
        )
        self.store._conn.commit()

    def _proposal(self, form_id: str):
        row = self.store._conn.execute(
            "SELECT * FROM form_proposals WHERE form_id = ?",
            (form_id,),
        ).fetchone()
        if row is None:
            raise NormsError("Формулировка не найдена")
        return row

    def _formulation_stamp(self, row) -> str:
        return row["state"] + "|" + row["topic_ids"]

    def topic_stamp(self, topic_id: str) -> str:
        if topic_id == "all":
            rows = self.store._conn.execute(
                "SELECT norm_id, current_version FROM norms ORDER BY norm_id"
            ).fetchall()
        else:
            rows = self.store._conn.execute(
                "SELECT norm_id, current_version FROM norms WHERE topic_id = ? ORDER BY norm_id",
                (topic_id,),
            ).fetchall()
        return ",".join(f"{row['norm_id']}:{row['current_version']}" for row in rows)

    def _queue_rows(self) -> list[dict]:
        rows: list[dict] = []
        norms = self.store._conn.execute(
            """
            SELECT norm_versions.*, norms.topic_id, documents.document_id, documents.product_id,
                   documents.title AS document_title, topics.title AS topic_title
            FROM norm_versions
            JOIN norms ON norms.norm_id = norm_versions.norm_id
              AND norms.current_version = norm_versions.version
            JOIN revisions ON revisions.revision_id = norm_versions.revision_id
            JOIN documents ON documents.document_id = revisions.document_id
            LEFT JOIN topics ON topics.topic_id = norms.topic_id
            WHERE norm_versions.state != 'отклонена'
            """
        ).fetchall()
        for row in norms:
            if row["state"] != "утверждена":
                rows.append(
                    {
                        "kind": "запрет" if row["norm_type"] == "запрет" else "норма",
                        "id": row["norm_id"],
                        "title": row["topic_title"] or row["norm_id"],
                        "reason": "норма ещё не утверждена",
                        "state": row["state"],
                        "product_id": row["product_id"],
                        "document_id": row["document_id"],
                        "values": row["quote"],
                        "documents": row["document_title"],
                    }
                )
        topics = self.store._conn.execute("SELECT topic_id, title, state FROM topics").fetchall()
        for topic in topics:
            group = self._norms_of_topic(topic["topic_id"])
            if len(group) > 1 and topic["state"] != "решено":
                rows.append(
                    {
                        "kind": "расхождение",
                        "id": topic["topic_id"],
                        "title": topic["title"],
                        "reason": "у предмета несколько норм, решение не принято",
                        "state": topic["state"],
                        "product_id": "",
                        "document_id": "",
                        "values": " | ".join(item["quote"] for item in group),
                        "documents": "",
                    }
                )
            stale = self.store._conn.execute(
                "SELECT decision_id FROM decisions WHERE topic_id = ? AND state = 'устарело'",
                (topic["topic_id"],),
            ).fetchone()
            if stale:
                rows.append(
                    {
                        "kind": "устарело",
                        "id": topic["topic_id"],
                        "title": topic["title"],
                        "reason": "решение устарело после изменения нормы",
                        "state": "устарело",
                        "product_id": "",
                        "document_id": "",
                        "values": "",
                        "documents": "",
                    }
                )
        titles: dict[str, list[str]] = {}
        for topic in topics:
            titles.setdefault(topic["title"].casefold(), []).append(topic["topic_id"])
        for title, ids in titles.items():
            if len(ids) > 1:
                rows.append(
                    {
                        "kind": "дубль",
                        "id": ids[0],
                        "title": title,
                        "reason": "возможный дубль предмета",
                        "state": "очередь",
                        "product_id": "",
                        "document_id": "",
                        "values": ", ".join(ids),
                        "documents": "",
                    }
                )
        for document in self.documents():
            for gap in document["uncovered"][:20]:
                rows.append(
                    {
                        "kind": "пробел",
                        "id": document["revision_id"],
                        "title": document["title"],
                        "reason": "место документа не вошло в норму",
                        "state": "не рассмотрено",
                        "product_id": "",
                        "document_id": document["document_id"],
                        "values": gap,
                        "documents": document["title"],
                    }
                )
        return rows

    def _norms_of_topic(self, topic_id: str) -> list:
        return list(
            self.store._conn.execute(
                """
                SELECT norm_versions.*
                FROM norm_versions
                JOIN norms ON norms.norm_id = norm_versions.norm_id
                  AND norms.current_version = norm_versions.version
                WHERE norms.topic_id = ? AND norm_versions.state != 'отклонена'
                ORDER BY norm_versions.norm_id
                """,
                (topic_id,),
            )
        )

    def _norm_view(self, row) -> dict:
        meta = self.store._conn.execute(
            """
            SELECT documents.title AS document_title, documents.document_id, documents.product_id,
                   revisions.label AS revision_label, sections.title AS section_title,
                   topics.title AS topic_title, norms.topic_id
            FROM revisions
            JOIN documents ON documents.document_id = revisions.document_id
            LEFT JOIN sections ON sections.section_id = ?
            LEFT JOIN norms ON norms.norm_id = ?
            LEFT JOIN topics ON topics.topic_id = norms.topic_id
            WHERE revisions.revision_id = ?
            """,
            (row["section_id"], row["norm_id"], row["revision_id"]),
        ).fetchone()
        value = json.loads(row["value_json"]) if row["value_json"] else None
        value_text = ""
        if value:
            value_text = f"{value.get('operator', '')} {value.get('number', '')} {value.get('unit', '')}".strip()
        return {
            "norm_id": row["norm_id"],
            "version": row["version"],
            "topic_id": None if meta is None else meta["topic_id"],
            "topic_title": "" if meta is None else (meta["topic_title"] or ""),
            "document_id": "" if meta is None else meta["document_id"],
            "document_title": "" if meta is None else meta["document_title"],
            "product_id": "" if meta is None else meta["product_id"],
            "revision_id": row["revision_id"],
            "revision_label": "" if meta is None else meta["revision_label"],
            "section_id": row["section_id"],
            "section_title": "" if meta is None else (meta["section_title"] or ""),
            "quote": row["quote"],
            "char_start": row["char_start"],
            "char_end": row["char_end"],
            "lead_ins": json.loads(row["lead_ins"]),
            "ban_words": row["ban_words"] or "",
            "show_topic": None if row["show_topic"] is None else bool(row["show_topic"]),
            "norm_type": row["norm_type"],
            "value": value_text,
            "operator": "" if not value else value.get("operator", ""),
            "unit": "" if not value else value.get("unit", ""),
            "number": None if not value else value.get("number"),
            "applies_when": row["applies_when"],
            "state": row["state"],
        }

    def _active_decision(self, topic_id: str):
        return self.store._conn.execute(
            "SELECT * FROM decisions WHERE topic_id = ? AND state = 'действует'",
            (topic_id,),
        ).fetchone()

    def _history(self, topic_id: str) -> list[dict]:
        rows = self.store._conn.execute(
            "SELECT kind, state, decided_by, decided_at FROM decisions WHERE topic_id = ? ORDER BY decided_at",
            (topic_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def _topic_of(self, norm_id: str) -> str | None:
        row = self.store._conn.execute(
            "SELECT topic_id FROM norms WHERE norm_id = ?",
            (norm_id,),
        ).fetchone()
        return None if row is None else row["topic_id"]

    def _covered_chars(self, revision_id: str) -> int:
        rows = self.store._conn.execute(
            """
            SELECT char_start, char_end FROM norm_versions
            JOIN norms ON norms.norm_id = norm_versions.norm_id
              AND norms.current_version = norm_versions.version
            WHERE revision_id = ? AND state != 'отклонена'
            """,
            (revision_id,),
        ).fetchall()
        covered = set()
        for row in rows:
            covered.update(range(row["char_start"], row["char_end"]))
        return len(covered)

    def _uncovered(self, revision_id: str) -> list[str]:
        text = working_text(self.store.revision_text(revision_id))
        rows = self.store._conn.execute(
            """
            SELECT char_start, char_end FROM norm_versions
            JOIN norms ON norms.norm_id = norm_versions.norm_id
              AND norms.current_version = norm_versions.version
            WHERE revision_id = ? AND state != 'отклонена'
            """,
            (revision_id,),
        ).fetchall()
        covered = set()
        for row in rows:
            covered.update(range(row["char_start"], row["char_end"]))
        gaps = []
        for line_start, line in _content_lines(text):
            if line.startswith("Контекст:"):
                continue
            span = range(line_start, line_start + len(line))
            if any(index not in covered for index in span) and line.strip():
                gaps.append(line.strip())
        return gaps

    def _any_uncovered(self) -> bool:
        return any(document["uncovered"] for document in self.documents())

    def _blockers(self) -> list[str]:
        blockers = []
        rows = self.store._conn.execute(
            """
            SELECT norm_versions.*
            FROM norm_versions
            JOIN norms ON norms.norm_id = norm_versions.norm_id
              AND norms.current_version = norm_versions.version
            WHERE norm_versions.state = 'утверждена'
            """
        ).fetchall()
        for row in rows:
            checked = self.store.check_quote(
                row["revision_id"], row["section_id"], row["quote"], row["char_start"], row["char_end"]
            )
            if not checked.ok:
                blockers.append(f"неверная цитата {row['norm_id']}")
            for lead in json.loads(row["lead_ins"]):
                if lead not in self.store.revision_text(row["revision_id"]):
                    blockers.append(f"неверная вводная строка {row['norm_id']}")
            if row["norm_type"] == "запрет" and not (row["ban_words"] or "").strip():
                blockers.append(f"запрет без слов запрета {row['norm_id']}")
            if row["show_topic"] is None:
                blockers.append(f"нет ответа по Н-12 {row['norm_id']}")
        active = self.store._conn.execute(
            """
            SELECT document_id, COUNT(*) AS n FROM revisions
            WHERE state = 'действует' GROUP BY document_id HAVING n > 1
            """
        ).fetchall()
        if active:
            blockers.append("две действующие редакции")
        forms = self.store._conn.execute(
            "SELECT normalized, topic_ids FROM question_forms"
        ).fetchall()
        seen: dict[str, str] = {}
        for form in forms:
            previous = seen.get(form["normalized"])
            if previous is not None and previous != form["topic_ids"]:
                blockers.append("одинаковая формулировка для разных предметов")
            seen[form["normalized"]] = form["topic_ids"]
        return blockers

    def _approved_payload(self) -> list[dict]:
        rows = self.store._conn.execute(
            """
            SELECT norm_versions.norm_id, norm_versions.version, norm_versions.quote
            FROM norm_versions
            JOIN norms ON norms.norm_id = norm_versions.norm_id
              AND norms.current_version = norm_versions.version
            WHERE norm_versions.state = 'утверждена'
            """
        ).fetchall()
        return [dict(row) for row in rows]


def _differing_fields(norms: list[dict]) -> list[str]:
    if len(norms) < 2:
        return []
    fields = []
    for name in ("value", "unit", "operator", "applies_when"):
        values = {str(row.get(name) or "") for row in norms}
        if len(values) > 1:
            fields.append(name)
    return fields


def _content_lines(text: str) -> list[tuple[int, str]]:
    rows = []
    offset = 0
    for line in text.split("\n"):
        rows.append((offset, line))
        offset += len(line) + 1
    return rows
