"""Предложения P1–P7. Без --allow-paid запрос к модели не отправляется."""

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
from trag_prep.prompts import PROMPT_IDS, assembled_request, canonical_prompt_id, load_prompt, migrate_saved_prompts
from trag_prep.questions import _next_id, load_decisions, save_decisions
from trag_prep.verify import parse_answer, salvage_answer, verify_answer

Caller = Callable[[str], dict[str, Any]]


def load_prep_settings() -> dict[str, Any]:
    data = load_yaml(PREP_ROOT / "settings.yaml") or {}
    return {
        "temperature": float(data.get("temperature", 0)),
        "daily_limit_rub": float(data.get("daily_limit_rub", 1000)),
        "max_tokens": int(data.get("max_tokens", 12000)),
        "timeout_s": _timeout_s(data.get("timeout_s")),
        "part_chars": int(data.get("part_chars", 6000)),
        "input_chars": int(data.get("input_chars", 30000)),
        "context_bytes": int(data.get("context_bytes", 400)),
        "variant_chars": int(data.get("variant_chars", 80)),
        "variant_count": int(data.get("variant_count", 5)),
        "pair_batch": int(data.get("pair_batch", 12)),
        "term_batch": int(data.get("term_batch", 8)),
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
    if "max_tokens" in settings:
        current["max_tokens"] = int(settings["max_tokens"])
    if "part_chars" in settings:
        current["part_chars"] = int(settings["part_chars"])
    if "input_chars" in settings:
        current["input_chars"] = int(settings["input_chars"])
    if "context_bytes" in settings:
        current["context_bytes"] = int(settings["context_bytes"])
    if "variant_chars" in settings:
        current["variant_chars"] = int(settings["variant_chars"])
    if "variant_count" in settings:
        current["variant_count"] = int(settings["variant_count"])
    if "pair_batch" in settings:
        current["pair_batch"] = int(settings["pair_batch"])
    if "term_batch" in settings:
        current["term_batch"] = int(settings["term_batch"])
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
    part_id: str | None = None,
    continue_run: bool = True,
) -> dict[str, Any]:
    if not allow_paid:
        raise PrepError(
            "Платный запрос не отправлен.",
            "propose",
            "подтвердить запуск и указать предел суммы",
        )
    cleaned = _cleaned(document_dir)
    migrate_saved_prompts(document_dir)
    prompt_ids = tuple(canonical_prompt_id(item) for item in prompt_ids)
    reports: list[dict[str, Any]] = []
    done: list[str] = []
    finished = 0
    if part_id:
        jobs = _jobs(document_dir, cleaned, prompt_ids, part_id=part_id, continue_run=continue_run)
        finished = _run_jobs(
            document_dir,
            cleaned,
            jobs,
            reports,
            done,
            finished=finished,
            total=len(jobs),
            limit_rub=limit_rub,
            caller=caller,
            trial=trial,
            on_progress=on_progress,
        )
        if not trial and jobs:
            _merge_ready(document_dir, (jobs[0]["prompt"],), cleaned)
            problem = _check_prompt_result(document_dir, jobs[0]["prompt"], reports)
            if problem:
                reports.append(_stop_report(jobs[0]["prompt"], problem))
        return {"ok": True, "reports": reports, "budget": budget_state()}

    for prompt_id in prompt_ids:
        _note(
            on_progress,
            prompt=prompt_id,
            waiting=False,
            message=f"Готовится {prompt_id}.",
            done=list(done),
            reports=list(reports),
        )
        jobs = _jobs(document_dir, cleaned, (prompt_id,), part_id=None, continue_run=continue_run)
        total = finished + len(jobs)
        stopped = _run_jobs(
            document_dir,
            cleaned,
            jobs,
            reports,
            done,
            finished=finished,
            total=total,
            limit_rub=limit_rub,
            caller=caller,
            trial=trial,
            on_progress=on_progress,
        )
        finished += len(jobs)
        prompt_reports = [row for row in reports if row.get("prompt") == prompt_id]
        failed = next((row for row in prompt_reports if row.get("error") or row.get("partial")), None)
        if failed or stopped:
            problem = str((failed or {}).get("error") or "ответ оборван")
            _note(
                on_progress,
                prompt=prompt_id,
                waiting=False,
                message=f"{prompt_id}: остановка. {problem}",
                done=list(done),
                reports=list(reports),
            )
            break
        if not trial:
            _merge_ready(document_dir, (prompt_id,), cleaned)
            problem = _check_prompt_result(document_dir, prompt_id, prompt_reports)
            if problem:
                reports.append(_stop_report(prompt_id, problem))
                done.append(f"{prompt_id}: {problem}")
                _note(
                    on_progress,
                    prompt=prompt_id,
                    waiting=False,
                    message=f"{prompt_id}: остановка. {problem}",
                    done=list(done),
                    reports=list(reports),
                )
                break
            _note(
                on_progress,
                prompt=prompt_id,
                waiting=False,
                message=f"{prompt_id}: результат проверен.",
                done=list(done),
                reports=list(reports),
            )
        else:
            _note(
                on_progress,
                prompt=prompt_id,
                waiting=False,
                message=f"{prompt_id}: пробный ответ проверен.",
                done=list(done),
                reports=list(reports),
            )
    return {"ok": True, "reports": reports, "budget": budget_state()}


