"""Платный прогон этапа 5: shadow. Ответ прогона — чистый RAG, путь норм пишется в журнал."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.errors import AccountingUnavailableError, BudgetLimitError, PaidCallsBlockedError
from assistant_api.norms.path import TOPIC, NormPath
from assistant_api.norms.store import NormsStore
from assistant_api.norms.tokens import count_tokens

DEV2 = ROOT / "assistant_api" / "data" / "qa" / "qa_dev2.yaml"
MARKUP = ROOT / "assistant_api" / "data" / "qa" / "dev2_norms.yaml"
DB = ROOT / "data" / "norms.db"
REPORT = ROOT / "reports"
JSONL = REPORT / "stage5_run.jsonl"
STATE = REPORT / "stage5_state.json"
SUMMARY = REPORT / "stage5_run.md"
VOLUME_TOKENS = 4326
CALL1_MAX = 800
CALL2_MAX = 2000

CALL1_SYSTEM = (
    "Ты выбираешь утверждённые нормы для вопроса. Верни только JSON без пояснений. "
    + TOPIC
    + " Отсутствие нормы в списке не означает, что вопрос не по теме. При сомнении признак не ставь. "
    'Формат: {"off_topic": false, "parts": [{"text": "часть вопроса", "status": "closed", "topic_id": "предмет", "norm_ids": ["норма"]}]} '
    "Поле text — часть вопроса, не ответ и не пересказ нормы. "
    "topic_id копируй только значение после topic_id=. Не подставляй название предмета и не подставляй norm_id. "
    "norm_ids копируй только значения после norm_id= того же topic_id. "
    "status равен closed, open или off_topic. Свободный текст запрещён."
)
CALL2_SYSTEM = (
    "Ты отвечаешь по рабочему тексту руководства. Верни только JSON без пояснений. "
    + TOPIC
    + " Цитата должна быть дословной и не из строки, которая начинается с «Контекст:». "
    'Формат: {"parts": [{"text": "часть", "status": "closed", "part": "часть", "quote": "дословная цитата", "norm_ids": []}]} '
    "Для каждой цитаты укажи part. Если сведений нет, status равен open и quote пустой. "
    "Если часть не по теме, status равен off_topic."
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_state() -> dict:
    if not STATE.exists():
        return {"done": [], "partial": None, "stop": ""}
    return json.loads(STATE.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    REPORT.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def ledger_cost(request_log, request_uuid: str) -> float:
    with request_log._connect() as conn:
        row = conn.execute(
            """
            SELECT COALESCE(SUM(COALESCE(cost_rub, budget_amount_rub, reserved_rub)), 0)
            FROM spend_ledger WHERE request_uuid=?
            """,
            (request_uuid,),
        ).fetchone()
    return float(row[0] or 0)


def label_norms(norms: list[dict]) -> str:
    lines = []
    current = None
    for row in norms:
        if row["topic_id"] != current:
            current = row["topic_id"]
            lines.append(f"topic_id={row['topic_id']} title={row.get('topic_title') or ''}")
        lead = " ".join(row.get("lead_ins") or [])
        lines.append(f"norm_id={row['norm_id']} quote={(lead + ' ' + row['quote']).strip()}")
    return "\n".join(lines)


def resolve_call1(payload: dict, norms: list[dict]) -> dict:
    if not isinstance(payload, dict) or not isinstance(payload.get("parts"), list):
        return payload
    topic_ids = {row["topic_id"] for row in norms}
    by_norm = {row["norm_id"]: row["topic_id"] for row in norms}
    titles: dict[str, set[str]] = {}
    for row in norms:
        titles.setdefault(row.get("topic_title") or "", set()).add(row["topic_id"])
    for part in payload["parts"]:
        if not isinstance(part, dict):
            continue
        named = str(part.get("topic_id") or "")
        if named in topic_ids:
            continue
        if named in by_norm:
            part["topic_id"] = by_norm[named]
            continue
        matched = titles.get(named) or set()
        if len(matched) == 1:
            part["topic_id"] = next(iter(matched))
    return payload


def parse_json(content: str) -> dict:
    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        return {"parts": []}
    return payload if isinstance(payload, dict) else {"parts": []}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--beyond-daily", action="store_true")
    args = parser.parse_args(argv)
    if args.check:
        assert "Контекст:" in CALL2_SYSTEM
        assert "{" in CALL1_SYSTEM
        assert VOLUME_TOKENS == 4326
        assert parse_json("не json") == {"parts": []}
        assert parse_json("[]") == {"parts": []}
        sample = [{"topic_id": "t-1", "norm_id": "n-1", "topic_title": "Тема", "quote": "текст", "lead_ins": []}]
        fixed = resolve_call1({"parts": [{"topic_id": "Тема", "norm_ids": ["n-1"]}]}, sample)
        assert fixed["parts"][0]["topic_id"] == "t-1"
        fixed = resolve_call1({"parts": [{"topic_id": "n-1", "norm_ids": ["n-1"]}]}, sample)
        assert fixed["parts"][0]["topic_id"] == "t-1"
        store = NormsStore(DB)
        path = NormPath(store)
        norms = path.published_norms()
        packed = path._pack_text(norms)
        store.close()
        tokens = count_tokens(packed)
        if tokens != VOLUME_TOKENS:
            raise SystemExit(f"объём норм {tokens}, ожидалось {VOLUME_TOKENS}")
        print("проверка промптов и объёма пройдена", tokens)
        return 0

    from assistant_api.context import RequestContext
    from assistant_api.llm_client import LLMError
    from assistant_api.normalization.history import DialogMemory
    from assistant_api.pricing import PriceBook
    from assistant_api.process_lock import ProcessLock
    from assistant_api.rag_pipeline import RAGPipeline
    from assistant_api.request_log import RequestLog
    from assistant_api.settings import load_settings

    overrides = {
        "NORMS_MODE": "off",
        "QA_LAYER_ENABLED": "false",
        "QA_MODE": "off",
        "EXACT_CACHE_ENABLED": "false",
        "SEMANTIC_CACHE_ENABLED": "false",
    }
    if args.beyond_daily:
        overrides["BUDGET_DAILY_RUB"] = "130"
    settings = load_settings(cli_overrides=overrides)
    questions = yaml.safe_load(DEV2.read_text(encoding="utf-8"))["questions"]
    store = NormsStore(DB)
    path = NormPath(store)
    norms = path.published_norms()
    packed = path._pack_text(norms)
    titles = "\n".join(path.section_titles())
    working = path.working_text()
    if count_tokens(packed) > VOLUME_TOKENS:
        raise SystemExit("нормы не помещаются в утверждённый объём")
    prices = PriceBook()
    state = load_state()
    done = set(state.get("done") or [])
    REPORT.mkdir(parents=True, exist_ok=True)
    request_no = {"n": len(done) * 3}

    def next_no() -> int:
        request_no["n"] += 1
        return request_no["n"]

    with ProcessLock(settings.data_dir(), "stage5"):
        pipeline = RAGPipeline(settings=settings)
        request_log = pipeline.request_log or RequestLog(settings)
        client = pipeline.llm_client

        def paid_chat(qid: str, kind: str, messages: list[dict], limit: int) -> tuple[dict, float, str]:
            reserve = prices.reserve(
                kind=kind,
                model=settings.LLM_MODEL,
                payload={"messages": messages, "max_completion_tokens": limit},
                safety_factor=settings.PRICE_SAFETY_FACTOR,
            )
            context = RequestContext(
                request_no=next_no(),
                session_id=f"stage5:{qid}:{kind}",
                source="eval",
            )
            request_log.assert_available(
                origin=context.origin,
                request_uuid=context.request_uuid,
                reserved_rub=reserve,
            )
            request_log.create_request(context, qid)
            try:
                result = client.chat(
                    messages,
                    kind=kind,
                    max_completion_tokens=limit,
                    response_format={"type": "json_object"},
                    request_uuid=context.request_uuid,
                    origin=context.origin,
                )
            except BudgetLimitError:
                request_log.finalize(
                    context,
                    {"status": "budget_limit", "answer": "", "answer_source": "none", "error_code": "TRAG-101"},
                )
                raise
            except LLMError as exc:
                request_log.finalize(
                    context,
                    {
                        "status": exc.status,
                        "answer": "",
                        "answer_source": "none",
                        "error_code": exc.error_code,
                        "error_type": exc.error_type,
                        "error_message": str(exc),
                    },
                )
                if exc.error_type == "LengthLimit":
                    return {"parts": []}, ledger_cost(request_log, context.request_uuid), context.request_uuid
                if exc.status == "budget_limit":
                    raise BudgetLimitError("day", request_uuid=context.request_uuid) from exc
                raise
            request_log.finalize(
                context,
                {
                    "status": "ok",
                    "answer": result.content,
                    "answer_source": "none",
                    "finish_reason": result.finish_reason,
                },
            )
            return parse_json(result.content), ledger_cost(request_log, context.request_uuid), context.request_uuid

        def run_norms(question: str, qid: str) -> dict:
            costs = []
            uuids = []

            def call1(_question, passed):
                messages = [
                    {"role": "system", "content": CALL1_SYSTEM},
                    {
                        "role": "user",
                        "content": question + "\nРазделы:\n" + titles + "\nНормы:\n" + label_norms(passed),
                    },
                ]
                payload, cost, uuid = paid_chat(qid, "call1", messages, CALL1_MAX)
                costs.append(cost)
                uuids.append(uuid)
                return resolve_call1(payload, passed)

            def call2(parts, text):
                messages = [
                    {"role": "system", "content": CALL2_SYSTEM},
                    {"role": "user", "content": "Части:\n" + "\n".join(parts) + "\nРабочий текст:\n" + text},
                ]
                payload, cost, uuid = paid_chat(qid, "call2", messages, CALL2_MAX)
                costs.append(cost)
                uuids.append(uuid)
                return payload

            result = path.answer(
                question,
                call1=call1,
                call2=call2,
                volume_tokens=VOLUME_TOKENS,
            )
            result["cost_rub"] = round(sum(costs), 4)
            result["request_uuids"] = uuids
            return result

        def run_rag(question: str, qid: str) -> dict:
            context = RequestContext(
                request_no=next_no(),
                session_id=f"stage5:{qid}:rag",
                source="eval",
                memory=DialogMemory(settings),
            )
            result = pipeline.query(question, use_cache=False, context=context)
            return {
                "answer": result.get("answer") or "",
                "status": result.get("status") or "error",
                "error_code": result.get("error_code"),
                "from_cache": bool(result.get("from_cache")),
                "cost_rub": ledger_cost(request_log, result.get("request_uuid") or context.request_uuid),
                "request_uuid": result.get("request_uuid") or context.request_uuid,
            }

        processed = 0
        try:
            for item in questions:
                qid = item["id"]
                if qid in done:
                    continue
                partial = state.get("partial") or {}
                if partial.get("id") == qid and partial.get("norms"):
                    norms_result = partial["norms"]
                else:
                    norms_result = run_norms(item["question"], qid)
                    state["partial"] = {"id": qid, "norms": {
                        "answer": norms_result["answer"],
                        "journal": norms_result["journal"],
                        "cost_rub": norms_result["cost_rub"],
                        "request_uuids": norms_result["request_uuids"],
                    }}
                    save_state(state)
                    norms_result = state["partial"]["norms"]
                if norms_result["journal"].get("outcome") == "технический сбой":
                    raise RuntimeError(f"{qid}: путь норм остановился техническим сбоем")
                rag = run_rag(item["question"], qid)
                if rag["status"] == "budget_limit":
                    raise BudgetLimitError("day", request_uuid=rag["request_uuid"])
                if rag["from_cache"]:
                    raise SystemExit("чистый RAG вернулся из кеша")
                if rag["status"] not in {"ok", "no_context"}:
                    raise RuntimeError(f"{qid}: чистый RAG завершился статусом {rag['status']}")
                row = {
                    "id": qid,
                    "issued_answer": rag["answer"],
                    "norms_answer": norms_result["answer"],
                    "journal": norms_result["journal"],
                    "rag_status": rag["status"],
                    "norms_cost_rub": norms_result["cost_rub"],
                    "rag_cost_rub": rag["cost_rub"],
                    "norms_uuids": norms_result["request_uuids"],
                    "rag_uuid": rag["request_uuid"],
                }
                with JSONL.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                done.add(qid)
                state["done"] = sorted(done, key=lambda value: [item["id"] for item in questions].index(value))
                state["partial"] = None
                state["stop"] = ""
                save_state(state)
                processed += 1
                print(
                    qid,
                    "rag",
                    round(rag["cost_rub"], 4),
                    "norms",
                    round(norms_result["cost_rub"], 4),
                    norms_result["journal"].get("outcome"),
                    "rag_called",
                    norms_result["journal"].get("rag_called"),
                    flush=True,
                )
        except (AccountingUnavailableError, BudgetLimitError, PaidCallsBlockedError) as exc:
            state["stop"] = str(exc)
            save_state(state)
            print("остановка", exc)
        except Exception as exc:
            state["stop"] = str(exc)
            save_state(state)
            print("остановка", type(exc).__name__, exc)
            raise
        finally:
            store.close()

    rows = []
    if JSONL.exists():
        rows = [json.loads(line) for line in JSONL.read_text(encoding="utf-8").splitlines() if line.strip()]
    spent = round(sum(float(row["norms_cost_rub"]) + float(row["rag_cost_rub"]) for row in rows), 4)
    summary = {
        "processed": len(rows),
        "this_start": processed,
        "spent_rub": spent,
        "stop": state.get("stop") or "",
        "program_sha256": sha256_file(Path(__file__)),
        "prompt_sha256": hashlib.sha256((CALL1_SYSTEM + "\n" + CALL2_SYSTEM).encode("utf-8")).hexdigest(),
        "markup_sha256": sha256_file(MARKUP),
        "dev2_sha256": sha256_file(DEV2),
        "volume_tokens": VOLUME_TOKENS,
        "permission": (
            "Владелец 27.12.2026: «Выполня запрос и прогон». "
            "Продолжение сверх суточного лимита: «Продолжай сверх лимита»."
            if args.beyond_daily
            else "Владелец 27.12.2026: «Выполня запрос и прогон»."
        ),
    }
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("готово", summary["processed"], "расход прогона", spent)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
