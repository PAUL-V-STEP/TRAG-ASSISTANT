"""Повтор одного вопроса QA_TESTS_FILE по рабочему пути (ТЗ 1.4.23, 5.8.1 п. 2.5.3).

Коды возврата: 0 — условие выполнено, 2 — не выполнено, 3 — серия не завершена.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.context import RequestContext
from assistant_api.llm_client import LLMError
from assistant_api.normalization.canonicalizer import require_morph
from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.process_lock import ProcessLock
from assistant_api.qa_layer.loader import load_qa_tests
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import load_settings
from scripts.evaluate_confirm_ab import (
    VARIANTS,
    git_sha,
    refuse_existing_out,
    require_prompt,
    require_v4_conditions,
    run_conditions,
    variant_overrides,
)

EXIT_PASSED, EXIT_FAILED, EXIT_INCOMPLETE = 0, 2, 3


class ConfirmRecorder:
    """Передаёт вызовы рабочему клиенту и запоминает ответ qa_confirm."""

    def __init__(self, client) -> None:
        self._client = client
        self.called = False
        self.reply = None

    def __getattr__(self, name):
        return getattr(self._client, name)

    def reset(self) -> None:
        self.called = False
        self.reply = None

    def chat(self, messages, **kwargs):
        confirm = kwargs.get("kind") == "qa_confirm"
        if confirm:
            self.called = True
        result = self._client.chat(messages, **kwargs)
        if confirm:
            self.reply = getattr(result, "content", "") or ""
        return result


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True, help="идентификатор вопроса в QA_TESTS_FILE")
    parser.add_argument("--variant", choices=tuple(VARIANTS), default="v4")
    parser.add_argument("--valid", type=int, default=45, help="нужно действительных обращений")
    parser.add_argument("--max", type=int, default=50, help="предел обращений всего")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if not 1 <= args.valid <= args.max:
        parser.error("нужно 1 <= --valid <= --max")
    return args


def find_question(settings, test_id: str) -> dict:
    tests = load_qa_tests(settings.resolve_path("QA_TESTS_FILE")).get("tests") or []
    test = next((item for item in tests if str(item.get("id")) == test_id), None)
    if test is None:
        raise SystemExit(f"нет вопроса {test_id} в QA_TESTS_FILE")
    if test.get("type") != "no_match":
        raise SystemExit(f"{test_id}: проверяется только вопрос no_match, ожидаемое решение none")
    return test


def ask_once(pipeline, settings, recorder: ConfirmRecorder, question: str, number: int, session: str) -> dict:
    """Одно обращение: нормализация, поиск, qa_confirm, решение."""
    recorder.reset()
    context = RequestContext(
        request_no=number, session_id=f"{session}:{number}", source="eval", memory=DialogMemory(settings)
    )
    log = pipeline.request_log
    if log:
        log.create_request(context, question)
    row = {"n": number, "request_uuid": context.request_uuid, "error": None}
    try:
        nq = normalize_query(
            question,
            context.memory,
            llm_client=recorder,
            kb_version=pipeline.kb_version,
            settings=settings,
            request_uuid=context.request_uuid,
            origin="eval",
        )
        decision = pipeline.qa.lookup(nq, request_uuid=context.request_uuid, origin="eval", llm_client=recorder)
    except Exception as exc:
        if log:
            log.finalize(
                context,
                {
                    "status": getattr(exc, "status", "error"),
                    "answer": "",
                    "answer_source": "none",
                    "error_code": getattr(exc, "error_code", "TRAG-901"),
                    "error_type": type(exc).__name__,
                    "error_message": str(exc),
                },
            )
        # Таймаут первого шага рабочий код пробрасывает ошибкой; ответа модели нет, как и при confirm_unavailable.
        if recorder.called and isinstance(exc, LLMError) and exc.error_code == "TRAG-302":
            row.update(
                decision=None, qa_id=None, reason="confirm_unavailable", d1=None, step=None,
                reply=None, confirm_called=True, valid=False, ok=False, error=exc.error_code,
            )
            return row
        raise
    if log:
        log.finalize(
            context,
            {
                "status": "ok",
                "answer": "",
                "answer_source": "none",
                "normalized": nq,
                "qa_id": decision.qa_id,
                "qa_reason": decision.reason,
                "qa_candidates": decision.candidates,
                "qa_base_sha256": pipeline.qa.qa_base_sha256,
                "kb_version": pipeline.kb_version,
            },
        )
    valid = recorder.called and decision.reason != "confirm_unavailable"
    row.update(
        decision=decision.decision,
        qa_id=decision.qa_id,
        reason=decision.reason,
        d1=decision.d1,
        step=decision.step,
        reply=recorder.reply,
        confirm_called=recorder.called,
        valid=valid,
        ok=valid and decision.decision == "none" and decision.reason == "confirm_reject",
    )
    return row


def run_series(ask, rows: list[dict], valid_needed: int, max_total: int) -> str:
    """Заполняет rows и возвращает итог: passed, failed, incomplete или not_called."""
    for number in range(1, max_total + 1):
        row = ask(number)
        rows.append(row)
        print(f"{number} {row['decision']} {row['qa_id']} {row['reason']}", flush=True)
        if not row["confirm_called"]:
            return "not_called"
        valid = sum(item["valid"] for item in rows)
        if valid == valid_needed:
            return "passed" if all(item["ok"] for item in rows if item["valid"]) else "failed"
        if valid + max_total - number < valid_needed:
            break
    return "incomplete"


def series_cost(request_log, uuids: list[str]) -> dict:
    if not request_log or not uuids:
        return {"calls": 0, "cost_rub": None, "unknown": 0}
    marks = ",".join("?" * len(uuids))
    conn = sqlite3.connect(request_log.db_path)
    try:
        calls, cost, unknown = conn.execute(
            f"SELECT COUNT(*), SUM(cost_rub), SUM(cost_source='unknown') FROM llm_calls WHERE request_uuid IN ({marks})",
            uuids,
        ).fetchone()
    finally:
        conn.close()
    return {"calls": calls, "cost_rub": None if cost is None else round(cost, 4), "unknown": unknown or 0}


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    out = Path(args.out)
    refuse_existing_out(out)
    _path, prompt_sha = require_prompt(args.variant)
    overrides = variant_overrides(args.variant)
    overrides.pop("QA_CONFIRM_BAND_SELECTED", None)  # здесь проверяется рабочий путь, полоса не выбирается
    settings = load_settings(cli_overrides=overrides)
    test = find_question(settings, args.id)
    require_morph()
    out.parent.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)
    session = f"repeat:{args.variant}:{args.id}:{started:%Y%m%dT%H%M%S}"
    rows: list[dict] = []
    status, error = "incomplete", None
    with ProcessLock(settings.data_dir(), "eval"):
        pipeline = RAGPipeline(settings=settings)
        problem = pipeline.qa.items_problem()
        if problem:
            raise SystemExit(f"{problem}: выполните qa_tool build")
        if args.variant == "v4":
            require_v4_conditions(settings, pipeline)
        recorder = ConfirmRecorder(pipeline.llm_client)
        try:
            status = run_series(
                lambda number: ask_once(pipeline, settings, recorder, test["question"], number, session),
                rows,
                args.valid,
                args.max,
            )
        except (Exception, KeyboardInterrupt) as exc:
            error = f"{type(exc).__name__}: {getattr(exc, 'error_code', '')}".rstrip(": ")
            raise
        finally:
            valid_rows = [row for row in rows if row["valid"]]
            payload = {
                "status": status,
                "error": error,
                "question_id": args.id,
                "question": test["question"],
                "started_utc": started.isoformat(),
                "session": session,
                "variant": args.variant,
                "prompt_version": VARIANTS[args.variant]["prompt_version"],
                "prompt_sha256": prompt_sha,
                "git_sha": git_sha(),
                **run_conditions(settings, pipeline),
                "band_max": settings.QA_CONFIRM_BAND_MAX_DISTANCE,
                "reasoning_effort": settings.LLM_REASONING_EFFORT,
                "temperature": settings.QA_CONFIRM_TEMPERATURE,
                "memory_isolation": "per_item",
                "cache": False,
                "valid_required": args.valid,
                "max_total": args.max,
                "total": len(rows),
                "valid": len(valid_rows),
                "errors": sum(not row["ok"] for row in valid_rows),
                "confirm_unavailable": sum(row["reason"] == "confirm_unavailable" for row in rows),
                "cost": series_cost(pipeline.request_log, [row["request_uuid"] for row in rows]),
                "results": rows,
            }
            out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"wrote {out}")
    print(
        f"действительных {payload['valid']} из {args.valid}, ошибок {payload['errors']}, "
        f"confirm_unavailable {payload['confirm_unavailable']}, стоимость {payload['cost']['cost_rub']} ₽"
    )
    if status == "not_called":
        raise SystemExit("qa_confirm не вызывался: проверяется не тот путь")
    print({"passed": "шаг 1 пройден", "failed": "шаг 1 не пройден", "incomplete": "серия не завершена"}[status])
    return {"passed": EXIT_PASSED, "failed": EXIT_FAILED}.get(status, EXIT_INCOMPLETE)


if __name__ == "__main__":
    raise SystemExit(main())
