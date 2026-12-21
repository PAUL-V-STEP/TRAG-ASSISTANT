from __future__ import annotations

import time
import uuid

from assistant_api.context import RequestContext
from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.qa_layer.loader import load_qa_tests
from assistant_api.qa_layer.runtime import QARuntime


def run_tests(settings, runtime: QARuntime, llm_client=None, types=None, ignore_verified=False):
    path = settings.resolve_path("QA_TESTS_FILE")
    data = load_qa_tests(path)
    types = types or [x.strip() for x in str(settings.QA_TOOL_TEST_TYPES).split(",") if x.strip()]
    results = []
    run_id = str(uuid.uuid4())
    request_log = getattr(llm_client, "request_log", None)
    for test_no, test in enumerate(data.get("tests") or [], 1):
        if test.get("type") not in types:
            continue
        if test.get("type") == "dialog" and test.get("stage") == "B" and not settings.CONTEXTUALIZATION_ENABLED:
            results.append({**test, "status": "skipped", "pass": None})
            continue
        started = time.perf_counter()
        ctx = RequestContext(
            request_no=test_no,
            session_id=f"qa_tool:{run_id}",
            source="batch",
        )
        if request_log:
            request_log.create_request(ctx, test["question"])
        try:
            accounting = getattr(llm_client, "_accounting", None)
            if accounting:
                accounting.preflight(
                    test["question"],
                    request_uuid=ctx.request_uuid,
                    origin=ctx.origin,
                )
            memory = DialogMemory(settings)
            if test.get("type") == "dialog":
                for item in test.get("history") or []:
                    if item["role"] == "user":
                        previous = normalize_query(item["content"], memory, None, runtime.kb_version, settings)
                        memory.add_user(previous.input_fix.text, raw=item["content"])
                        from assistant_api.normalization.state import update_state

                        memory.state = update_state(memory.state, previous.entities, previous.topic_switch, 0)
                    else:
                        memory.add_assistant(item["content"])
            nq = normalize_query(
                test["question"],
                memory,
                llm_client if test.get("type") == "dialog" else None,
                runtime.kb_version,
                settings,
                request_uuid=ctx.request_uuid,
                origin=ctx.origin,
            )
            if nq.needs_clarification and test.get("expected_clarification"):
                result = {
                    **test,
                    "status": "pass",
                    "pass": True,
                    "decision": "none",
                    "clarification": True,
                    "quality_run_id": run_id,
                    "total_ms": (time.perf_counter() - started) * 1000,
                    "no_context": False,
                }
                results.append(result)
                if request_log:
                    request_log.finalize(ctx, {"status": "clarification", "answer": nq.clarification_question or "", "answer_source": "none", "normalized": nq, "total_ms": result["total_ms"]})
                continue
            decision = runtime.lookup(
                nq,
                ignore_verified=ignore_verified,
                request_uuid=ctx.request_uuid,
                origin=ctx.origin,
                llm_client=llm_client,
            )
            passed = _eval(test, decision, nq)
            result = {
                **test,
                "status": "pass" if passed else "fail",
                "pass": passed,
                "decision": decision.decision,
                "got_id": decision.qa_id,
                "reason": decision.reason,
                "confirm_qa_id": decision.confirm_qa_id,
                "confirm_scope": decision.confirm_scope,
                "d1": decision.d1,
                "candidates": decision.candidates,
                "request_uuid": ctx.request_uuid,
                "quality_run_id": run_id,
                "total_ms": (time.perf_counter() - started) * 1000,
                "no_context": decision.decision == "none",
            }
            results.append(result)
            if request_log:
                request_log.finalize(
                    ctx,
                    {
                        "status": "ok",
                        "answer": "",
                        "answer_source": "none",
                        "normalized": nq,
                        "qa_candidates": decision.candidates,
                        "request_uuid": ctx.request_uuid,
                        "total_ms": result["total_ms"],
                    },
                )
        except Exception as exc:
            if request_log and ctx.request_log_id is not None:
                request_log.finalize(
                    ctx,
                    {
                        "status": getattr(exc, "status", "error"),
                        "answer": "",
                        "answer_source": "none",
                        "error_code": getattr(exc, "error_code", "TRAG-901"),
                        "error_type": type(exc).__name__,
                        "error_message": str(exc),
                    },
                )
            raise
    return results


def _eval(t, dec, nq) -> bool:
    accept = set(t.get("accept_ids") or [])
    accept.add(t.get("expected_id"))
    typ = t["type"]
    if typ == "match":
        if dec.decision not in ("direct", "hybrid"):
            return False
        if t.get("expected_mode") and dec.decision != t["expected_mode"]:
            return False
        return dec.qa_id in accept
    if typ == "contrast":
        if dec.qa_id and dec.qa_id in (t.get("must_not") or []):
            return False
        if t.get("guard") and dec.reason != t["guard"]:
            return False
        return dec.decision == "none" or dec.qa_id in accept
    if typ == "no_match":
        if dec.decision != "none":
            return False
        if t.get("guard") and dec.reason != t["guard"]:
            return False
        return True
    if typ == "dialog":
        if t.get("expected_clarification"):
            return bool(nq.needs_clarification)
        return dec.qa_id == t.get("expected_id") or (
            t.get("expected_id") == "none" and dec.decision == "none"
        )
    return False