def _run_jobs(
    document_dir: Path,
    cleaned: list[dict[str, Any]],
    jobs: list[dict[str, Any]],
    reports: list[dict[str, Any]],
    done: list[str],
    *,
    finished: int,
    total: int,
    limit_rub: float | None,
    caller: Caller | None,
    trial: bool,
    on_progress: Callable[[dict[str, Any]], None] | None,
) -> bool:
    settings = load_prep_settings()
    for offset, job in enumerate(jobs, start=1):
        prompt_id = job["prompt"]
        index = finished + offset
        _note(
            on_progress,
            prompt=prompt_id,
            part=job["part_id"],
            stage=index,
            total=total,
            percent=int(100 * (index - 1) / total) if total else 0,
            waiting=False,
            message=f"Готовится запрос {job['part_id']}.",
            done=list(done),
            reports=list(reports),
        )
        request_text = job["request"]
        if len(request_text) > int(settings["input_chars"]):
            report = {
                "prompt": prompt_id,
                "part": job["part_id"],
                "accepted": 0,
                "rejected": 1,
                "error": f"Запрос части {job['part_id']} больше предела входа {settings['input_chars']}.",
                "rub": 0,
            }
            reports.append(report)
            done.append(_done_line(report))
            return True
        expected = max(200, len(request_text) // 4)
        if expected > int(settings["max_tokens"]) * 3:
            report = {
                "prompt": prompt_id,
                "part": job["part_id"],
                "accepted": 0,
                "rejected": 1,
                "error": f"Ожидаемый ответ части {job['part_id']} не помещается в предел {settings['max_tokens']}.",
                "rub": 0,
            }
            reports.append(report)
            done.append(_done_line(report))
            return True
        estimate = estimate_request(request_text)
        _check_budget(estimate, limit_rub)
        _note(on_progress, waiting=True, message=f"Ждём ответ модели по {job['part_id']}.")
        raw = caller(request_text) if caller else _call_model(request_text)
        answer = raw.get("text") if isinstance(raw, dict) else str(raw)
        cost = float(raw.get("rub") or estimate.get("rub") or 0) if isinstance(raw, dict) else float(estimate.get("rub") or 0)
        _add_spend(cost, prompt_id)
        out = document_dir / "out" / "parts"
        out.mkdir(parents=True, exist_ok=True)
        write_text(out / f"{job['part_id']}.incoming.txt", answer)
        finish = raw.get("finish_reason") if isinstance(raw, dict) else None
        http_status = raw.get("http_status") if isinstance(raw, dict) else None
        write_json(
            out / f"{job['part_id']}.json",
            {
                "prompt": prompt_id,
                "part": job["part_id"],
                "sha256": load_prompt(document_dir, prompt_id)["sha256"],
                "sha256_in": job.get("sha256_in") or "",
                "model": model_info()["model"],
                "rub": cost,
                "trial": trial,
                "finish_reason": finish,
                "http_status": http_status,
            },
        )
        _note(on_progress, waiting=False, message=f"Проверяется ответ {job['part_id']}.")
        report = _report_answer(
            document_dir,
            prompt_id,
            answer,
            cleaned,
            cost,
            True,
            finish_reason=finish,
            http_status=http_status,
        )
        report["part"] = job["part_id"]
        kept_path = out / f"{job['part_id']}.kept.json"
        if report.get("partial") and report.get("answer"):
            previous = json.loads(kept_path.read_text(encoding="utf-8")) if kept_path.is_file() else {}
            from trag_prep.merge import merge_part_answers

            combined = merge_part_answers(prompt_id, [previous, report["answer"]] if previous else [report["answer"]])
            write_json(kept_path, combined)
        if not report.get("error") and not report.get("partial"):
            if kept_path.is_file() and report.get("answer"):
                from trag_prep.merge import merge_part_answers

                previous = json.loads(kept_path.read_text(encoding="utf-8"))
                combined = merge_part_answers(prompt_id, [previous, report["answer"]])
                write_text(out / f"{job['part_id']}.txt", json.dumps(combined, ensure_ascii=False, indent=2))
                kept_path.unlink()
            else:
                write_text(out / f"{job['part_id']}.txt", answer)
        reports.append(report)
        done.append(_done_line(report))
        _note(
            on_progress,
            percent=int(100 * index / total) if total else 100,
            waiting=False,
            message=done[-1],
            done=list(done),
            reports=list(reports),
        )
        if report.get("error") or report.get("partial"):
            return True
    return False


def _check_prompt_result(document_dir: Path, prompt_id: str, prompt_reports: list[dict[str, Any]]) -> str:
    from trag_prep.glossary_work import load_work, work_path

    failed = next((row for row in prompt_reports if row.get("error") or row.get("partial")), None)
    if failed:
        return str(failed.get("error") or "ответ оборван")
    folder = document_dir / "out" / "parts"
    parts = sorted(folder.glob(f"{prompt_id}-*.txt")) if folder.is_dir() else []
    summary = document_dir / "out" / "propose" / f"{prompt_id}.txt"
    if parts and not summary.is_file():
        return "сводный ответ не собран"
    if prompt_id == "P3" and parts and not work_path(document_dir).is_file():
        return "рабочий список терминов не построен"
    if prompt_id == "P6":
        from trag_prep.glossary_work import candidate_pairs

        if candidate_pairs(load_work(document_dir)) and not parts and not summary.is_file():
            return "запросы не собраны"
    if prompt_id == "P7" and load_work(document_dir) and not parts and not summary.is_file():
        return "запросы не собраны"
    return ""


def _stop_report(prompt_id: str, problem: str) -> dict[str, Any]:
    return {"prompt": prompt_id, "accepted": 0, "rejected": 1, "error": problem, "rub": 0}


def part_request(document_dir: Path, prompt_id: str, part_id: str = "") -> str:
    cleaned = _cleaned(document_dir)
    jobs = _jobs(document_dir, cleaned, (prompt_id,), part_id=part_id or None, continue_run=False)
    if not jobs:
        paragraphs = [
            {"id": row.get("id"), "number": row.get("number"), "kind": row.get("kind"), "text": row.get("text")}
            for row in cleaned
        ]
        return assembled_request(document_dir, prompt_id, paragraphs)
    return jobs[0]["request"]


def _jobs(
    document_dir: Path,
    cleaned: list[dict[str, Any]],
    prompt_ids: tuple[str, ...],
    *,
    part_id: str | None,
    continue_run: bool,
) -> list[dict[str, Any]]:
    from trag_prep.glossary_work import candidate_pairs, load_work, pair_payload, term_payload
    from trag_prep.parts import load_plan, write_plan

    plan = load_plan(document_dir) or write_plan(document_dir, cleaned)
    by_id = {str(row.get("id")): row for row in cleaned}
    jobs: list[dict[str, Any]] = []
    settings = load_prep_settings()
    for prompt_id in prompt_ids:
        prompt_id = canonical_prompt_id(prompt_id)
        rows = list(plan.get(prompt_id) or [])
        if prompt_id == "P5":
            from trag_prep.conflicts import conflict_candidates

            rows = _batch_rows(conflict_candidates(cleaned), int(settings.get("pair_batch") or 12), "P5")
        if prompt_id == "P6":
            work = load_work(document_dir)
            pairs = candidate_pairs(work)
            rows = _batch_rows(pairs, int(settings["pair_batch"]), "P6")
        if prompt_id == "P7":
            work = load_work(document_dir)
            rows = _batch_rows(work, int(settings["term_batch"]), "P7")
        total = len(rows)
        for index, row in enumerate(rows, start=1):
            current_id = str(row.get("part_id") or f"{prompt_id}-{index:03d}")
            if part_id and current_id != part_id:
                continue
            saved = document_dir / "out" / "parts" / f"{current_id}.txt"
            if continue_run and not part_id and saved.is_file():
                continue
            if prompt_id == "P5":
                payload = list(row.get("items") or [])
                request = assembled_request(document_dir, prompt_id, payload, part_id=current_id, part_index=index, part_total=total)
            elif prompt_id == "P6":
                payload = [pair_payload(item, load_work(document_dir), cleaned) for item in row.get("items") or []]
                request = assembled_request(document_dir, prompt_id, payload, part_id=current_id, part_index=index, part_total=total)
            elif prompt_id == "P7":
                payload = [term_payload(item, cleaned) for item in row.get("items") or []]
                request = assembled_request(document_dir, prompt_id, payload, part_id=current_id, part_index=index, part_total=total)
            else:
                own = [_brief(by_id[item]) for item in row.get("ids") or [] if item in by_id]
                own = _only_missing(document_dir, prompt_id, current_id, own)
                context = [_brief(by_id[item]) for item in [*(row.get("overlap_before") or []), *(row.get("overlap_after") or [])] if item in by_id]
                request = assembled_request(
                    document_dir,
                    prompt_id,
                    own,
                    part_id=current_id,
                    part_index=index,
                    part_total=total,
                    context=context,
                )
            jobs.append(
                {
                    "prompt": prompt_id,
                    "part_id": current_id,
                    "request": request + _missing_suffix(document_dir, current_id),
                    "sha256_in": row.get("sha256_in") or "",
                }
            )
    return jobs


def _only_missing(document_dir: Path, prompt_id: str, part_id: str, own: list[dict[str, Any]]) -> list[dict[str, Any]]:
    path = document_dir / "out" / "parts" / f"{part_id}.kept.json"
    if not path.is_file() or prompt_id not in {"P1", "P2", "P4"}:
        return own
    kept = json.loads(path.read_text(encoding="utf-8"))
    done: set[str] = set()
    if prompt_id == "P1":
        done = {str(row.get("target") or "") for row in kept.get("titles") or []}
        return [row for row in own if str(row.get("number") or "") not in done]
    if prompt_id == "P2":
        done = {str(row.get("id") or "") for row in kept.get("edits") or []}
        return [row for row in own if str(row.get("id") or "") not in done]
    done = {str(row.get("from_id") or "") for row in kept.get("groups") or []}
    return [row for row in own if str(row.get("id") or "") not in done]


def _missing_suffix(document_dir: Path, part_id: str) -> str:
    path = document_dir / "out" / "parts" / f"{part_id}.kept.json"
    if not path.is_file():
        return ""
    kept = json.loads(path.read_text(encoding="utf-8"))
    if not kept:
        return ""
    body = json.dumps(kept, ensure_ascii=False, indent=2)
    return (
        "\n\nУЖЕ ПОЛУЧЕНО. Эти объекты проверять заново не нужно и повторять их нельзя:\n"
        + body
        + "\nВерни только то, чего в этом списке нет.\n"
    )


def _batch_rows(items: list[Any], size: int, prompt: str) -> list[dict[str, Any]]:
    size = max(1, size)
    rows = []
    for index in range(0, len(items), size):
        chunk = items[index:index + size]
        number = len(rows) + 1
        rows.append({"part_id": f"{prompt}-{number:03d}", "items": chunk, "chars": len(json.dumps(chunk, ensure_ascii=False))})
    return rows


def _brief(row: dict[str, Any]) -> dict[str, Any]:
    return {"id": row.get("id"), "number": row.get("number"), "kind": row.get("kind"), "text": row.get("text")}


def _merge_ready(document_dir: Path, prompt_ids: tuple[str, ...], cleaned: list[dict[str, Any]]) -> None:
    from trag_prep.glossary_work import build_work, load_work
    from trag_prep.merge import merge_part_answers
    from trag_prep.parts import load_plan
    from trag_prep.verify import parse_answer

    plan = load_plan(document_dir)
    for prompt_id in prompt_ids:
        prompt_id = canonical_prompt_id(prompt_id)
        rows = list(plan.get(prompt_id) or [])
        if prompt_id in {"P5", "P6", "P7"}:
            folder = document_dir / "out" / "parts"
            rows = [{"part_id": path.stem} for path in sorted(folder.glob(f"{prompt_id}-*.txt"))] if folder.is_dir() else []
        if not rows:
            continue
        answers = []
        ready = True
        for row in rows:
            path = document_dir / "out" / "parts" / f"{row.get('part_id')}.txt"
            if not path.is_file():
                ready = False
                break
            answers.append(parse_answer(path.read_text(encoding="utf-8")))
        if not ready:
            continue
        merged = merge_part_answers(prompt_id, answers)
        text = json.dumps(merged, ensure_ascii=False, indent=2)
        summary = document_dir / "out" / "propose" / f"{prompt_id}.txt"
        previous = summary.read_text(encoding="utf-8") if summary.is_file() else ""
        write_text(summary, text)
        report = _report_answer(document_dir, prompt_id, text, cleaned, 0, False)
        if report.get("error") or report.get("partial"):
            if previous:
                write_text(summary, previous)
            continue
        if prompt_id == "P3":
            build_work(document_dir, report.get("accepted_rows") or [], cleaned)
        if prompt_id == "P6":
            _apply_pairs(document_dir, merged.get("pairs") or [], cleaned)
        if prompt_id == "P7":
            from trag_prep.queries import apply_p3_query_rows

            apply_p3_query_rows(document_dir, merged.get("entries") or [])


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
    partial = False
    try:
        data = parse_answer(answer)
    except (ValueError, json.JSONDecodeError):
        data = salvage_answer(answer)
        partial = True
    if not isinstance(data, dict):
        if finish_reason == "length":
            reason = "Ответ оборван по длине. Законченных объектов JSON нет."
        else:
            reason = "Ответ модели не JSON."
        return {"prompt": prompt_id, "accepted": 0, "rejected": 1, "error": reason, "rub": cost, "answer": None, "partial": False, **meta}
    if finish_reason == "length":
        partial = True
    profile = load_profile(str(load_document(document_dir)["profile"]))
    checked = verify_answer(
        prompt_id,
        data,
        cleaned,
        critical_words=list(profile.get("critical_words") or []),
        generic_titles=list(profile.get("generic_titles") or []),
    )
    if not trial and not partial:
        _apply_proposals(document_dir, prompt_id, checked["accepted"], load_prompt(document_dir, prompt_id)["sha256"])
        write_text(document_dir / "out" / "propose" / f"{prompt_id}.txt", answer)
    elif partial and checked["accepted"]:
        write_text(document_dir / "out" / "propose" / f"{prompt_id}.partial.txt", answer)
    message = _success_message(http_status, finish_reason)
    if partial and checked["accepted"]:
        message = (
            f"Ответ оборван по длине. Сохранено законченных объектов: {len(checked['accepted'])}. "
            "Повтор нужен только для недостающего."
        )
    return {
        "prompt": prompt_id,
        "accepted": len(checked["accepted"]),
        "rejected": len(checked["rejected"]),
        "rejected_rows": checked["rejected"],
        "accepted_rows": checked["accepted"],
        "answer": data if trial else None,
        "rub": cost,
        "error": "",
        "partial": partial,
        "finish_reason": finish_reason or "",
        "http_status": http_status,
        "message": message,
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
    prompt_id = canonical_prompt_id(prompt_id)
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
    elif prompt_id in {"P2", "P5"}:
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
    elif prompt_id == "P7":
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


def _row_for_name(rows: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    key = term_key(name)
    if not key:
        return None
    for row in rows:
        if term_key(row.get("canonical")) == key:
            return row
    for row in rows:
        names = [*(row.get("abbr") or []), *(row.get("variants") or [])]
        if any(term_key(item) == key for item in names):
            return row
    return None


def _apply_pairs(document_dir: Path, pairs: list[dict[str, Any]], cleaned: list[dict[str, Any]] | None = None) -> None:
    from trag_prep.glossary import choose_pair_base, merge_same_terms
    from trag_prep.glossary_work import load_work, save_work, scan_places

    rows = load_work(document_dir)
    text_rows = cleaned if cleaned is not None else _cleaned(document_dir)
    for pair in pairs:
        if not pair.get("same"):
            continue
        left = _row_for_name(rows, str(pair.get("left") or ""))
        right = _row_for_name(rows, str(pair.get("right") or ""))
        if not left or not right or left is right:
            continue
        keep, drop = choose_pair_base(left, right, text_rows)
        merge_same_terms(keep, drop)
        rows = [row for row in rows if row is not drop]
    for row in rows:
        places = scan_places(row, text_rows)
        row["uses"] = len(places)
        row["paragraphs"] = places
    save_work(document_dir, rows)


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
