"""Перенос карточек Q-A в черновики и предложения формулировок. Без утверждения."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from assistant_api.norms.forms import normalize_form
from assistant_api.norms.markup import markup_working_text
from assistant_api.norms.store import NormsStore
from assistant_api.settings import PROJECT_ROOT

REVISION_ID = "al-3u-m6-to-v3"
DB_PATH = PROJECT_ROOT / "data" / "norms.db"
QA_PATH = PROJECT_ROOT / "assistant_api" / "data" / "qa" / "qa_base.yaml"
OVERLAP_PATH = PROJECT_ROOT / "assistant_api" / "data" / "qa" / "review_log.jsonl"
REPORT_PATH = PROJECT_ROOT / "reports" / "stage3_transfer.json"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_cards() -> list[dict]:
    data = yaml.safe_load(QA_PATH.read_text(encoding="utf-8"))
    return list(data["records"])


def section_scope(source: list[str], sections: list) -> set[str]:
    chosen: set[str] = set()
    titles = [(row["section_id"], row["title"]) for row in sections]
    for ref in source:
        label = str(ref).strip()
        if label.startswith("Раздел 4"):
            chosen.add(titles[0][0])
            continue
        start = None
        for index, (section_id, title) in enumerate(titles):
            if title.startswith(label):
                start = index
                break
        if start is None:
            continue
        chosen.add(titles[start][0])
        for section_id, title in titles[start + 1 :]:
            if title[:1].isdigit():
                break
            chosen.add(section_id)
    return chosen


def candidates(store: NormsStore, text: str, scope: set[str]) -> list[dict]:
    sections = {
        row["section_id"]: row
        for row in store._conn.execute(
            "SELECT section_id, char_start, char_end FROM sections WHERE revision_id = ?",
            (REVISION_ID,),
        )
    }
    found: dict[str, dict] = {}
    markup = markup_working_text(text)
    for span in markup.spans:
        if span.kind not in {"item", "sentence"}:
            continue
        section_id = _section_at(sections, span.start)
        if section_id not in scope:
            continue
        found[span.text] = {
            "quote": span.text,
            "start": span.start,
            "end": span.end,
            "section_id": section_id,
            "lead_ins": [
                lead.text
                for lead in markup.lead_ins()
                if lead.start in span.lead_in_starts
            ],
        }
    for row in store._conn.execute(
        """
        SELECT v.quote, v.char_start, v.char_end, v.section_id, v.lead_ins
        FROM norm_versions v
        JOIN norms n ON n.norm_id = v.norm_id AND n.current_version = v.version
        WHERE v.revision_id = ? AND v.state != 'отклонена'
        """,
        (REVISION_ID,),
    ):
        if row["section_id"] not in scope:
            continue
        found.setdefault(
            row["quote"],
            {
                "quote": row["quote"],
                "start": row["char_start"],
                "end": row["char_end"],
                "section_id": row["section_id"],
                "lead_ins": json.loads(row["lead_ins"] or "[]"),
            },
        )
    return list(found.values())


def _section_at(sections: dict, pos: int) -> str | None:
    hit = None
    for section_id, row in sections.items():
        if row["char_start"] <= pos < row["char_end"]:
            hit = section_id
    return hit


def match_card(card: dict, pool: list[dict]) -> tuple[list[dict], list[str]]:
    facts = [str(item) for item in (card.get("facts") or []) if str(item).strip()]
    missing = []
    selected: dict[str, dict] = {}
    for fact in facts:
        needle = fact.casefold().replace("ё", "е")
        hits = [
            item
            for item in pool
            if needle in item["quote"].casefold().replace("ё", "е")
        ]
        if card["id"] == "qa020":
            hits = [item for item in hits if "потол" in item["quote"].casefold()]
        if not hits:
            missing.append(fact)
            continue
        for item in hits:
            selected[item["quote"]] = item
    return list(selected.values()), missing


def existing_norm(store: NormsStore, quote: str):
    return store._conn.execute(
        """
        SELECT n.norm_id, n.topic_id, v.state
        FROM norm_versions v
        JOIN norms n ON n.norm_id = v.norm_id AND n.current_version = v.version
        WHERE v.quote = ? AND v.state != 'отклонена'
        """,
        (quote,),
    ).fetchone()


def ensure_tables(store: NormsStore) -> None:
    store._conn.execute(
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
    store._conn.commit()


def next_ids(store: NormsStore) -> tuple[int, int]:
    norm = store._conn.execute(
        "SELECT norm_id FROM norms WHERE norm_id LIKE 'n-d-%' ORDER BY norm_id DESC LIMIT 1"
    ).fetchone()
    topic = store._conn.execute(
        "SELECT topic_id FROM topics WHERE topic_id LIKE 't-d-%' ORDER BY topic_id DESC LIMIT 1"
    ).fetchone()
    norm_n = 0 if norm is None else int(norm["norm_id"].rsplit("-", 1)[-1])
    topic_n = 0 if topic is None else int(topic["topic_id"].rsplit("-", 1)[-1])
    return norm_n, topic_n


def overlap_hints() -> list[dict]:
    seen = {}
    for line in OVERLAP_PATH.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("phase") != "done" or not row.get("overlap_key") or not row.get("decision"):
            continue
        seen[row["overlap_key"]] = {
            "overlap_key": row["overlap_key"],
            "decision": row["decision"],
            "note": row.get("note") or "",
            "by": row.get("by") or "",
        }
    return list(seen.values())


def transfer(store: NormsStore, apply: bool) -> dict:
    before = file_sha256(QA_PATH)
    text = store.revision_text(REVISION_ID)
    sections = store._conn.execute(
        "SELECT section_id, title, char_start, char_end FROM sections ORDER BY char_start"
    ).fetchall()
    cards = load_cards()
    forms = 0
    created = []
    linked = []
    missing = []
    proposals = []
    norm_n, topic_n = next_ids(store)
    if apply:
        ensure_tables(store)
    for card in cards:
        scope = section_scope(card.get("source") or [], sections)
        pool = candidates(store, text, scope)
        matched, lost = match_card(card, pool)
        if lost or not matched:
            missing.append({"card": card["id"], "facts": lost or card.get("facts")})
        topic_ids = []
        for item in matched:
            row = existing_norm(store, item["quote"])
            if row is not None:
                topic_ids.append(row["topic_id"])
                linked.append({"card": card["id"], "norm_id": row["norm_id"], "quote": item["quote"]})
                continue
            norm_n += 1
            topic_n += 1
            norm_id = f"n-d-{norm_n:04d}"
            topic_id = f"t-d-{topic_n:04d}"
            created.append({"card": card["id"], "norm_id": norm_id, "quote": item["quote"]})
            topic_ids.append(topic_id)
            if apply:
                store.add_topic(topic_id, item["quote"][:120])
                store.add_draft(
                    norm_id=norm_id,
                    revision_id=REVISION_ID,
                    section_id=item["section_id"],
                    quote=item["quote"],
                    char_start=item["start"],
                    char_end=item["end"],
                    norm_type="требование",
                    topic_id=topic_id,
                    lead_ins=item["lead_ins"],
                )
        texts = [card["question"], *(card.get("paraphrases") or [])]
        forms += len(texts)
        for index, phrase in enumerate(texts):
            proposals.append(
                {
                    "form_id": f"{card['id']}-{index}",
                    "card_id": card["id"],
                    "text": phrase,
                    "normalized": normalize_form(phrase),
                    "topic_ids": sorted(set(topic_ids)),
                }
            )
    conflicts = []
    by_norm: dict[str, set[tuple[str, ...]]] = {}
    for item in proposals:
        by_norm.setdefault(item["normalized"], set()).add(tuple(item["topic_ids"]))
    for normalized, groups in by_norm.items():
        if len(groups) > 1:
            conflicts.append(normalized)
    hints = overlap_hints()
    if apply:
        for item in proposals:
            store._conn.execute(
                """
                INSERT OR REPLACE INTO form_proposals(
                    form_id, card_id, text, normalized, topic_ids, state
                ) VALUES (?, ?, ?, ?, ?, 'предложение')
                """,
                (
                    item["form_id"],
                    item["card_id"],
                    item["text"],
                    item["normalized"],
                    json.dumps(item["topic_ids"], ensure_ascii=False),
                ),
            )
        store._conn.commit()
        store.log_review(
            "перенос",
            "card_transfer",
            json.dumps(
                {"created": len(created), "linked": len(linked), "forms": forms, "hints": len(hints)},
                ensure_ascii=False,
            ),
        )
        for hint in hints:
            store.log_review("перенос", "overlap_hint", json.dumps(hint, ensure_ascii=False))
    after = file_sha256(QA_PATH)
    if after != before:
        raise SystemExit("qa_base.yaml изменился")
    report = {
        "cards": len(cards),
        "forms": forms,
        "created": created,
        "linked": len(linked),
        "missing": missing,
        "conflicts": conflicts,
        "hints": len(hints),
        "qa_sha256": after,
        "applied": apply,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    store = NormsStore(DB_PATH)
    try:
        report = transfer(store, apply=args.apply)
    finally:
        store.close()
    print("карточек", report["cards"], "формулировок", report["forms"])
    print("новых черновиков", len(report["created"]), "связей с нормами", report["linked"])
    print("без цитаты", len(report["missing"]), "конфликтов формулировок", len(report["conflicts"]))
    print("подсказок по парам", report["hints"])
    for item in report["created"]:
        print(item["card"], item["norm_id"], item["quote"][:100])
    for item in report["missing"]:
        print("нет цитаты", item["card"], item["facts"])
    return 1 if report["missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
