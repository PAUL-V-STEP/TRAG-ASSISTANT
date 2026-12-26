"""Один прогон DEV для сравнения подсказок qa_confirm и выбора полосы."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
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
from assistant_api.qa_layer.confirm import PROMPT_DIR
from assistant_api.qa_layer.facts import facts_found
from assistant_api.qa_layer.holdout import classify_direct
from assistant_api.qa_layer.items import QA_ITEM_RULES_VERSION, configured_rows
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
    "confirm_item",
    "confirm_item_switch",
    "intent_mismatch",
    "slot_extra",
    "query_number",
}

PROMPT_SHA = {
    "v1": "6368ee4a4fa840e4363aa1f6e7ae745b1fbb6e863fd5c8f1028c2c80fda60739",
    "v2": "d73b7c65658e1ec973c3fe6184fac1a4f51bf58d6b668dbb5a1ced0b4a54d4aa",
    "v3": "eaca1c84b5ab89a084888599c6ffa3e44cd5cbde17afc3db72dd82d4995b211a",
    "v4": "a3dc1f4ec0d75a29a37a8b447ee2d58ec7d5f9468d8e0710dd94955ae5f23a39",
}

# Общие условия проверки v4 (ТЗ 1.4.23, 5.8.1 п. 2.5.2).
V4_CONDITIONS = {
    "qa_base_sha256": "ca6b0fd53359e8e4458758d7998cbeedcb7b817f4595140ffb5e69f2f243443b",
    "kb_version": "7f27c1309807",
    "model": "openai/gpt-6-luna",
    "qa_item_rows": "facts",
    "qa_item_text": "with_question",
}
DEV2_SHA = "2a3a86a2e26592c2a083494babb8f254135aab39609715690fd2c46779d5e2e1"

VARIANTS = {
    "v1": {"show_matched": False, "prompt_version": 1, "matched_prompt_version": None},
    "v2": {"show_matched": True, "prompt_version": 2, "matched_prompt_version": 2},
    "v3": {"show_matched": True, "prompt_version": 3, "matched_prompt_version": 3},
    "v4": {"show_matched": True, "prompt_version": 4, "matched_prompt_version": 4},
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


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return ""


def prompt_path(variant: str) -> Path:
    spec = VARIANTS[variant]
    return PROMPT_DIR / f"qa_confirm_ru_v{spec['prompt_version']}.txt"


def require_prompt(variant: str, expected_sha: str | None = None) -> tuple[Path, str]:
    if variant not in VARIANTS:
        raise SystemExit(f"неизвестный вариант: {variant}")
    path = prompt_path(variant)
    if not path.is_file():
        raise SystemExit(f"нет файла промпта: {path.name}")
    digest = file_sha256(path)
    expected = expected_sha or PROMPT_SHA[variant]
    if digest != expected:
        raise SystemExit(f"SHA-256 промпта {path.name} не совпадает")
    return path, digest


def load_question_set(path: Path) -> dict:
    if not path.is_file():
        raise SystemExit(f"нет файла набора: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if data.get("status") != "approved":
        raise SystemExit(f"набор не утверждён: {path}")
    questions = data.get("questions")
    if not isinstance(questions, list) or not questions:
        raise SystemExit(f"в наборе нет вопросов: {path}")
    return data


def refuse_existing_out(path: Path) -> None:
    if path.exists():
        raise SystemExit(f"файл результата уже есть: {path}")


def run_conditions(settings, pipeline) -> dict:
    return {
        "qa_base_sha256": pipeline.qa.qa_base_sha256,
        "kb_version": pipeline.kb_version,
        "model": settings.LLM_MODEL,
        "qa_item_rows": settings.QA_ITEM_ROWS,
        "qa_item_text": settings.QA_ITEM_TEXT,
    }


def require_v4_conditions(settings, pipeline) -> None:
    """Останавливает проверку v4 до платных вызовов, если условия отличаются от ТЗ."""
    actual = run_conditions(settings, pipeline)
    wrong = [f"{key}={actual[key]}, нужно {value}" for key, value in V4_CONDITIONS.items() if actual[key] != value]
    if wrong:
        raise SystemExit("условия проверки v4 не выполнены: " + "; ".join(wrong))


def variant_overrides(variant: str) -> dict[str, str]:
    spec = VARIANTS[variant]
    overrides = {
        "QA_LAYER_ENABLED": "true",
        "QA_MODE": "full",
        "QA_REQUIRE_VERIFIED": "true",
        "QA_DIRECT_MODE": "confirmed",
        "QA_CONFIRM_SHOW_MATCHED": "true" if spec["show_matched"] else "false",
        "QA_CONFIRM_BAND_MAX_DISTANCE": "0.40",
        "EXACT_CACHE_ENABLED": "false",
        "SEMANTIC_CACHE_ENABLED": "false",
        "CHUNKER_VERSION": "2",
    }
    if spec["matched_prompt_version"] is not None:
        overrides["QA_CONFIRM_MATCHED_PROMPT_VERSION"] = str(spec["matched_prompt_version"])
    if variant in {"v3", "v4"}:
        overrides["QA_CONFIRM_BAND_SELECTED"] = "false"
    if variant == "v4":
        overrides["QA_ITEM_ROWS"] = V4_CONDITIONS["qa_item_rows"]
        overrides["QA_ITEM_TEXT"] = V4_CONDITIONS["qa_item_text"]
    return overrides


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--variant", choices=tuple(VARIANTS), required=True)
    parser.add_argument("--run", type=int, required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--dev-file")
    return parser.parse_args(argv)


def prepare_run(args: argparse.Namespace) -> dict:
    refuse_existing_out(Path(args.out))
    _path, prompt_sha = require_prompt(args.variant)
    settings = load_settings(cli_overrides=variant_overrides(args.variant))
    dev_path = Path(args.dev_file) if args.dev_file else settings.resolve_path("QA_DEV_FILE")
    if not dev_path.is_absolute():
        dev_path = (PROJECT_ROOT / dev_path).resolve()
    data = load_question_set(dev_path)
    if args.variant == "v4" and file_sha256(dev_path) != DEV2_SHA:
        raise SystemExit(f"v4 проверяется на DEV2, укажите --dev-file; SHA-256 набора {dev_path.name} не совпадает")
    return {
        "settings": settings,
        "dev_path": dev_path,
        "questions": data["questions"],
        "prompt_sha": prompt_sha,
        "dev_sha": file_sha256(dev_path),
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    require_morph()
    prepared = prepare_run(args)
    settings = prepared["settings"]
    cases = prepared["questions"]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with ProcessLock(settings.data_dir(), "eval"):
        pipeline = RAGPipeline(settings=settings)
        problem = pipeline.qa.items_problem()
        if problem:
            raise SystemExit(f"{problem}: выполните qa_tool build")
        if args.variant == "v4":
            require_v4_conditions(settings, pipeline)
        print(f"QA_ITEM_ROWS={settings.QA_ITEM_ROWS} QA_ITEM_TEXT={settings.QA_ITEM_TEXT}", flush=True)
        item_texts = {vid: text for vid, _qa_id, text in configured_rows(pipeline.qa.records, settings)}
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
                if item.get("matched_kind") == "item":
                    text = item_texts.get(item.get("matched_vid"))
                else:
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
                    "step": decision.step,
                    "slot_soft": decision.slot_soft,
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
        qa_base_sha = pipeline.qa.qa_base_sha256
        kb_version = pipeline.kb_version
    second = [row for row in rows if row["step"] == 2]
    second_ok = sum(bool(row["decision_correct"]) for row in second)
    switched = [row for row in rows if row["step"] == 1 and row["reason"] == "confirm_item_switch"]
    payload = {
        "variant": args.variant,
        "run": args.run,
        "show_matched": bool(settings.QA_CONFIRM_SHOW_MATCHED),
        "band_max": 0.40,
        "memory_isolation": "per_item",
        "cache": False,
        "git_sha": git_sha(),
        "prompt_version": VARIANTS[args.variant]["prompt_version"],
        "prompt_sha256": prepared["prompt_sha"],
        "dev_file": str(prepared["dev_path"]),
        "dev_sha256": prepared["dev_sha"],
        "qa_base_sha256": qa_base_sha,
        "kb_version": kb_version,
        "model": settings.LLM_MODEL,
        "qa_item_rows": settings.QA_ITEM_ROWS,
        "qa_item_text": settings.QA_ITEM_TEXT,
        "qa_item_rules_version": QA_ITEM_RULES_VERSION,
        "second_step": {"total": len(second), "correct": second_ok, "wrong": len(second) - second_ok},
        "first_step_item_switch": {
            "total": len(switched),
            "correct": sum(bool(row["decision_correct"]) for row in switched),
        },
        "results": rows,
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"второй шаг: решений {len(second)}, верных {second_ok}; переключений первого шага {len(switched)}")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
