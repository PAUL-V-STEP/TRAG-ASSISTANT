"""Путь ответа по утверждённым нормам. Модель подключается снаружи."""

from __future__ import annotations

import json

from assistant_api.errors import AccountingUnavailableError, BudgetLimitError, PaidCallsBlockedError
from assistant_api.norms.answer import render_norms
from assistant_api.norms.forms import normalize_form
from assistant_api.norms.markup import markup_working_text
from assistant_api.norms.repeats import RepeatStore
from assistant_api.norms.store import NormsStore
from assistant_api.norms.text import overlaps_context, working_text
from assistant_api.norms.tokens import count_tokens

OFF_TOPIC = (
    "Этот вопрос не относится к техническому обслуживанию автолифта АЛ 3У-М6. "
    "Я отвечаю только по руководству по техническому обслуживанию этого изделия."
)
NOT_FOUND = "В документах не найдено"
UNAVAILABLE = "Ответ временно недоступен"
TOPIC = (
    "Вопрос об автолифте АЛ 3У-М6, его шасси, узлах, обслуживании, безопасности или документах."
)
RULE_VERSION = "1.5.8"


class PathError(Exception):
    pass


class NormPath:
    def __init__(self, store: NormsStore, repeats: RepeatStore | None = None) -> None:
        self.store = store
        self.repeats = repeats

    def answer(
        self,
        question: str,
        *,
        call1=None,
        call2=None,
        product_id: str = "al-3u-m6",
        execution: str = "",
        conditions: str = "",
        named_document: str = "",
        volume_tokens: int | None = None,
        index_version: str = "",
        model: str = "",
        prompt_version: str = "",
        write_repeat: bool = True,
    ) -> dict:
        journal = {
            "rag_called": False,
            "call1": False,
            "call2": False,
            "embed_norms": False,
            "outcome": "",
            "sources": [],
            "repeat": False,
            "rejected": [],
            "passed_norms": 0,
            "passed_tokens": 0,
            "step7_tokens": 0,
            "section_search": False,
            "model_calls": 0,
        }
        text = (question or "").strip()
        if not text:
            journal["outcome"] = "стоп-правило"
            return self._result("Уточните вопрос.", journal, [])
        missing = self._missing_document(named_document)
        if missing:
            journal["outcome"] = "стоп-правило"
            return self._result(missing, journal, [])

        publication_id = self.publication_id()
        norms = self.published_norms(product_id=product_id, execution=execution, named_document=named_document)
        complete = self.document_complete()
        working = self.working_text()

        if self.repeats is not None and publication_id:
            key = self.repeats.key(
                text,
                product_id=product_id,
                execution=execution,
                conditions=conditions,
                document_id=named_document,
                publication_id=publication_id,
                index_version=index_version,
                model=model,
                prompt_version=prompt_version,
                rule_version=RULE_VERSION,
            )
            hit = self.repeats.get(key)
            if hit is not None:
                rows = [row for row in norms if [row["norm_id"], row["version"]] in hit["norm_versions"]]
                journal["outcome"] = "точный повтор"
                journal["sources"] = ["повтор"]
                return self._result(self._render(rows), journal, rows)

        accepted: list[dict] = []
        open_parts: list[str] = []
        off_parts: list[str] = []
        closed_parts: list[str] = []
        topics = self.formulation_topics(text, product_id)
        if topics is not None:
            accepted = self._topic_norms(norms, topics, conditions)
            journal["sources"].append("формулировка")
            if complete:
                journal["outcome"] = "утверждённая формулировка"
                return self._checked(accepted, journal, text, write_repeat=False)
            open_parts = [text]
        else:
            passed, tokens, embed = self.select_norms(norms, volume_tokens)
            journal["passed_norms"] = len(passed)
            journal["passed_tokens"] = tokens
            journal["embed_norms"] = embed
            if passed and call1 is not None:
                journal["call1"] = True
                journal["model_calls"] += 1
                try:
                    parsed = call1(text, passed)
                except (AccountingUnavailableError, BudgetLimitError, PaidCallsBlockedError):
                    raise
                except Exception:
                    journal["outcome"] = "технический сбой"
                    return self._result(UNAVAILABLE, journal, [])
                accepted, open_parts, off_parts, rejected, whole_off, broken = self._accept_call1(
                    parsed, passed, norms, product_id, execution, conditions, named_document
                )
                journal["rejected"].extend(rejected)
                if broken:
                    accepted, open_parts, off_parts, whole_off = [], [text], [], False
                all_passed = len(passed) == len(norms) and bool(norms)
                if whole_off and not accepted and complete and all_passed:
                    journal["outcome"] = "не по теме"
                    return self._result(OFF_TOPIC, journal, [])
                if whole_off and (not complete or not all_passed or accepted):
                    open_parts = [text]
                    off_parts = []
                    whole_off = False
                if accepted:
                    closed_parts = [text] if not open_parts and not off_parts else []
            elif not passed:
                open_parts = [text]
            else:
                open_parts = [text]

        if accepted:
            accepted = self._expand_topics(norms, accepted, conditions)

        need_rag = (not complete) or bool(open_parts) or (not accepted and not off_parts)
        if need_rag:
            if call2 is None:
                journal["outcome"] = "технический сбой"
                return self._result(UNAVAILABLE, journal, [])
            journal["call2"] = True
            journal["rag_called"] = True
            journal["model_calls"] += 1
            journal["step7_tokens"] = count_tokens(working)
            journal["section_search"] = False
            rag_parts = [text] if not complete else (open_parts or [text])
            try:
                parsed = call2(rag_parts, working)
            except (AccountingUnavailableError, BudgetLimitError, PaidCallsBlockedError):
                raise
            except Exception:
                journal["outcome"] = "технический сбой"
                return self._result(UNAVAILABLE, journal, [])
            extra, rag_off, unapproved = self._accept_call2(
                parsed, norms, rag_parts, off_parts, closed_parts, complete
            )
            for row in extra:
                if row.get("norm_id") and row["norm_id"] not in {item.get("norm_id") for item in accepted}:
                    accepted.append(row)
                elif not row.get("norm_id"):
                    accepted.append(row)
            if extra:
                accepted = self._expand_topics(norms, accepted, conditions)
            off_parts.extend(item for item in rag_off if item not in off_parts)
            if unapproved:
                journal["sources"].append("цитата")

        if journal["model_calls"] > 2:
            journal["outcome"] = "технический сбой"
            return self._result(UNAVAILABLE, journal, [])

        if off_parts and (accepted or open_parts):
            journal["outcome"] = "часть вопроса не по теме"
            body = self._render(accepted) if accepted else ""
            named = "; ".join(off_parts)
            answer = (body + "\n" if body else "") + "Не относится к автолифту АЛ 3У-М6: " + named
            return self._result(answer, journal, accepted)
        if off_parts and not accepted:
            journal["outcome"] = "не по теме"
            return self._result(OFF_TOPIC, journal, [])
        if not accepted:
            if not journal["rag_called"]:
                journal["outcome"] = "технический сбой"
                return self._result(UNAVAILABLE, journal, [])
            journal["outcome"] = "не найдено"
            return self._result(NOT_FOUND, journal, [])

        if "нормы" not in journal["sources"] and "формулировка" not in journal["sources"]:
            journal["sources"].append("нормы")
        if topics is not None and complete:
            journal["outcome"] = "утверждённая формулировка"
        elif journal["rag_called"] and open_parts:
            journal["outcome"] = "частичное покрытие"
        elif journal["call1"] and not journal["rag_called"]:
            journal["outcome"] = "полное покрытие"
        elif journal["rag_called"]:
            journal["outcome"] = "частичное покрытие" if open_parts else "подходящих норм нет"
        else:
            journal["outcome"] = "полное покрытие"
        allow_repeat = (
            write_repeat
            and complete
            and not off_parts
            and not any(row.get("unapproved") or row.get("partial") for row in accepted)
            and journal["outcome"] in {"полное покрытие", "частичное покрытие", "подходящих норм нет"}
            and not open_parts
        )
        if journal["outcome"] == "частичное покрытие" and open_parts:
            allow_repeat = False
        return self._checked(accepted, journal, text, write_repeat=allow_repeat, product_id=product_id,
                             execution=execution, conditions=conditions, named_document=named_document,
                             publication_id=publication_id, index_version=index_version, model=model,
                             prompt_version=prompt_version)

    def publication_id(self) -> str:
        row = self.store._conn.execute(
            "SELECT publication_id FROM publications WHERE state = 'действует' ORDER BY created_at DESC"
        ).fetchone()
        return "" if row is None else row["publication_id"]

    def published_norms(
        self,
        *,
        product_id: str = "al-3u-m6",
        execution: str = "",
        named_document: str = "",
    ) -> list[dict]:
        publication_id = self.publication_id()
        if not publication_id:
            return []
        snap = self.store._conn.execute(
            "SELECT body FROM publication_snapshots WHERE publication_id = ?",
            (publication_id,),
        ).fetchone()
        if snap is None:
            return []
        wanted = {(item["norm_id"], item["version"]) for item in json.loads(snap["body"])}
        rows = self.store._conn.execute(
            """
            SELECT norm_versions.*, norms.topic_id, topics.title AS topic_title,
                   documents.title AS document_title, documents.document_id,
                   documents.product_id, documents.execution, revisions.label AS revision_label,
                   sections.title AS section_title
            FROM norm_versions
            JOIN norms ON norms.norm_id = norm_versions.norm_id
            JOIN topics ON topics.topic_id = norms.topic_id
            JOIN revisions ON revisions.revision_id = norm_versions.revision_id
            JOIN documents ON documents.document_id = revisions.document_id
            LEFT JOIN sections ON sections.section_id = norm_versions.section_id
            WHERE revisions.state = 'действует'
            """
        ).fetchall()
        result = []
        for row in rows:
            if (row["norm_id"], row["version"]) not in wanted:
                continue
            if row["product_id"] != product_id:
                continue
            if execution and row["execution"] and row["execution"] != execution:
                continue
            if named_document and row["document_id"] != named_document and row["document_title"] != named_document:
                continue
            item = dict(row)
            item["lead_ins"] = json.loads(row["lead_ins"] or "[]")
            item["value"] = json.loads(row["value_json"]) if row["value_json"] else None
            result.append(item)
        return result

    def formulation_topics(self, question: str, product_id: str = "al-3u-m6") -> list[str] | None:
        key = normalize_form(question)
        rows = self.store._conn.execute(
            "SELECT normalized, topic_ids, product_id FROM question_forms"
        ).fetchall()
        matched = [
            json.loads(row["topic_ids"])
            for row in rows
            if row["normalized"] == key and row["product_id"] == product_id
        ]
        if not matched:
            return None
        if any(item != matched[0] for item in matched):
            return None
        return list(matched[0])

    def document_complete(self) -> bool:
        revisions = self.store._conn.execute(
            "SELECT revision_id, text FROM revisions WHERE state = 'действует'"
        ).fetchall()
        if not revisions:
            return False
        published = {(row["norm_id"], row["version"]) for row in self.published_norms()}
        for revision in revisions:
            text = working_text(revision["text"])
            markup = markup_working_text(revision["text"])
            covered = []
            rows = self.store._conn.execute(
                """
                SELECT norm_id, version, char_start, char_end, lead_ins
                FROM norm_versions
                WHERE revision_id = ?
                """,
                (revision["revision_id"],),
            ).fetchall()
            lead_texts = set()
            for row in rows:
                if (row["norm_id"], row["version"]) not in published:
                    continue
                covered.append((row["char_start"], row["char_end"]))
                lead_texts.update(json.loads(row["lead_ins"] or "[]"))
            for span in markup.spans:
                if span.kind == "lead_in":
                    if span.text not in lead_texts and not _covered(span.start, span.end, covered):
                        return False
                    continue
                if not _covered(span.start, span.end, covered):
                    return False
            if not text:
                return False
        return True

    def working_text(self) -> str:
        row = self.store._conn.execute(
            "SELECT text FROM revisions WHERE state = 'действует' ORDER BY revision_id"
        ).fetchone()
        return "" if row is None else working_text(row["text"])

    def section_titles(self) -> list[str]:
        rows = self.store._conn.execute(
            """
            SELECT sections.title FROM sections
            JOIN revisions ON revisions.revision_id = sections.revision_id
            WHERE revisions.state = 'действует'
            ORDER BY sections.char_start
            """
        ).fetchall()
        return [row["title"] for row in rows]

    def select_norms(self, norms: list[dict], volume_tokens: int | None) -> tuple[list[dict], int, bool]:
        if not norms:
            return [], 0, False
        packed = self._pack_text(norms)
        total = count_tokens(packed)
        if volume_tokens is None or total <= volume_tokens:
            return list(norms), total, False
        chosen: list[dict] = []
        used = 0
        by_topic: dict[str, list[dict]] = {}
        for row in norms:
            by_topic.setdefault(row["topic_id"], []).append(row)
        for topic_rows in by_topic.values():
            piece = self._pack_text(topic_rows)
            cost = count_tokens(piece)
            if chosen and used + cost > volume_tokens:
                break
            chosen.extend(topic_rows)
            used += cost
        return chosen, used, True

    def _pack_text(self, norms: list[dict]) -> str:
        lines = []
        for row in norms:
            lead = " ".join(row.get("lead_ins") or [])
            lines.append(f"{row['topic_id']} {row['norm_id']} {lead} {row['quote']}".strip())
        return "\n".join(lines)

    def _accept_call1(self, parsed, passed, norms, product_id, execution, conditions, named_document):
        if not isinstance(parsed, dict):
            return [], ["вопрос"], [], ["структура"], False, True
        if parsed.get("off_topic") is True:
            return [], [], [], [], True, False
        parts = parsed.get("parts")
        if not isinstance(parts, list) or not parts:
            return [], ["вопрос"], [], ["структура"], False, True
        passed_ids = {row["norm_id"] for row in passed}
        by_id = {row["norm_id"]: row for row in norms}
        accepted = []
        opened = []
        off_parts = []
        rejected = []
        for part in parts:
            if not isinstance(part, dict) or not str(part.get("text") or "").strip():
                return [], ["вопрос"], [], ["структура"], False, True
            text = str(part.get("text") or "")
            status = part.get("status")
            if status == "off_topic":
                off_parts.append(text)
                continue
            if status != "closed":
                opened.append(text)
                continue
            topic_id = part.get("topic_id")
            chosen = []
            for norm_id in part.get("norm_ids") or []:
                row = by_id.get(norm_id)
                reason = self._reject_reason(
                    row, norm_id, passed_ids, topic_id, product_id, execution, conditions, named_document
                )
                if reason:
                    rejected.append(f"{norm_id}:{reason}")
                    continue
                chosen.append(row)
            if not chosen:
                opened.append(text)
                continue
            for row in chosen:
                if row["norm_id"] not in {item["norm_id"] for item in accepted}:
                    accepted.append(row)
        return accepted, opened, off_parts, rejected, False, False

    def _reject_reason(self, row, norm_id, passed_ids, topic_id, product_id, execution, conditions, named_document):
        if row is None:
            return "нет в публикации"
        if norm_id not in passed_ids:
            return "вне списка"
        if row["topic_id"] != topic_id:
            return "другой предмет"
        if row["product_id"] != product_id:
            return "другое изделие"
        if execution and row.get("execution") and row["execution"] != execution:
            return "другое исполнение"
        if named_document and row["document_id"] != named_document and row["document_title"] != named_document:
            return "другой документ"
        applies = row.get("applies_when") or ""
        if conditions and applies and conditions not in applies and applies not in conditions:
            return "другое условие"
        return ""

    def _accept_call2(self, parsed, norms, open_parts, already_off, closed_parts, complete):
        if not isinstance(parsed, dict):
            return [], [], False
        by_id = {row["norm_id"]: row for row in norms}
        accepted = []
        off_parts = []
        unapproved = False
        blocked = set(already_off) | set(closed_parts)
        for part in parsed.get("parts") or []:
            if not isinstance(part, dict):
                continue
            text = str(part.get("text") or "")
            if text in blocked and complete:
                continue
            if part.get("status") == "off_topic":
                if text:
                    off_parts.append(text)
                continue
            for norm_id in part.get("norm_ids") or []:
                row = by_id.get(norm_id)
                if row is not None and part.get("part"):
                    accepted.append(row)
            quote = str(part.get("quote") or "")
            if not quote:
                continue
            if not part.get("part"):
                continue
            placed = self._place_quote(quote, norms)
            if placed is None:
                continue
            accepted.extend(placed)
            if any(item.get("unapproved") or item.get("partial") for item in placed):
                unapproved = True
        return accepted, off_parts, unapproved

    def _place_quote(self, quote: str, norms: list[dict]) -> list[dict] | None:
        if quote.startswith("Контекст:"):
            return None
        found = self._find_quote(quote)
        if found is None:
            return None
        revision_id, start, end, expanded = found
        holders = [row for row in norms if quote in row["quote"] or expanded in row["quote"]]
        if holders:
            return holders
        overlapping = [row for row in norms if _overlaps_text(expanded, row["quote"])]
        if overlapping:
            shown = {
                "norm_id": "",
                "topic_id": overlapping[0]["topic_id"],
                "quote": expanded,
                "lead_ins": overlapping[0].get("lead_ins") or [],
                "show_topic": overlapping[0].get("show_topic"),
                "topic_title": overlapping[0].get("topic_title"),
                "document_title": overlapping[0].get("document_title"),
                "revision_label": overlapping[0].get("revision_label"),
                "section_title": overlapping[0].get("section_title"),
                "partial": True,
                "approved_part": overlapping[0]["quote"],
                "norm_type": overlapping[0].get("norm_type"),
            }
            return [shown]
        lead_ins = self._lead_ins_at(revision_id, start)
        return [
            {
                "norm_id": "",
                "topic_id": "",
                "quote": expanded,
                "lead_ins": lead_ins,
                "show_topic": 0,
                "topic_title": "",
                "document_title": "",
                "revision_label": "",
                "section_title": "",
                "unapproved": True,
                "revision_id": revision_id,
                "char_start": start,
                "char_end": end,
            }
        ]

    def _find_quote(self, quote: str) -> tuple[str, int, int, str] | None:
        rows = self.store._conn.execute(
            "SELECT revision_id, text FROM revisions WHERE state = 'действует'"
        ).fetchall()
        for row in rows:
            text = row["text"]
            start = text.find(quote)
            if start < 0 or overlaps_context(text, start, start + len(quote)):
                continue
            expanded = self._expand(text, start, start + len(quote))
            return row["revision_id"], start, start + len(quote), expanded
        return None

    def _expand(self, text: str, start: int, end: int) -> str:
        markup = markup_working_text(text)
        for span in markup.spans:
            if span.start <= start and end <= span.end:
                return span.text
        return text[start:end]

    def _lead_ins_at(self, revision_id: str, start: int) -> list[str]:
        markup = markup_working_text(self.store.revision_text(revision_id))
        for span in markup.spans:
            if span.start <= start < span.end or span.start == start:
                leads = []
                for lead_start in span.lead_in_starts:
                    lead = next((item for item in markup.lead_ins() if item.start == lead_start), None)
                    if lead:
                        leads.append(lead.text)
                return leads
        return []

    def _topic_norms(self, norms: list[dict], topics: list[str], conditions: str) -> list[dict]:
        return [row for row in norms if row["topic_id"] in topics and self._condition_ok(row, conditions)]

    def _expand_topics(self, norms: list[dict], accepted: list[dict], conditions: str) -> list[dict]:
        topics = {row["topic_id"] for row in accepted if row.get("topic_id")}
        result = list(accepted)
        seen = {row.get("norm_id") for row in result if row.get("norm_id")}
        for row in norms:
            if row["topic_id"] in topics and row["norm_id"] not in seen and self._condition_ok(row, conditions):
                result.append(row)
                seen.add(row["norm_id"])
        return result

    def _condition_ok(self, row: dict, conditions: str) -> bool:
        applies = row.get("applies_when") or ""
        if not conditions or not applies:
            return True
        return conditions in applies or applies in conditions

    def _missing_document(self, named_document: str) -> str:
        if not named_document:
            return ""
        rows = self.store._conn.execute("SELECT document_id, title, code FROM documents").fetchall()
        for row in rows:
            if named_document in {row["document_id"], row["title"], row["code"]}:
                return ""
        return f"Документа «{named_document}» нет в базе."

    def _render(self, rows: list[dict]) -> str:
        approved = [row for row in rows if not row.get("unapproved") and not row.get("partial")]
        blocks = []
        by_topic: dict[str, list[dict]] = {}
        for row in approved:
            by_topic.setdefault(row["topic_id"], []).append(row)
        for topic_rows in by_topic.values():
            decision = self._decision(topic_rows[0]["topic_id"]) if len(topic_rows) > 1 else "совпадают"
            blocks.append(render_norms(topic_rows, decision))
        text = "\n\n".join(block for block in blocks if block)
        extra = []
        for row in rows:
            if row.get("partial"):
                extra.append(row["quote"] + "\nУтверждена только часть: „" + row.get("approved_part", "") + "“")
            elif row.get("unapproved"):
                body = row["quote"]
                leads = row.get("lead_ins") or []
                prefix = "\n".join(leads)
                extra.append(((prefix + "\n") if prefix else "") + body + "\nНорма ещё не утверждена")
        if extra:
            text = (text + "\n" if text else "") + "\n".join(extra)
        return text

    def _decision(self, topic_id: str) -> str | None:
        row = self.store._conn.execute(
            "SELECT kind FROM decisions WHERE topic_id = ? AND state = 'действует' ORDER BY decided_at DESC",
            (topic_id,),
        ).fetchone()
        return None if row is None else row["kind"]

    def _checked(self, rows: list[dict], journal: dict, question: str, write_repeat: bool, **repeat_fields) -> dict:
        answer = self._render(rows)
        if not self._answer_ok(rows, answer):
            journal["outcome"] = "технический сбой"
            journal["repeat"] = False
            return self._result(UNAVAILABLE, journal, [])
        if write_repeat and self.repeats is not None and repeat_fields.get("publication_id"):
            key = self.repeats.key(
                question,
                product_id=repeat_fields.get("product_id") or "al-3u-m6",
                execution=repeat_fields.get("execution") or "",
                conditions=repeat_fields.get("conditions") or "",
                document_id=repeat_fields.get("named_document") or "",
                publication_id=repeat_fields["publication_id"],
                index_version=repeat_fields.get("index_version") or "",
                model=repeat_fields.get("model") or "",
                prompt_version=repeat_fields.get("prompt_version") or "",
                rule_version=RULE_VERSION,
            )
            versions = [[row["norm_id"], row["version"]] for row in rows if row.get("norm_id")]
            topics = sorted({row["topic_id"] for row in rows if row.get("topic_id")})
            self.repeats.put(key, topics, versions)
            journal["repeat"] = True
        return self._result(answer, journal, rows)

    def _answer_ok(self, rows: list[dict], answer: str) -> bool:
        for row in rows:
            if row.get("norm_type") == "запрет":
                words = row.get("ban_words") or ""
                if words and words not in answer:
                    return False
            quote = row.get("quote") or ""
            if quote and quote not in answer and not row.get("partial"):
                if row.get("unapproved") and quote not in answer:
                    return False
        return True

    def _result(self, answer: str, journal: dict, rows: list[dict]) -> dict:
        return {"answer": answer, "journal": journal, "norms": rows}


def _covered(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(left <= start and end <= right for left, right in spans)


def _overlaps_text(left: str, right: str) -> bool:
    return bool(left) and bool(right) and (left in right or right in left or _share(left, right))


def _share(left: str, right: str) -> bool:
    shorter, longer = (left, right) if len(left) <= len(right) else (right, left)
    for size in range(min(12, len(shorter)), 0, -1):
        for index in range(0, len(shorter) - size + 1):
            if shorter[index : index + size] in longer:
                return True
    return False


def split_answer(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    parts = []
    current = []
    size = 0
    for line in text.split("\n"):
        extra = len(line) + (1 if current else 0)
        if current and size + extra > limit:
            parts.append("\n".join(current))
            current = [line]
            size = len(line)
        else:
            current.append(line)
            size += extra
    if current:
        parts.append("\n".join(current))
    return parts
