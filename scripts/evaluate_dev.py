"""Замер цели DEV 5.12 п. 3. H1 и H2 не запускаются."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.accounting import SpendAccounting
from assistant_api.chroma_client import open_chroma
from assistant_api.context import RequestContext
from assistant_api.llm_client import ProxyAPIClient
from assistant_api.normalization.canonicalizer import require_morph
from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
from assistant_api.qa_layer.matcher import decide
from assistant_api.qa_layer.query_text import embedding_text
from assistant_api.qa_layer.store import QAStore
from assistant_api.request_log import RequestLog
from assistant_api.settings import PROJECT_ROOT, load_settings

KB_VERSION = "7f27c1309807"
HYBRID_MAX = 0.25


def _group(record_id: str | None, records: dict) -> str | None:
    if not record_id:
        return None
    record = records.get(record_id) or {}
    return record.get("answer_group") or record_id


def _correct(winner_id: str | None, expected_id: str, records: dict) -> bool:
    return bool(winner_id) and _group(winner_id, records) == _group(expected_id, records)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", choices=("canonical", "raw"), default="canonical")
    args = parser.parse_args()
    settings = load_settings(cli_overrides={"QA_LAYER_ENABLED": "true"})
    require_morph()
    try:
        with ProcessLock(settings.data_dir(), "eval"):
            return _run(settings, args)
    except DataDirectoryLocked as exc:
        print(exc)
        return 75


def _run(settings, args) -> int:
    cases = yaml.safe_load(
        (PROJECT_ROOT / "assistant_api" / "data" / "qa" / "qa_dev.yaml").read_text(encoding="utf-8")
    )["questions"]
    request_log = RequestLog(settings)
    client = ProxyAPIClient(settings, accounting=SpendAccounting(settings, request_log))
    chroma = open_chroma(settings.resolve_path("CHROMA_DIR"))
    store_host = SimpleNamespace(client=chroma)
    store = QAStore(settings, store_host, KB_VERSION)
    from assistant_api.qa_layer.runtime import QARuntime

    runtime = QARuntime(settings, store_host, KB_VERSION)
    records = {record["id"]: record for record in runtime.records}
    rows = []
    for index, case in enumerate(cases, 1):
        context = RequestContext(request_no=index, session_id=f"dev:{case['id']}", source="eval")
        request_log.create_request(context, case["question"])
        memory = DialogMemory(settings)
        nq = normalize_query(
            case["question"],
            memory,
            llm_client=None,
            kb_version=KB_VERSION,
            settings=settings,
        )
        query = nq.standalone if args.query == "raw" else embedding_text(nq.standalone, settings)
        hits = store.query(
            query,
            lambda text, request_uuid=context.request_uuid: list(
                client.embed(
                    text,
                    kind="embed_qa",
                    request_uuid=request_uuid,
                    origin="eval",
                ).response.data[0].embedding
            ),
            getattr(settings, "QA_VECTOR_QUERY_K", 60),
        )
        dist = {}
        for hit in hits:
            qid = hit["qa_id"]
            distance = hit["distance"] if hit["distance"] is not None else 1.0
            dist[qid] = min(dist.get(qid, 1.0), distance)
        decision = decide(nq, runtime.records, dist, settings)
        nearest_id = min(dist, key=lambda qid: (dist[qid], qid)) if dist else None
        nearest_d = dist.get(nearest_id) if nearest_id else None
        winner_id = decision.qa_id or ((decision.candidates[0] or {}).get("qa_id") if decision.candidates else None)
        winner_ok = _correct(winner_id, case["expected_qa_id"], records)
        in_band = decision.d1 is not None and decision.d1 <= HYBRID_MAX
        nearest_foreign = bool(nearest_id) and not _correct(nearest_id, case["expected_qa_id"], records)
        rows.append(
            {
                "id": case["id"],
                "question": case["question"],
                "expected_qa_id": case["expected_qa_id"],
                "expected_decision": case["expected_decision"],
                "winner": winner_id,
                "d1": None if decision.d1 is None else round(float(decision.d1), 4),
                "nearest": nearest_id,
                "nearest_d": None if nearest_d is None else round(float(nearest_d), 4),
                "winner_correct": winner_ok,
                "winner_correct_in_band": winner_ok and in_band,
                "nearest_foreign_in_band": nearest_foreign and in_band,
                "reason": decision.reason,
                "embedding_text": query,
            }
        )
        request_log.finalize(
            context,
            {
                "status": "ok",
                "answer": "",
                "answer_source": "none",
                "normalized": nq,
                "qa_id": decision.qa_id,
                "kb_version": KB_VERSION,
            },
        )
    hit = sum(1 for row in rows if row["winner_correct_in_band"])
    foreign = sum(1 for row in rows if row["nearest_foreign_in_band"])
    share = hit / len(rows) if rows else 0.0
    achieved = share >= 0.90 and foreign <= 2
    report = {
        "set": "qa_dev.yaml",
        "n": len(rows),
        "winner_correct_in_band": hit,
        "share": round(share, 4),
        "nearest_foreign_in_band": foreign,
        "goal_achieved": achieved,
        "kb_version": KB_VERSION,
        "embedding_model": settings.EMBEDDING_MODEL,
        "rows": rows,
    }
    out_dir = PROJECT_ROOT / "reports" / "qa"
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = "" if args.query == "canonical" else "_raw"
    (out_dir / f"dev_stage4{suffix}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Цель DEV 5.12 п. 3",
        "",
        f"- Набор: `qa_dev.yaml`, {len(rows)} вопросов. H1 и H2 не использовались.",
        f"- Победитель rerank — верная запись и `d1 <= 0,25`: {hit}/{len(rows)} ({share:.1%}). Порог цели: 90%.",
        f"- Ближайшая запись чужая при `d1 <= 0,25`: {foreign} из {len(rows)}. Порог цели: не более 2.",
        f"- Цель: {'достигнута' if achieved else 'не достигнута'}.",
        "- Пороги, веса 0,7/0,3 и модель эмбеддингов не менялись. Индекс Q-A не пересобирался.",
        "",
        "## Вопросы вне цели",
        "",
    ]
    misses = [row for row in rows if not row["winner_correct_in_band"] or row["nearest_foreign_in_band"]]
    if not misses:
        lines.append("Нет.")
    else:
        for row in misses:
            lines.append(
                f"- {row['id']}: ожидалась {row['expected_qa_id']}, победитель {row['winner']}, "
                f"d1={row['d1']}, ближайшая {row['nearest']} ({row['nearest_d']})."
            )
    (out_dir / f"dev_stage4{suffix}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"winner_correct_in_band={hit}/{len(rows)} foreign={foreign} achieved={achieved}")
    return 0 if achieved else 2


if __name__ == "__main__":
    raise SystemExit(main())

