from __future__ import annotations

import re

from assistant_api.qa_layer.matcher import QADecision


def _source_label(source: str) -> str:
    if source.startswith("Раздел ") and source.endswith(". Общие положения"):
        number = source[len("Раздел ") : -len(". Общие положения")]
        return f"разд. {number}, общие положения"
    if source.startswith("Глоссарий: "):
        term = source[len("Глоссарий: ") :]
        return f"глоссарий, «{term}»"
    return str(source)


def format_direct(decision: QADecision, *, ref_notices=None) -> str:
    rec = decision.record or {}
    sources = rec.get("source") or []
    labels = [_source_label(str(source)) for source in sources]
    src_s = ", ".join(labels)
    if sources and not labels[0].startswith(("разд. ", "глоссарий,")):
        src_s = "п. " + src_s
    notice_text = ""
    if ref_notices:
        from assistant_api.external_docs import format_ref_notices

        formatted = format_ref_notices(ref_notices)
        notice_text = f"\n\n{formatted}" if formatted else ""
    return f"{rec.get('answer','')}{notice_text}\n\nИсточник: {src_s}. Проверенный ответ ({decision.qa_id})."


def numbers_with_units(text: str) -> list[str]:
    return re.findall(r"\d+(?:[.,]\d+)?\s*(?:мин|ч|л|мл|%|°C|м/с|месяц(?:а|ев)?)", text or "", flags=re.I)


def hybrid_numbers_ok(answer: str, verified: str, chunks: str, question: str) -> bool:
    allowed = verified + " " + chunks + " " + question
    for item in numbers_with_units(answer):
        token = item.split()[0]
        if token not in allowed and item not in allowed:
            return False
    return True
