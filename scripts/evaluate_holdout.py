"""Платный прогон утверждённого holdout; запускается только явной командой."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.process_lock import ProcessLock
from assistant_api.qa_layer.holdout import evaluate_holdout, load_holdout, write_holdout_report
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import PROJECT_ROOT, load_settings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(PROJECT_ROOT / "reports" / "quality_holdout.md"))
    args = parser.parse_args()
    settings = load_settings()
    holdout_path = settings.resolve_path("QA_HOLDOUT_FILE")
    cases = load_holdout(holdout_path)
    with ProcessLock(settings.data_dir(), "holdout"):
        pipeline = RAGPipeline(settings=settings)
        results = []
        for case in cases:
            try:
                result = pipeline.query(
                    case["question"],
                    use_cache=False,
                    source="eval",
                    session_id=f"holdout:{case['id']}",
                )
            except Exception as exc:
                result = {"status": "error", "error_code": "TRAG-901", "error_type": type(exc).__name__}
            result["id"] = case["id"]
            results.append(result)
    report = evaluate_holdout(cases, results)
    output = Path(args.output)
    write_holdout_report(report, output, source=str(holdout_path))
    output.with_suffix(".json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
