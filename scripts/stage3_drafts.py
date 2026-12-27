"""Черновики норм по разделам. Модель не утверждает нормы."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from assistant_api.norms.markup import markup_working_text
from assistant_api.norms.text import overlaps_context
from assistant_api.pricing import PriceBook
from assistant_api.settings import PROJECT_ROOT

CAP_RUB = 4.06
MAX_OUTPUT_TOKENS = 800
REVISION_ID = "al-3u-m6-to-v3"
DB_PATH = PROJECT_ROOT / "data" / "norms.db"
STATE_PATH = PROJECT_ROOT / "reports" / "stage3_drafts_state.json"
TYPES = {"значение", "периодичность", "требование", "запрет", "действие", "порядок действий", "отсылка"}


def build_messages(section_title: str, section_text: str) -> list[dict[str, str]]:
    instruction = (
        "Извлеки из раздела все нормы обслуживания. "
        "Верни только JSON вида "
        '{"items": [{"quote": "дословный фрагмент", "type": "требование", '
        '"topic": "предмет", "applies_when": ""}]}. '
        "Включи каждый пункт списка, каждый запрет, каждую периодичность, "
        "трудоёмкость, значение и каждое предложение с требованием или действием. "
        "quote копируй посимвольно из раздела: целое предложение или целый пункт списка. "
        "Строки «Контекст:» и заголовки не цитируй. "
        "Пустой список items допустим только если в разделе нет ни одного такого предложения и ни одного пункта. "
        "Не утверждай норму."
    )
    return [
        {"role": "system", "content": instruction},
        {"role": "user", "content": "Раздел: " + section_title + "\n\n" + section_text},
    ]


def parse_items(raw: str) -> list[dict]:
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    data = json.loads(text)
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ValueError("нет списка items")
    return [item for item in items if isinstance(item, dict)]


def propose_quote(full_text: str, section_start: int, section_end: int, quote: str, markup) -> dict | None:
    fragment = quote.strip()
    if not fragment:
        return None
    start = full_text.find(fragment, section_start, section_end)
    if start < 0:
        return None
    end = start + len(fragment)
    if overlaps_context(full_text, start, end):
        return None
    container = None
    for span in markup.spans:
        if span.kind in {"item", "sentence"} and span.start <= start and end <= span.end:
            container = span
            break
    if container is None:
        return None
    leads = [
        span.text
        for span in markup.lead_ins()
        if span.start in container.lead_in_starts
    ]
    return {
        "quote": container.text,
        "start": container.start,
        "end": container.end,
        "lead_ins": leads,
    }


def reserve_rub(prices: PriceBook, messages: list[dict[str, str]]) -> float:
    return prices.reserve(
        kind="generate",
        model="openai/gpt-6-luna",
        payload={"messages": messages, "max_completion_tokens": MAX_OUTPUT_TOKENS},
        safety_factor=1.2,
    )


def load_state() -> dict:
    if not STATE_PATH.exists():
        return {"done": [], "spent": 0.0, "drafts": 0}
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def canned_checks() -> None:
    messages = build_messages("4.1", "Текст {не поле}")
    assert "{не поле}" in messages[1]["content"]
    source = (
        "4.2.2. ЗАПРЕТЫ\n"
        "Контекст: Автолифт › 4.2.2\n"
        "При техническом обслуживании запрещается:\n"
        "производить смазку и очистку работающего двигателя;\n"
    )
    markup = markup_working_text(source)
    assert propose_quote(source, 0, len(source), "Контекст: Автолифт › 4.2.2", markup) is None
    accepted = propose_quote(source, 0, len(source), "производить смазку", markup)
    assert accepted is not None
    assert accepted["quote"].endswith(";")
    assert accepted["lead_ins"] == ["При техническом обслуживании запрещается:"]
    assert propose_quote(source, 0, len(source), "этого нет в тексте", markup) is None
    assert parse_items('{"items": [{"quote": "а"}]}')[0]["quote"] == "а"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    canned_checks()
    if args.check:
        return 0

    from assistant_api.context import RequestContext
    from assistant_api.llm_client import LLMError
    from assistant_api.norms.store import NormsStore
    from assistant_api.process_lock import ProcessLock
    from assistant_api.rag_pipeline import RAGPipeline
    from assistant_api.request_log import RequestLog
    from assistant_api.settings import load_settings

    settings = load_settings(
        cli_overrides={
            "QA_LAYER_ENABLED": "false",
            "QA_MODE": "off",
            "EXACT_CACHE_ENABLED": "false",
            "SEMANTIC_CACHE_ENABLED": "false",
        }
    )
    store = NormsStore(DB_PATH)
    prices = PriceBook()
    state = load_state()
    kept = {
        row["section_id"]
        for row in store._conn.execute(
            """
            SELECT DISTINCT v.section_id
            FROM norm_versions v
            JOIN norms n ON n.norm_id = v.norm_id AND n.current_version = v.version
            WHERE n.norm_id LIKE 'n-d-%'
            """
        )
    }
    state["done"] = sorted(kept)
    save_state(state)
    text = store.revision_text(REVISION_ID)
    markup = markup_working_text(text)
    sections = store._conn.execute(
        """
        SELECT section_id, title, char_start, char_end
        FROM sections WHERE revision_id = ? ORDER BY char_start
        """,
        (REVISION_ID,),
    ).fetchall()
    pipeline = RAGPipeline(settings=settings)
    request_log = pipeline.request_log or RequestLog(settings)
    client = pipeline.llm_client
    summary = request_log.budget_summary()
    print(
        "уже сегодня",
        round(summary["day"]["spent"], 4),
        "из",
        summary["day"]["limit"],
        "этот запуск не больше",
        CAP_RUB,
    )
    done = set(state["done"])
    spent = float(state["spent"])
    request_no = 0
    try:
        with ProcessLock(settings.data_dir(), "stage3"):
            for section in sections:
                if section["section_id"] in done:
                    continue
                chunk = text[section["char_start"] : section["char_end"]]
                messages = build_messages(section["title"], chunk)
                reserve = reserve_rub(prices, messages)
                if round(spent + reserve, 4) > CAP_RUB:
                    print("стоп: резерв следующего раздела превысил", CAP_RUB)
                    save_state(state)
                    return 2
                request_no += 1
                context = RequestContext(
                    request_no=request_no,
                    session_id="stage3:" + section["section_id"],
                    source="eval",
                )
                request_log.create_request(context, section["title"])
                try:
                    result = client.chat(
                        messages,
                        kind="generate",
                        max_completion_tokens=MAX_OUTPUT_TOKENS,
                        response_format={"type": "json_object"},
                        request_uuid=context.request_uuid,
                        origin=context.origin,
                    )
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
                            "total_ms": 0,
                        },
                    )
                    print("технический останов", section["section_id"], exc.error_type)
                    save_state(state)
                    return 3
                cost = _ledger_cost(request_log, context.request_uuid)
                request_log.finalize(
                    context,
                    {
                        "status": "ok",
                        "answer": result.content,
                        "answer_source": "none",
                        "finish_reason": result.finish_reason,
                        "total_ms": 0,
                    },
                )
                accepted = 0
                try:
                    items = parse_items(result.content)
                except (ValueError, json.JSONDecodeError):
                    items = []
                for item in items:
                    proposed = propose_quote(
                        text,
                        section["char_start"],
                        section["char_end"],
                        str(item.get("quote") or ""),
                        markup,
                    )
                    if proposed is None:
                        continue
                    if _quote_exists(store, proposed["quote"]):
                        continue
                    norm_type = item.get("type") if item.get("type") in TYPES else "требование"
                    topic_id = _topic(store, str(item.get("topic") or section["title"]))
                    norm_id = _next_norm_id(store)
                    store.add_draft(
                        norm_id=norm_id,
                        revision_id=REVISION_ID,
                        section_id=section["section_id"],
                        quote=proposed["quote"],
                        char_start=proposed["start"],
                        char_end=proposed["end"],
                        norm_type=norm_type,
                        topic_id=topic_id,
                        lead_ins=proposed["lead_ins"],
                        applies_when=str(item.get("applies_when") or ""),
                    )
                    accepted += 1
                    state["drafts"] = int(state["drafts"]) + 1
                spent = round(spent + cost, 4)
                state["spent"] = spent
                done.add(section["section_id"])
                state["done"] = sorted(done)
                save_state(state)
                raw_path = STATE_PATH.with_name("stage3_drafts_raw.jsonl")
                with raw_path.open("a", encoding="utf-8") as raw_file:
                    raw_file.write(
                        json.dumps(
                            {
                                "section_id": section["section_id"],
                                "accepted": accepted,
                                "answer": result.content,
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                print(section["section_id"], "черновиков", accepted, "расход", spent, flush=True)
                time.sleep(0.2)
    finally:
        store.close()
    print("готово", state["drafts"], "черновиков, расход", state["spent"])
    return 0


def _ledger_cost(request_log, request_uuid: str) -> float:
    with request_log._connect() as conn:
        row = conn.execute(
            """
            SELECT COALESCE(SUM(COALESCE(cost_rub, budget_amount_rub, reserved_rub)), 0)
            FROM spend_ledger WHERE request_uuid = ?
            """,
            (request_uuid,),
        ).fetchone()
    return float(row[0] or 0)


def _quote_exists(store, quote: str) -> bool:
    row = store._conn.execute(
        """
        SELECT 1 FROM norm_versions v
        JOIN norms n ON n.norm_id = v.norm_id AND n.current_version = v.version
        WHERE v.quote = ? AND v.state != 'отклонена'
        """,
        (quote,),
    ).fetchone()
    return row is not None


def _next_norm_id(store) -> str:
    row = store._conn.execute(
        "SELECT norm_id FROM norms WHERE norm_id LIKE 'n-d-%' ORDER BY norm_id DESC LIMIT 1"
    ).fetchone()
    number = 0 if row is None else int(row["norm_id"].rsplit("-", 1)[-1])
    return f"n-d-{number + 1:04d}"


def _topic(store, title: str) -> str:
    clean = " ".join(title.split())[:180] or "без названия"
    row = store._conn.execute(
        "SELECT topic_id FROM topics WHERE title = ?",
        (clean,),
    ).fetchone()
    if row is not None:
        return row["topic_id"]
    count = store._conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
    topic_id = f"t-d-{count + 1:04d}"
    store.add_topic(topic_id, clean)
    return topic_id


if __name__ == "__main__":
    raise SystemExit(main())
