"""Один прогон DEV для сравнения подсказок qa_confirm и выбора полосы."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.context import RequestContext
from assistant_api.normalization.canonicalizer import require_morph
from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.process_lock import ProcessLock
from assistant_api.qa_layer.facts import facts_found
from assistant_api.qa_layer.holdout import classify_direct
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import PROJECT_ROOT, load_settings

CONFIRM_REASONS = {
    "confirmed",
    "confirmed_wide",
    "confirm_intent",
    "confirm_scope",
    "confirm_switch",
    "confirm_other",
    "confirm_reject",
    "confirm_unavailable",
    "intent_mismatch",
    "slot_extra",
    "query_number",
}


def _group(record_id: str | None, records: dict) -> str | None:
    if not record_id:
        return None
    record = records.get(record_id) or {}
    return record.get("answer_group") or record_id


def _same(left: str | None, right: str | None, records: dict) -> bool:
    return bool(left) and bool(right) and _group(left, records) == _group(right, records)


def _forms(record: dict) -> list[str]:
    return [record.get("question") or "", *(record.get("paraphrases") or [])]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--variant", choices=("v1", "v2"), required=True)
    parser.add_argument("--run", type=int, required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    require_morph()
    settings = load_settings(
        cli_overrides={
            "QA_LAYER_ENABLED": "true",
            "QA_MODE": "full",
            "QA_REQUIRE_VERIFIED": "true",
            "QA_DIRECT_MODE": "confirmed",
            "QA_CONFIRM_SHOW_MATCHED": "true" if args.variant == "v2" else "false",
            "QA_CONFIRM_BAND_MAX_DISTANCE": "0.40",
            "EXACT_CACHE_ENABLED": "false",
            "SEMANTIC_CACHE_ENABLED": "false",
            "CHUNKER_VERSION": "2",
        }
    )
    cases = yaml.safe_load(settings.resolve_path("QA_DEV_FILE").read_text(encoding="utf-8"))["questions"]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with ProcessLock(settings.data_dir(), "eval"):
        pipeline = RAGPipeline(settings=settings)
        records = {record["id"]: record for record in pipeline.qa.records}
        groups = {rid: (record.get("answer_group") or rid) for rid, record in records.items()}
        rows = []
        for index, case in enumerate(cases, 1):
            context = RequestContext(
                request_no=index,
                session_id=f"dev-ab:{args.variant}:{args.run}:{case['id']}",
                source="eval",
                memory=DialogMemory(settings),
            )
            if pipeline.request_log:
                pipeline.request_log.create_request(context, case["question"])
            nq = normalize_query(
                case["question"],
                context.memory,
                llm_client=pipeline.llm_client,
                kb_version=pipeline.kb_version,
                settings=settings,
                request_uuid=context.request_uuid,
                origin="eval",
            )
            decision = pipeline.qa.lookup(
                nq,
                request_uuid=context.request_uuid,
                origin="eval",
                llm_client=pipeline.llm_client,
            )
            expected_id = case.get("expected_qa_id")
            expected_decision = case.get("expected_decision")
            answer = ""
            if decision.decision == "direct" and decision.record:
                answer = decision.record.get("answer") or ""
            factual = facts_found(case.get("facts") or [], answer) if decision.decision == "direct" else False
            false_direct, _over = classify_direct(
                decision.decision,
                decision.qa_id,
                expected_decision,
                expected_id,
                factual,
                groups,
            )
            decision_correct = decision.decision == expected_decision and (
                expected_decision == "none" or _same(decision.qa_id, expected_id, records)
            )
            top = decision.candidates[: int(settings.QA_CONFIRM_TOP_K)]
            expected_candidate = next(
                (item for item in top if _same(item.get("qa_id"), expected_id, records)),
                None,
            )
            matched = []
            for item in top:
                record = records.get(item.get("qa_id")) or {}
                forms = _forms(record)
                index_m = item.get("matched_index")
                text = forms[index_m] if isinstance(index_m, int) and 0 <= index_m < len(forms) else None
                matched.append(
                    {
                        "qa_id": item.get("qa_id"),
                        "matched_vid": item.get("matched_vid"),
                        "matched_kind": item.get("matched_kind"),
                        "matched_text": text,
                    }
                )
            reason = decision.reason
            confirm_called = reason in CONFIRM_REASONS or decision.confirm_scope is not None
            rows.append(
                {
                    "id": case["id"],
                    "question": case["question"],
                    "expected_decision": expected_decision,
                    "expected_qa_id": expected_id,
                    "decision": decision.decision,
                    "qa_id": decision.qa_id,
                    "d1": decision.d1,
                    "reason": reason,
                    "confirm_called": confirm_called,
                    "confirm_qa_id": decision.confirm_qa_id,
                    "confirm_scope": decision.confirm_scope,
                    "confirm_intent": decision.confirm_intent,
                    "decision_correct": decision_correct,
                    "false_direct": false_direct,
                    "false_direct_if_direct": false_direct,
                    "record_correct": _same(decision.qa_id, expected_id, records),
                    "expected_in_candidates": expected_candidate is not None,
                    "matched_kind": None if expected_candidate is None else expected_candidate.get("matched_kind"),
                    "candidates": [item.get("qa_id") for item in top],
                    "matched": matched,
                }
            )
            if pipeline.request_log:
                pipeline.request_log.finalize(
                    context,
                    {
                        "status": "ok",
                        "answer": answer,
                        "answer_source": "qa_direct" if decision.decision == "direct" else "none",
                        "normalized": nq,
                        "qa_id": decision.qa_id,
                        "qa_reason": reason,
                        "qa_candidates": decision.candidates,
                        "qa_base_sha256": pipeline.qa.qa_base_sha256,
                        "kb_version": pipeline.kb_version,
                    },
                )
            print(f"{case['id']} {decision.decision} {decision.qa_id} {reason}", flush=True)
    payload = {
        "variant": args.variant,
        "run": args.run,
        "show_matched": args.variant == "v2",
        "band_max": 0.40,
        "memory_isolation": "per_item",
        "cache": False,
        "results": rows,
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
