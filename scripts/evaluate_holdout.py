"""Платный прогон H1 или H2. H2 запускается только на этапе 5."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.context import RequestContext
from assistant_api.normalization.canonicalizer import canonicalize
from assistant_api.normalization.history import DialogMemory
from assistant_api.process_lock import ProcessLock
from assistant_api.qa_layer.holdout import (
    evaluate_h2,
    evaluate_holdout,
    load_holdout,
    write_h2_report,
    write_holdout_report,
)
from assistant_api.qa_layer.query_text import embedding_text
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import PROJECT_ROOT, load_settings

H2_SHA256 = "8b3226e911646907d999a77b63f43ce21e4fab9aa5ab768f9baab26372774a39"


def _group_ids(records: list[dict], expected_id: str) -> list[str]:
    by_id = {record["id"]: record for record in records}
    expected = by_id.get(expected_id)
    if expected is None or expected.get("status") not in {None, "active"}:
        return []
    group = expected.get("answer_group") or expected_id
    return [
        record["id"]
        for record in records
        if record.get("status") in {None, "active"} and (record.get("answer_group") or record["id"]) == group
    ]


def _expected_d(pipeline, case: dict, standalone: str, request_uuid: str) -> tuple[float | None, str | None]:
    if case.get("expected_decision") == "none":
        return None, None
    expected_id = case.get("expected_qa_id")
    ids = _group_ids(pipeline.qa.records, expected_id or "")
    if not ids:
        return None, "expected_missing"
    query = embedding_text(standalone, pipeline.settings)
    try:
        distance = pipeline.qa.store.min_distance(
            query,
            lambda text: list(
                pipeline.llm_client.embed(
                    text,
                    kind="embed_qa",
                    request_uuid=request_uuid,
                    origin="eval",
                ).response.data[0].embedding
            ),
            ids,
        )
    except Exception:
        return None, "expected_query_error"
    if distance is None:
        return None, "expected_missing"
    canonical = canonicalize(standalone, kb_version=pipeline.kb_version, settings=pipeline.settings)["canonical"]
    matches = [
        record["id"]
        for record in pipeline.qa.records
        if record.get("status") in {None, "active"} and record.get("_canonical") == canonical
    ]
    if len(matches) == 1 and matches[0] in ids:
        return 0.0, None
    return distance, None


def main() -> int:
    from assistant_api.normalization.canonicalizer import require_morph

    require_morph()
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", choices=("h1", "h2"), default="h1")
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    settings = load_settings(
        cli_overrides={
            "QA_LAYER_ENABLED": "true",
            "QA_MODE": "full",
            "QA_REQUIRE_VERIFIED": "true",
        }
    )
    if args.set == "h2":
        holdout_path = settings.resolve_path("QA_HOLDOUT2_FILE")
        digest = hashlib.sha256(holdout_path.read_bytes()).hexdigest()
        if digest != H2_SHA256:
            raise SystemExit("SHA-256 H2 не совпадает с замороженным значением")
        output = Path(args.output or PROJECT_ROOT / "reports" / "quality_h2.md")
    else:
        holdout_path = settings.resolve_path("QA_HOLDOUT_FILE")
        output = Path(args.output or PROJECT_ROOT / "reports" / "quality_holdout.md")
    cases = load_holdout(holdout_path)
    with ProcessLock(settings.data_dir(), "holdout"):
        pipeline = RAGPipeline(settings=settings)
        records = {record["id"]: record for record in pipeline.qa.records}
        results = []
        for case in cases:
            context = RequestContext(
                request_no=len(results) + 1,
                session_id=f"holdout:{case['id']}",
                source="eval",
                memory=DialogMemory(settings),
            )
            try:
                result = pipeline.query(
                    case["question"],
                    use_cache=False,
                    context=context,
                )
            except Exception as exc:
                result = {"status": "error", "error_code": "TRAG-901", "error_type": type(exc).__name__}
            result["id"] = case["id"]
            normalized = result.get("normalized")
            standalone = getattr(normalized, "standalone", None) or case["question"]
            result["standalone"] = standalone
            if args.set == "h2":
                expected_d, reason = _expected_d(pipeline, case, standalone, context.request_uuid)
                result["expected_d"] = expected_d
                result["expected_reason"] = reason
            results.append(result)
    if args.set == "h2":
        report = evaluate_h2(cases, results, records, settings.QA_GATE_MIN_ELIGIBLE, settings.QA_CONFIRM_BAND_MAX_DISTANCE)
        write_h2_report(report, output, source=str(holdout_path))
    else:
        report = evaluate_holdout(cases, results)
        write_holdout_report(report, output, source=str(holdout_path))
    output.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
