"""Ход запуска промптов: этап, процент, отчёт и ошибка."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from trag_prep.io_text import write_json
from trag_prep.profiles import load_document, load_profile
from trag_prep.prompts import PROMPT_IDS
from trag_prep.verify import parse_answer, verify_answer

_LOCK = threading.Lock()
_JOB: dict[str, Any] | None = None


def idle_progress() -> dict[str, Any]:
    return {
        "status": "idle",
        "prompt": "",
        "stage": 0,
        "total": 0,
        "percent": 0,
        "message": "",
        "done": [],
        "reports": [],
        "error": None,
        "trial": False,
        "started_at": "",
        "finished_at": "",
    }


def progress_path(document_dir: Path) -> Path:
    return document_dir / "out" / "propose" / "progress.json"


def reset_progress() -> None:
    global _JOB
    with _LOCK:
        _JOB = None


def dismiss_progress(document_dir: Path) -> dict[str, Any]:
    reset_progress()
    state = idle_progress()
    path = progress_path(document_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, state)
    return state


def current_progress(document_dir: Path) -> dict[str, Any]:
    with _LOCK:
        if _JOB is not None:
            return dict(_JOB)
    path = progress_path(document_dir)
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("status") == "running":
            data["status"] = "error"
            data["error"] = {
                "happened": "Запуск прервался.",
                "where": data.get("prompt") or "промпты",
                "action": "запустить снова",
            }
            data["message"] = "Запуск прервался."
        return data
    return restore_last_run(document_dir)


def begin_progress(document_dir: Path, prompt_ids: tuple[str, ...], trial: bool) -> dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    state = idle_progress()
    state.update(
        {
            "status": "running",
            "prompt": prompt_ids[0] if prompt_ids else "",
            "stage": 1 if prompt_ids else 0,
            "total": len(prompt_ids),
            "percent": 0,
            "message": "Запуск начат.",
            "trial": trial,
            "started_at": now,
        }
    )
    _store(document_dir, state, live=True)
    return state


def update_progress(document_dir: Path, **fields: Any) -> dict[str, Any]:
    with _LOCK:
        state = dict(_JOB or idle_progress())
    state.update(fields)
    _store(document_dir, state, live=state.get("status") == "running")
    return state


def finish_progress(document_dir: Path, reports: list[dict[str, Any]], error: dict[str, str] | None = None) -> dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    with _LOCK:
        state = dict(_JOB or idle_progress())
    total = int(state.get("total") or 0)
    done = list(state.get("done") or [])
    state.update(
        {
            "status": "error" if error else "done",
            "percent": 100 if not error else int(state.get("percent") or 0),
            "stage": total if not error else state.get("stage") or 0,
            "message": "Запуск завершён." if not error else (error.get("happened") or "Ошибка запуска."),
            "reports": reports,
            "done": done,
            "error": error,
            "finished_at": now,
        }
    )
    _store(document_dir, state, live=False)
    return state


def restore_last_run(document_dir: Path) -> dict[str, Any]:
    out = document_dir / "out" / "propose"
    if not out.is_dir():
        return idle_progress()
    reports = []
    done = []
    trial = False
    for prompt_id in PROMPT_IDS:
        meta_path = out / f"{prompt_id}.json"
        text_path = out / f"{prompt_id}.txt"
        if not meta_path.is_file():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        trial = bool(meta.get("trial"))
        answer = text_path.read_text(encoding="utf-8") if text_path.is_file() else ""
        report = {
            "prompt": prompt_id,
            "accepted": 0,
            "rejected": 0,
            "rub": meta.get("rub"),
            "error": "",
        }
        if not answer.strip():
            report["error"] = "модель вернула пустой ответ"
            report["rejected"] = 1
        else:
            try:
                data = parse_answer(answer)
                cleaned_path = document_dir / "out" / "cleaned.json"
                cleaned = json.loads(cleaned_path.read_text(encoding="utf-8")) if cleaned_path.is_file() else []
                profile = load_profile(str(load_document(document_dir)["profile"]))
                checked = verify_answer(
                    prompt_id,
                    data,
                    cleaned,
                    critical_words=list(profile.get("critical_words") or []),
                    generic_titles=list(profile.get("generic_titles") or []),
                )
                report["accepted"] = len(checked["accepted"])
                report["rejected"] = len(checked["rejected"])
            except (ValueError, json.JSONDecodeError, OSError):
                report["error"] = "ответ не JSON"
                report["rejected"] = 1
        reports.append(report)
        done.append(_done_line(report))
    if not reports:
        return idle_progress()
    errors = [row for row in reports if row.get("error")]
    state = idle_progress()
    state.update(
        {
            "status": "error" if errors else "done",
            "prompt": reports[-1]["prompt"],
            "stage": len(reports),
            "total": len(reports),
            "percent": 100,
            "message": "Показан прошлый запуск.",
            "done": done,
            "reports": reports,
            "trial": trial,
            "error": (
                {
                    "happened": "Часть промптов не дала ответа.",
                    "where": ", ".join(row["prompt"] for row in errors),
                    "action": "посмотреть отчёт и при необходимости запустить снова",
                }
                if errors
                else None
            ),
        }
    )
    return state


def _done_line(report: dict[str, Any]) -> str:
    prompt = report.get("prompt") or ""
    if report.get("error"):
        return f"{prompt}: {report['error']}"
    return f"{prompt}: принято {report.get('accepted', 0)}, отклонено {report.get('rejected', 0)}, {report.get('rub', 0)} ₽"


def _store(document_dir: Path, state: dict[str, Any], *, live: bool) -> None:
    global _JOB
    with _LOCK:
        _JOB = dict(state) if live else None
    write_json(progress_path(document_dir), state)
