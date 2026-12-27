"""Оценка платного прогона этапа 5. Модель не вызывается."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from assistant_api.norms.forms import normalize_form
from assistant_api.norms.path import TOPIC, NormPath
from assistant_api.norms.store import NormsStore
from assistant_api.norms.text import working_text
from assistant_api.pricing import PriceBook
from assistant_api.request_log import RequestLog
from assistant_api.settings import PROJECT_ROOT, load_settings

DEV2 = PROJECT_ROOT / "assistant_api" / "data" / "qa" / "qa_dev2.yaml"
DB = PROJECT_ROOT / "data" / "norms.db"
CALL2_MAX_TOKENS = 2000
CALL1_MAX_TOKENS = 800
RAG_MEASURED_RUB = 0.078


def main() -> int:
    settings = load_settings()
    questions = yaml.safe_load(DEV2.read_text(encoding="utf-8"))["questions"]
    store = NormsStore(DB)
    path = NormPath(store)
    norms = path.published_norms()
    forms = {
        row["normalized"]
        for row in store._conn.execute("SELECT normalized FROM question_forms")
    }
    packed = path._pack_text(norms)
    working = path.working_text()
    complete = path.document_complete()
    titles = "\n".join(path.section_titles())
    store.close()

    prices = PriceBook()
    safety = settings.PRICE_SAFETY_FACTOR
    model = settings.LLM_MODEL
    call1_questions = 0
    call2_questions = 0
    reserve = 0.0
    expected = 0.0
    for question in questions:
        text = question["question"]
        matched = normalize_form(text) in forms
        need_call1 = not matched and bool(norms)
        # Верхняя граница: формулировка закрывает вопрос без шага 7,
        # остальные вопросы могут дойти до вызова 2.
        need_call2 = not (complete and matched)
        if need_call1:
            call1_questions += 1
            messages = [
                {"role": "system", "content": TOPIC},
                {"role": "user", "content": text + "\n" + titles + "\n" + packed},
            ]
            payload = {"messages": messages, "max_completion_tokens": CALL1_MAX_TOKENS}
            reserve += prices.reserve(kind="call1", model=model, payload=payload, safety_factor=safety)
            expected += prices.reserve(kind="call1", model=model, payload=payload, safety_factor=1.0)
        if need_call2:
            call2_questions += 1
            messages = [
                {"role": "system", "content": TOPIC},
                {"role": "user", "content": text + "\n" + working},
            ]
            payload = {"messages": messages, "max_completion_tokens": CALL2_MAX_TOKENS}
            reserve += prices.reserve(kind="call2", model=model, payload=payload, safety_factor=safety)
            expected += prices.reserve(kind="call2", model=model, payload=payload, safety_factor=1.0)
        reserve += RAG_MEASURED_RUB * safety
        expected += RAG_MEASURED_RUB

    log = RequestLog(settings)
    spent_day = 0.0
    spent_month = 0.0
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        now = datetime.now(ZoneInfo(settings.DISPLAY_TZ))
        day = now.date().isoformat()
        month = day[:7]
        with log._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(budget_amount_rub), 0) FROM spend_ledger WHERE day_local = ? AND state != 'failed_no_charge'",
                (day,),
            ).fetchone()
            spent_day = float(row[0])
            row = conn.execute(
                "SELECT COALESCE(SUM(budget_amount_rub), 0) FROM spend_ledger WHERE month_local = ? AND state != 'failed_no_charge'",
                (month,),
            ).fetchone()
            spent_month = float(row[0])
    finally:
        pass

    print("вопросов", len(questions))
    print("формулировка без вызова 1", len(questions) - call1_questions)
    print("вызов 1", call1_questions)
    print("вызов 2", call2_questions)
    print("чистый RAG", len(questions))
    print("руководство разобрано полностью", complete)
    print("резерв с запасом", round(reserve, 4))
    print("оценка без запаса", round(expected, 4))
    print("сегодня уже учтено", round(spent_day, 4), "из", settings.BUDGET_DAILY_RUB)
    print("месяц уже учтено", round(spent_month, 4), "из", settings.BUDGET_MONTHLY_RUB)
    print("отдельная сумма этапа не названа")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
