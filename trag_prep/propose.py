"""Предложения P1–P4. Без --allow-paid запрос к модели не отправляется."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any, Callable

import yaml

from trag_prep.errors import PrepError
from trag_prep.glossary import lemma_key, load_entries, merge_entry, normalize_glossary_row, save_entries, term_key
from trag_prep.io_text import sha256_bytes, write_json, write_text
from trag_prep.profiles import PREP_ROOT, PROJECT_ROOT, load_document, load_profile, load_yaml
from trag_prep.prompts import PROMPT_IDS, assembled_request, load_prompt
from trag_prep.questions import _next_id, load_decisions, save_decisions
from trag_prep.verify import parse_answer, verify_answer

Caller = Callable[[str], dict[str, Any]]


def load_prep_settings() -> dict[str, Any]:
    data = load_yaml(PREP_ROOT / "settings.yaml") or {}
    return {
        "temperature": float(data.get("temperature", 0)),
        "daily_limit_rub": float(data.get("daily_limit_rub", 1000)),
        "max_tokens": int(data.get("max_tokens", 12000)),
        "timeout_s": _timeout_s(data.get("timeout_s")),
    }


def _timeout_s(value: Any) -> float:
    if value in (None, ""):
        raw = os.environ.get("LLM_TIMEOUT_S") or 60
    else:
        raw = value
    try:
        timeout = float(raw)
    except (TypeError, ValueError):
        timeout = 60.0
    return min(600.0, max(30.0, timeout))


def save_prep_settings(settings: dict[str, Any]) -> dict[str, Any]:
    current = load_prep_settings()
    if "daily_limit_rub" in settings:
        current["daily_limit_rub"] = float(settings["daily_limit_rub"])
    if "temperature" in settings:
        current["temperature"] = float(settings["temperature"])
    if "timeout_s" in settings:
        current["timeout_s"] = _timeout_s(settings.get("timeout_s"))
    write_text(PREP_ROOT / "settings.yaml", yaml.safe_dump(current, allow_unicode=True, sort_keys=False))
    return current


def model_info() -> dict[str, Any]:
    model = os.environ.get("LLM_MODEL") or "openai/gpt-6-luna"
    prices = load_yaml(PROJECT_ROOT / "config" / "prices.yaml") or {}
    row = ((prices.get("models") or {}).get(model) or {})
    return {
        "model": model,
        "temperature": load_prep_settings()["temperature"],
        "price_known": bool(row),
        "input_rub_per_million": row.get("input_rub_per_million"),
        "output_rub_per_million": row.get("output_rub_per_million"),
        "key_present": bool(os.environ.get("PROXYAPI_API_KEY")),
    }


def spent_today() -> float:
    path = PREP_ROOT / "spend.jsonl"
    if not path.is_file():
        return 0.0
    today = date.today().isoformat()
    total = 0.0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line:
            continue
        row = json.loads(line)
        if row.get("date") == today:
            total += float(row.get("rub") or 0)
    return round(total, 4)


def estimate_request(text: str) -> dict[str, Any]:
    info = model_info()
    settings = load_prep_settings()
    tokens = max(1, len(text) // 3)
    output = settings["max_tokens"]
    if not info["price_known"]:
        return {"tokens": tokens, "rub": None, "price_known": False}
    rub = (
        tokens * float(info["input_rub_per_million"])
        + output * float(info["output_rub_per_million"])
    ) / 1_000_000
    return {"tokens": tokens, "rub": round(rub, 4), "price_known": True}


def budget_state() -> dict[str, Any]:
    settings = load_prep_settings()
    spent = spent_today()
    limit = settings["daily_limit_rub"]
    return {
        "limit": limit,
        "spent": spent,
        "left": round(limit - spent, 4),
        "timeout_s": settings["timeout_s"],
        **model_info(),
    }


def propose_document(
    document_dir: Path,
    *,
    allow_paid: bool = False,
    limit_rub: float | None = None,
    prompt_ids: tuple[str, ...] = PROMPT_IDS,
    caller: Caller | None = None,
    trial: bool = False,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    if not allow_paid:
        raise PrepError(
            "Платный запрос не отправлен.",
            "propose",
            "подтвердить запуск и указать предел суммы",
        )
    cleaned = _cleaned(document_dir)
    paragraphs = [
        {"id": row.get("id"), "number": row.get("number"), "kind": row.get("kind"), "text": row.get("text")}
        for row in cleaned
    ]
    reports: list[dict[str, Any]] = []
    done: list[str] = []
    total = len(prompt_ids)
    for index, prompt_id in enumerate(prompt_ids, start=1):
        _note(
            on_progress,
            prompt=prompt_id,
            stage=index,
            total=total,
            percent=int(100 * (index - 1) / total) if total else 0,
            message=f"Готовится запрос {prompt_id}.",
            done=list(done),
            reports=list(reports),
        )
        request_text = assembled_request(document_dir, prompt_id, paragraphs)
        estimate = estimate_request(request_text)
        _check_budget(estimate, limit_rub)
        _note(on_progress, message=f"Ждём ответ модели по {prompt_id}.")
        raw = caller(request_text) if caller else _call_model(request_text)
        answer = raw.get("text") if isinstance(raw, dict) else str(raw)
        cost = float(raw.get("rub") or estimate.get("rub") or 0) if isinstance(raw, dict) else float(estimate.get("rub") or 0)
        _add_spend(cost, prompt_id)
        out = document_dir / "out" / "propose"
        out.mkdir(parents=True, exist_ok=True)
        write_text(out / f"{prompt_id}.txt", answer)
        finish = raw.get("finish_reason") if isinstance(raw, dict) else None
        http_status = raw.get("http_status") if isinstance(raw, dict) else None
        write_json(
            out / f"{prompt_id}.json",
            {
                "prompt": prompt_id,
                "sha256": load_prompt(document_dir, prompt_id)["sha256"],
                "model": model_info()["model"],
                "rub": cost,
                "trial": trial,
                "finish_reason": finish,
                "http_status": http_status,
            },
        )
        _note(on_progress, message=f"Проверяется ответ {prompt_id}.")
        report = _report_answer(
            document_dir,
            prompt_id,
            answer,
            cleaned,
            cost,
            trial,
            finish_reason=finish,
            http_status=http_status,
        )
        reports.append(report)
        done.append(_done_line(report))
        _note(
            on_progress,
            percent=int(100 * index / total) if total else 100,
            message=done[-1],
            done=list(done),
            reports=list(reports),
        )
    return {"ok": True, "reports": reports, "budget": budget_state()}


def _note(on_progress: Callable[[dict[str, Any]], None] | None, **fields: Any) -> None:
    if on_progress:
        on_progress(fields)


def _done_line(report: dict[str, Any]) -> str:
    prompt = report.get("prompt") or ""
    if report.get("error"):
        return f"{prompt}: {report['error']}"
    code = report.get("http_status")
    finish = report.get("finish_reason") or "не указано"
    code_text = f"код {code}" if code else "код не указан"
    return (
        f"{prompt}: ответ получен, {code_text}, завершение {finish}. "
        f"Принято {report.get('accepted', 0)}, отклонено {report.get('rejected', 0)}, {report.get('rub', 0)} ₽"
    )


def _report_answer(
    document_dir: Path,
    prompt_id: str,
    answer: str,
    cleaned: list[dict[str, Any]],
    cost: float,
    trial: bool,
    finish_reason: Any = None,
    http_status: Any = None,
) -> dict[str, Any]:
    meta = {"finish_reason": finish_reason or "", "http_status": http_status}
    if not str(answer or "").strip():
        reason = "Модель вернула пустой ответ."
        if finish_reason:
            reason = f"Модель вернула пустой ответ. Завершение: {finish_reason}."
        return {"prompt": prompt_id, "accepted": 0, "rejected": 1, "error": reason, "rub": cost, "answer": None, **meta}
    try:
        data = parse_answer(answer)
    except (ValueError, json.JSONDecodeError):
        return {"prompt": prompt_id, "accepted": 0, "rejected": 1, "error": "Ответ модели не JSON.", "rub": cost, "answer": None, **meta}
    profile = load_profile(str(load_document(document_dir)["profile"]))
    checked = verify_answer(
        prompt_id,
        data,
        cleaned,
        critical_words=list(profile.get("critical_words") or []),
        generic_titles=list(profile.get("generic_titles") or []),
    )
    if not trial:
        _apply_proposals(document_dir, prompt_id, checked["accepted"], load_prompt(document_dir, prompt_id)["sha256"])
    return {
        "prompt": prompt_id,
        "accepted": len(checked["accepted"]),
        "rejected": len(checked["rejected"]),
        "rejected_rows": checked["rejected"],
        "answer": data if trial else None,
        "rub": cost,
        "error": "",
        "finish_reason": finish_reason or "",
        "http_status": http_status,
        "message": _success_message(http_status, finish_reason),
    }


def _success_message(http_status: Any, finish_reason: Any) -> str:
    code = f"код {http_status}" if http_status else "код не указан"
    finish = finish_reason or "не указано"
    if finish_reason == "length":
        return f"Ответ получен, {code}, но модель остановилась по пределу длины."
    if finish_reason and finish_reason != "stop":
        return f"Ответ получен, {code}, завершение {finish}."
    return f"Ответ получен, {code}, завершение {finish}."


def _check_budget(estimate: dict[str, Any], limit_rub: float | None) -> None:
    if not estimate.get("price_known") or estimate.get("rub") is None:
        raise PrepError("Цена модели неизвестна.", "propose", "проверить тариф модели")
    budget = budget_state()
    cap = budget["left"] if limit_rub is None else min(float(limit_rub), budget["left"])
    if estimate["rub"] > cap:
        raise PrepError(
            f"Оценка {estimate['rub']} ₽ больше доступного предела {cap} ₽.",
            "propose",
            "уменьшить запрос или увеличить предел",
        )


def _call_model(text: str) -> dict[str, Any]:
    key = os.environ.get("PROXYAPI_API_KEY") or ""
    if not key:
        raise PrepError("Ключ доступа не задан.", "модель", "задать ключ в настройках проекта")
    settings = load_prep_settings()
    info = model_info()
    timeout = float(settings["timeout_s"])
    base = (os.environ.get("PROXYAPI_BASE_URL") or "https://api.proxyapi.ru/v1").rstrip("/")
    payload = {
        "model": info["model"],
        "temperature": settings["temperature"],
        "max_tokens": settings["max_tokens"],
        "max_completion_tokens": settings["max_tokens"],
        "reasoning_effort": os.environ.get("LLM_REASONING_EFFORT") or "none",
        "messages": [{"role": "user", "content": text}],
    }
    body, http_status = _post_model(base + "/chat/completions", payload, key, timeout)
    choice = ((body.get("choices") or [{}])[0]) or {}
    text_out = _message_text(choice.get("message") or {})
    finish = str(choice.get("finish_reason") or "")
    if not text_out.strip():
        reason = f"Модель вернула пустой ответ. Код {http_status}."
        if finish:
            reason = f"Модель вернула пустой ответ. Код {http_status}. Завершение: {finish}."
        raise PrepError(reason, "модель", "повторить запуск или проверить настройки модели")
    usage = body.get("usage") or {}
    info = model_info()
    rub = None
    if info["price_known"]:
        rub = (
            int(usage.get("prompt_tokens") or 0) * float(info["input_rub_per_million"])
            + int(usage.get("completion_tokens") or 0) * float(info["output_rub_per_million"])
        ) / 1_000_000
    return {"text": text_out, "rub": rub, "finish_reason": finish, "http_status": http_status}


_HTTP_HELP = {
    400: ("Поставщик модели отклонил запрос.", "проверить промпт и настройки модели"),
    401: ("Ключ доступа отклонён.", "проверить ключ в настройках проекта"),
    403: ("Доступ к модели запрещён.", "проверить ключ и доступ к модели"),
    404: ("Адрес модели не найден.", "проверить адрес поставщика"),
    408: ("Поставщик модели не дождался запроса.", "повторить позже"),
    429: ("Слишком много запросов к модели.", "подождать и повторить"),
    500: ("Поставщик модели сообщил о внутренней ошибке.", "повторить позже"),
    502: ("Поставщик модели временно недоступен.", "повторить позже"),
    503: ("Модель сейчас недоступна.", "повторить позже"),
    504: ("Поставщик модели не ответил вовремя.", "увеличить время ожидания и повторить"),
}


def explain_http_error(code: int, detail: str = "") -> tuple[str, str]:
    happened, action = _HTTP_HELP.get(int(code), ("Модель не ответила.", "повторить позже"))
    text = f"{happened} Код {int(code)}."
    clean = " ".join(str(detail or "").split())
    if clean:
        text = f"{text} {clean[:200]}"
    return text, action


def _http_detail(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read().decode("utf-8", errors="replace")
    except OSError:
        return str(exc.reason or "")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return raw
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err.get("code") or "")
        return str(data.get("message") or data.get("error") or "")
    return raw


def _post_model(url: str, payload: dict[str, Any], key: str, timeout: float) -> tuple[dict[str, Any], int]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200) or 200)
            raw = response.read().decode("utf-8")
            try:
                return json.loads(raw), status
            except json.JSONDecodeError:
                raise PrepError(
                    f"Поставщик модели вернул ответ не в JSON. Код {status}.",
                    "модель",
                    "повторить позже",
                ) from None
    except urllib.error.HTTPError as exc:
        detail = _http_detail(exc)
        if exc.code == 400 and "temperature" in detail.lower() and "temperature" in payload:
            retry = dict(payload)
            retry.pop("temperature", None)
            return _post_model(url, retry, key, timeout)
        happened, action = explain_http_error(exc.code, detail)
        raise PrepError(happened, "модель", action) from None
    except urllib.error.URLError as exc:
        reason = str(getattr(exc, "reason", "") or exc)
        if "timed out" in reason.lower() or isinstance(getattr(exc, "reason", None), TimeoutError):
            raise PrepError(
                f"Модель не ответила за {timeout:g} с.",
                "модель",
                "увеличить время ожидания на экране Промпты и повторить",
            ) from None
        raise PrepError("Нет связи с моделью.", "модель", "проверить сеть и повторить") from None
    except TimeoutError:
        raise PrepError(
            f"Модель не ответила за {timeout:g} с.",
            "модель",
            "увеличить время ожидания на экране Промпты и повторить",
        ) from None


def _message_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text") or item.get("content") or ""))
        return "".join(parts)
    return ""


def _apply_proposals(document_dir: Path, prompt_id: str, rows: list[dict[str, Any]], prompt_sha: str) -> None:
    decisions = load_decisions(document_dir)
    if prompt_id == "P1":
        for row in rows:
            card = next((item for item in decisions if item.get("type") == "title" and item.get("target") == row.get("target")), None)
            if card is None or card.get("status") in {"approved", "rejected"}:
                continue
            card["options"] = list(row.get("values") or [])
            card["found_by"] = "ai"
            card["prompt"] = prompt_id
            card["prompt_sha256"] = prompt_sha
            card["note"] = "Предложение ИИ"
    elif prompt_id == "P2":
        for row in rows:
            if "before" in row:
                card = _ai_card("edit", str(row.get("id")), str(row.get("reason") or "Предложение правки."), row, prompt_id, prompt_sha)
            else:
                card = _ai_card("conflict", ",".join(row.get("ids") or []), str(row.get("question") or ""), row, prompt_id, prompt_sha)
            card["id"] = f"C-{_next_id(decisions):03d}"
            decisions.append(card)
    elif prompt_id == "P3":
        entries = load_entries(document_dir)
        known = {lemma_key(item.get("canonical")) or term_key(item.get("canonical")): item for item in entries}
        for row in rows:
            row = normalize_glossary_row({**row, "variants": list(row.get("same_in_doc") or row.get("variants") or [])})
            name = str(row.get("canonical") or "").strip()
            if not name:
                continue
            incoming = {
                "canonical": name,
                "type": "term",
                "node": None,
                "abbr": row.get("abbr") or [],
                "variants": row.get("variants") or [],
                "status": "proposed",
                "replace_in_text": False,
                "do_not_merge": [],
            }
            key = lemma_key(name) or term_key(name)
            if key in known:
                merge_entry(known[key], incoming)
                continue
            entries.append(incoming)
            known[key] = incoming
        save_entries(document_dir, entries)
        from trag_prep.queries import apply_p3_query_rows

        apply_p3_query_rows(document_dir, rows)
    elif prompt_id == "P4":
        for row in rows:
            card = next((item for item in decisions if item.get("type") == "group" and item.get("target") == row.get("from_id")), None)
            if card is None or card.get("status") in {"approved", "rejected"}:
                continue
            card["options"] = list(row.get("values") or [])
            card["found_by"] = "ai"
            card["prompt"] = prompt_id
            card["prompt_sha256"] = prompt_sha
            card["note"] = "Предложение ИИ"
    save_decisions(document_dir, decisions)


def _ai_card(kind: str, target: str, question: str, row: dict[str, Any], prompt_id: str, prompt_sha: str) -> dict[str, Any]:
    return {
        "type": kind,
        "target": target,
        "question": question,
        "quotes": [{"paragraph": str(row.get("id") or ""), "text": str(row.get("before") or (row.get("quotes") or [""])[0])}],
        "found_by": "ai",
        "answer": None,
        "before": str(row.get("before") or ""),
        "value": row.get("after"),
        "reason": None,
        "status": "proposed",
        "history": [],
        "options": row.get("options") or [],
        "prompt": prompt_id,
        "prompt_sha256": prompt_sha,
        "note": "Предложение ИИ",
    }


def _add_spend(rub: float, prompt_id: str) -> None:
    path = PREP_ROOT / "spend.jsonl"
    line = json.dumps({"date": date.today().isoformat(), "rub": rub, "prompt": prompt_id}, ensure_ascii=False)
    previous = path.read_text(encoding="utf-8") if path.is_file() else ""
    write_text(path, previous + line + "\n")


def _cleaned(document_dir: Path) -> list[dict[str, Any]]:
    path = document_dir / "out" / "cleaned.json"
    if not path.is_file():
        raise PrepError("Текста ещё нет.", "сборка", "сначала выполнить сборку")
    return json.loads(path.read_text(encoding="utf-8"))
