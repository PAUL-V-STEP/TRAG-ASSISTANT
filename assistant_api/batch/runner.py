from __future__ import annotations

import argparse
import json
import logging
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from assistant_api.batch.checks import check_expect
from assistant_api.batch.readers import read_input
from assistant_api.logging_setup import configure_logging
from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
from assistant_api.settings import PROJECT_ROOT, load_settings

logger = logging.getLogger(__name__)


def run_batch(args, settings, data) -> int:
    from assistant_api.rag_pipeline import RAGPipeline

    pipe = RAGPipeline(settings=settings)
    outdir = settings.resolve_path("BATCH_OUTPUT_DIR") / datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    outdir.mkdir(parents=True, exist_ok=True)
    run_id = str(uuid.uuid4())
    results = []
    fails = 0
    n = 0
    for item in data.get("items") or []:
        pipe.memory.reset()
        for turn in item.get("turns") or []:
            n += 1
            query = turn.get("q")
            expect = turn.get("expect") or {}
            stage = settings.BATCH_STAGE
            session_id = f"batch:{run_id}"
            if stage in {"input_fix", "normalize"}:
                result = pipe.normalize_only(
                    query,
                    use_llm=stage != "input_fix",
                    source="batch",
                    session_id=session_id,
                )
                nq = result.get("normalized")
                if nq is not None:
                    if nq.needs_clarification:
                        pipe.memory.add_user(nq.input_fix.text, raw=nq.raw)
                        pipe.memory.add_assistant(nq.clarification_question or "")
                    else:
                        pipe.memory.add_user(nq.input_fix.text, raw=nq.raw)
                        if turn.get("a"):
                            pipe.memory.add_assistant(turn["a"])
                    pipe.memory.last_normalized = nq
            else:
                result = pipe.query(query, source="batch", session_id=session_id)
                nq = result.get("normalized")
                if turn.get("a") and settings.BATCH_HISTORY_MODE == "fixed":
                    if pipe.memory.turns and pipe.memory.turns[-1].role == "assistant":
                        pipe.memory.turns[-1].content = turn["a"]
            ferr = check_expect(expect, nq, result, result.get("qa_id")) if nq else ["no nq"]
            if ferr:
                fails += 1
            results.append(
                {
                    "id": item.get("id"),
                    "q": query,
                    "request_uuid": result.get("request_uuid"),
                    "status": result.get("status"),
                    "error_code": result.get("error_code"),
                    "fails": ferr,
                    "standalone": getattr(nq, "standalone", None),
                }
            )
    summary = {"n": n, "fails": fails, "pass_rate": 1 - fails / n if n else 1, "run_id": run_id}
    (outdir / "results.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in results),
        encoding="utf-8",
    )
    (outdir / "summary.md").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    cfg = {key: value for key, value, _ in settings.as_table()}
    (outdir / "config.json").write_text(
        json.dumps(cfg, ensure_ascii=False, default=str, indent=2), encoding="utf-8"
    )
    logger.info("отчёт %s %s", outdir, summary)
    if summary["pass_rate"] < settings.BATCH_FAIL_UNDER:
        return 1
    return 0


def main(argv=None):
    load_dotenv(PROJECT_ROOT / ".env")
    parser = argparse.ArgumentParser()
    parser.add_argument("--input")
    parser.add_argument("--stage")
    parser.add_argument("--out")
    parser.add_argument("--format", default="auto")
    args = parser.parse_args(argv)
    cli = {}
    if args.input:
        cli["BATCH_INPUT_FILE"] = args.input
    if args.stage:
        cli["BATCH_STAGE"] = args.stage
    if args.out:
        cli["BATCH_OUTPUT_DIR"] = args.out
    settings = load_settings(cli_overrides=cli)
    inp = settings.resolve_path("BATCH_INPUT_FILE")
    if not inp or not inp.exists():
        logger.error("нет BATCH_INPUT_FILE")
        return 2
    data = read_input(inp, settings.BATCH_FORMAT)
    try:
        with ProcessLock(settings.data_dir(), "batch"):
            configure_logging(settings)
            return run_batch(args, settings, data)
    except DataDirectoryLocked as exc:
        logger.error("%s", exc)
        return 75


if __name__ == "__main__":
    raise SystemExit(main())
