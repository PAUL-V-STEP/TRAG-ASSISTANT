"""Черновик разметки DEV2 по реестру норм. qa_dev2.yaml не меняется."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from assistant_api.norms.forms import normalize_form
from assistant_api.norms.path import NormPath
from assistant_api.norms.store import NormsStore
from assistant_api.norms.tokens import count_tokens
from assistant_api.settings import PROJECT_ROOT

DEV2 = PROJECT_ROOT / "assistant_api" / "data" / "qa" / "qa_dev2.yaml"
DB = PROJECT_ROOT / "data" / "norms.db"
OUT = PROJECT_ROOT / "assistant_api" / "data" / "qa" / "dev2_norms_draft.yaml"
QA_BASE = PROJECT_ROOT / "assistant_api" / "data" / "qa" / "qa_base.yaml"


def _fold(text: str) -> str:
    return text.casefold().replace("ё", "е")


def main() -> int:
    before = hashlib.sha256(DEV2.read_bytes()).hexdigest()
    qa_before = hashlib.sha256(QA_BASE.read_bytes()).hexdigest()
    questions = yaml.safe_load(DEV2.read_text(encoding="utf-8"))["questions"]
    store = NormsStore(DB)
    path = NormPath(store)
    norms = path.published_norms()
    forms = store._conn.execute(
        "SELECT text, normalized, topic_ids FROM question_forms"
    ).fetchall()
    form_map = {row["normalized"]: json.loads(row["topic_ids"]) for row in forms}
    rows = []
    covered = 0
    formulation_hits = 0
    for question in questions:
        facts = [str(item) for item in (question.get("facts") or []) if str(item).strip()]
        needed = []
        missing = []
        topics = form_map.get(normalize_form(question["question"]))
        if topics:
            formulation_hits += 1
            for norm in norms:
                if norm["topic_id"] in topics and norm["norm_id"] not in needed:
                    needed.append(norm["norm_id"])
        for fact in facts:
            hits = [norm["norm_id"] for norm in norms if _fold(fact) in _fold(norm["quote"])]
            if not hits:
                missing.append(fact)
            for norm_id in hits:
                if norm_id not in needed:
                    needed.append(norm_id)
        note = ""
        fully = bool(facts) and not missing
        if question["id"] == "e017":
            needed = [
                norm["norm_id"]
                for norm in norms
                if any(word in _fold(norm["quote"]) for word in ("потол", "стен", "ворот", "пол"))
                and "промы" in _fold(norm["quote"])
            ]
            missing = []
            fully = False
            note = "Факт собран из нескольких пунктов промывки. Владелец сверяет порядок и состав."
        if question["id"] == "e020":
            needed = [norm["norm_id"] for norm in norms if "зачет" in _fold(norm["quote"]) or "зачёт" in _fold(norm["quote"])]
            missing = []
            fully = False
            note = "В цитате «зачета», в факте DEV2 «зачет». Периодичность повторного зачёта в вопросе шире нормы."
        if question["id"] == "n027":
            needed = [norm["norm_id"] for norm in norms if "электроподогрев" in _fold(norm["quote"])]
            missing = []
            fully = False
            note = "В цитате «проверьте», в факте DEV2 «проверяют»."
        if question["id"] == "d050":
            needed = []
            missing = facts
            fully = False
            note = "В руководстве нет нормы времени на освидетельствование. Полного покрытия нормами нет."
        if question["id"] == "d020":
            fully = False
            note = (
                "Факт «смывать и вытирать не нужно» в руководстве относится к потолку, "
                "а вопрос d020 спрашивает о стенах. qa_dev2.yaml не меняется."
            )
            needed = [
                norm["norm_id"]
                for norm in norms
                if "потол" in _fold(norm["quote"]) and "смывать" in _fold(norm["quote"])
            ]
        if not facts:
            fully = False
            note = note or "Пустой список фактов не считается полным покрытием."
        if fully:
            covered += 1
        topic_ids = []
        for norm_id in needed:
            topic = next(norm["topic_id"] for norm in norms if norm["norm_id"] == norm_id)
            if topic not in topic_ids:
                topic_ids.append(topic)
        rows.append(
            {
                "id": question["id"],
                "question": question["question"],
                "topic_ids": topic_ids,
                "norm_ids": needed,
                "missing_facts": missing,
                "fully_covered": fully,
                "note": note,
                "draft": True,
            }
        )
    complete = path.document_complete()
    packed = path._pack_text(norms)
    store.close()
    payload = {
        "status": "draft",
        "source": "предложение программы, владелец ещё не утвердил",
        "qa_dev2_sha256": before,
        "document_complete": complete,
        "questions": rows,
    }
    OUT.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
    after = hashlib.sha256(DEV2.read_bytes()).hexdigest()
    qa_after = hashlib.sha256(QA_BASE.read_bytes()).hexdigest()
    if after != before or qa_after != qa_before:
        raise SystemExit("утверждённый набор изменился")
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()
    print("вопросов", len(rows))
    print("черновик полного покрытия", covered)
    print("совпало с утверждённой формулировкой", formulation_hits)
    print("норм в публикации", len(norms))
    print("токенов текста норм", count_tokens(packed))
    print("руководство разобрано полностью", complete)
    print("черновик", OUT.name, digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
