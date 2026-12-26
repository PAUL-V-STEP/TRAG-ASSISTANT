"""Диагностика промаха ожидаемого раздела RAGAS без генерации ответа."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.context import RequestContext
from assistant_api.evaluate_ragas import _matches_any, load_ragas_cases, validate_ragas_cases
from assistant_api.normalization.canonicalizer import require_morph
from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.process_lock import ProcessLock
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import PROJECT_ROOT, load_settings


def _section_label(document: dict) -> str:
    metadata = document.get("metadata") or {}
    return str(
        document.get("section_path")
        or metadata.get("section_path")
        or document.get("section_id")
        or ""
    )


def diagnose_case(pipeline: RAGPipeline, case: dict) -> list[str]:
    memory = DialogMemory(pipeline.settings)
    nq = normalize_query(case["question"], memory, None, pipeline.kb_version, pipeline.settings)
    ctx = RequestContext(request_no=1, session_id="ragas-diag", source="eval")
    if pipeline.request_log:
        pipeline.request_log.create_request(ctx, case["question"])
    retrieval = pipeline._retrieve_context(nq.standalone or case["question"], ctx, None)
    if pipeline.request_log and ctx.request_log_id is not None:
        pipeline.request_log.finalize(
            ctx,
            {
                "status": "ok",
                "answer": "",
                "answer_source": "rag",
                "normalized": nq,
                "total_ms": 0,
            },
        )
    prefix = case["expected_sections"]
    lines = [
        f"## Вопрос: {case['question']}",
        "",
        f"Ожидаемый раздел: `{'; '.join(prefix)}`",
        f"Standalone: {nq.standalone or case['question']}",
        "",
    ]
    final_hits = [
        document for document in retrieval["context_docs"] if _matches_any(document, prefix)
    ]
    lines.append(f"В финальном контексте: {len(final_hits)}")
    lines.append("")
    pool_hits = [
        document for document in retrieval["retrieved_docs"] if _matches_any(document, prefix)
    ]
    lines.append("Пул 6.8.1:")
    if not pool_hits:
        lines.append("Части ожидаемого раздела не попали в пул semantic/BM25.")
    else:
        lines.append("| chunk | semantic rank | BM25 rank | pool rank | в контексте | путь |")
        lines.append("|---|---:|---:|---:|---|---|")
        used = {document.get("chunk_id") for document in retrieval["context_docs"]}
        for document in pool_hits:
            lines.append(
                f"| `{document.get('chunk_id')}` | {document.get('semantic_rank') or '—'} | "
                f"{document.get('lexical_rank') or '—'} | {document.get('pool_rank') or document.get('rank') or '—'} | "
                f"{'да' if document.get('chunk_id') in used else 'нет'} | {_section_label(document)} |"
            )
    lines.append("")
    lines.append("Исход MMR 6.8.3:")
    selected = retrieval.get("selected_sections") or []
    expected_selected = [
        section for section in selected if _matches_any(section, prefix)
    ]
    if not selected:
        lines.append("- MMR не вернул разделы.")
    for section in selected:
        mark = "ожидаемый" if section in expected_selected else "другой"
        lines.append(
            f"- `{section.get('section_id')}` mmr_rank={section.get('mmr_rank') or '—'} "
            f"score={section.get('section_score')} {mark} path={section.get('section_path') or ''}"
        )
    if selected and not expected_selected:
        lines.append("- Ожидаемый раздел в выбор MMR не вошёл.")
    lines.append("")
    lines.append("Сборка и бюджет 6.9.6:")
    lines.append("Разделы в финальном контексте:")
    if not retrieval["context_units"]:
        lines.append("- нет")
    for unit in retrieval["context_units"]:
        lines.append(
            f"- `{unit.get('section_id')}` rank={unit.get('unit_rank') or unit.get('rank') or '—'} "
            f"path={unit.get('section_path') or ''}"
        )
    lines.append("")
    lines.append("События сборки:")
    events = retrieval.get("events") or []
    if not events:
        lines.append("- нет")
    expected_ids = {
        str(document.get("section_id") or "")
        for document in pool_hits
    } | {str(section.get("section_id") or "") for section in expected_selected}
    budget_hit = False
    for event in events:
        reason = event.get("reason") or event.get("skip_reason") or ""
        section_id = str(event.get("section_id") or "")
        marker = ""
        if section_id in expected_ids and reason == "budget":
            budget_hit = True
            marker = " ожидаемый раздел исключён по бюджету"
        lines.append(
            f"- {event.get('event')}: section={section_id} reason={reason}{marker}"
        )
    if expected_selected and not final_hits and not budget_hit:
        lines.append("- Ожидаемый раздел выбран MMR, но в финальный контекст не попал; событие бюджета для него не записано.")
    lines.append("")
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", default="r01", help="id вопроса из ragas_cases.yaml")
    args = parser.parse_args(argv)
    require_morph()
    settings = load_settings().with_overrides({"QA_LAYER_ENABLED": False, "QA_MODE": "off"})
    dataset = load_ragas_cases(settings.resolve_path("RAGAS_CASES_FILE"))
    case = next((item for item in dataset["cases"] if item["id"] == args.id), None)
    if case is None:
        parser.error(f"В наборе нет вопроса {args.id}")
    with ProcessLock(settings.data_dir(), "eval"):
        pipeline = RAGPipeline(settings=settings)
        validate_ragas_cases(
            dataset,
            kb_version=pipeline.kb_version,
            sections=pipeline.index_registry.sections(pipeline.index_version),
            kb_text=pipeline.kb_text,
        )
        lines = [
            f"# Диагностика RAGAS вопроса {args.id}",
            "",
            f"index_version: `{pipeline.index_version}`",
            "Правила 6.8–6.9 по этому отчёту не менялись.",
            "",
        ]
        lines.extend(diagnose_case(pipeline, case))
    out = PROJECT_ROOT / "reports" / f"ragas_section_diag_{args.id}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
