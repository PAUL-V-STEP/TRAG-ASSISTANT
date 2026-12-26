"""Платный прогон H1, H2 или H3. H2 и H3 запускаются только на этапе 5.

``--check`` проверяет набор без обращений к моделям.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.context import RequestContext
from assistant_api.normalization.canonicalizer import canonicalize
from assistant_api.normalization.history import DialogMemory
from assistant_api.process_lock import ProcessLock
from assistant_api.qa_layer.holdout import (
    assert_frozen,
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
H3_SHA256 = "fc98cde8206ebaa338031405622b4b70e9f12a69fd0b0d57590a95193de95934"
FROZEN = {"h2": ("QA_HOLDOUT2_FILE", H2_SHA256), "h3": ("QA_HOLDOUT3_FILE", H3_SHA256)}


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


def _append(path: Path, row: dict) -> None:
    """Сохраняет результат вопроса сразу: прерванный прогон можно разобрать."""
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def main(argv: list[str] | None = None) -> int:
    from assistant_api.normalization.canonicalizer import require_morph

    require_morph()
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", choices=("h1", "h2", "h3"), default="h1")
    parser.add_argument("--output", default="")
    parser.add_argument("--check", action="store_true", help="только проверить набор, без обращений к моделям")
    args = parser.parse_args(argv)
    settings = load_settings(
        cli_overrides={
            "QA_LAYER_ENABLED": "true",
            "QA_MODE": "full",
            "QA_REQUIRE_VERIFIED": "true",
        }
    )
    digest = ""
    if args.set in FROZEN:
        field, expected_sha = FROZEN[args.set]
        holdout_path = settings.resolve_path(field)
        try:
            digest = assert_frozen(holdout_path, PROJECT_ROOT / "CHANGELOG.md", expected_sha, args.set.upper())
        except (OSError, ValueError) as exc:
            raise SystemExit(f"Прогон не запущен: {exc}") from exc
        output = Path(args.output or PROJECT_ROOT / "reports" / f"quality_{args.set}.md")
    else:
        holdout_path = settings.resolve_path("QA_HOLDOUT_FILE")
        output = Path(args.output or PROJECT_ROOT / "reports" / "quality_holdout.md")
    cases = load_holdout(holdout_path)
    if args.check:
        print(f"{args.set.upper()}: {len(cases)} вопросов, SHA-256 {digest or 'не фиксирован'}; обращений к моделям не было")
        return 0
    if args.set == "h3" and (PROJECT_ROOT / "reports" / "quality_h3.json").exists():
        raise SystemExit("Прогон не запущен: отчёт H3 уже есть, H3 прогоняется один раз")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    partial = settings.data_dir() / "logs" / f"holdout_partial_{args.set}_{stamp}.jsonl"
    partial.parent.mkdir(parents=True, exist_ok=True)
    _append(partial, {"set": args.set, "sha256": digest, "questions": len(cases)})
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
            if args.set in FROZEN:
                expected_d, reason = _expected_d(pipeline, case, standalone, context.request_uuid)
                result["expected_d"] = expected_d
                result["expected_reason"] = reason
            results.append(result)
            _append(partial, {
                key: result.get(key)
                for key in (
                    "id", "status", "error_code", "error_type", "qa_decision", "qa_id", "qa_reason", "qa_step",
                    "expected_d", "expected_reason", "standalone", "answer",
                )
            })
    if args.set in FROZEN:
        report = evaluate_h2(
            cases,
            results,
            records,
            settings.QA_GATE_MIN_ELIGIBLE,
            settings.QA_CONFIRM_BAND_MAX_DISTANCE,
            regression=args.set == "h2",
        )
        write_h2_report(report, output, source=holdout_path.name, name=args.set.upper(), sha256=digest)
    else:
        report = evaluate_holdout(cases, results)
        write_holdout_report(report, output, source=str(holdout_path))
    output.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
