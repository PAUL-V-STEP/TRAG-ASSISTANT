"""Локальный сервер форм. Слушает только 127.0.0.1."""

from __future__ import annotations

import copy
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import yaml

from trag_prep.build import build_document, clear_build, current_build_dir, load_chunking, trial_chunks
from trag_prep.errors import PrepError
from trag_prep.glossary import apply_synonym_conflict, load_entries, load_settings, save_entries, save_settings
from trag_prep.glossary_work import glossary_for_screen, load_work, save_work
from trag_prep.queries import load_p3_query_variants, load_query_rows, save_query_rows
from trag_prep.inspect_doc import inspect_document
from trag_prep.profiles import PROJECT_ROOT, load_document, load_profile, load_project_env, merged_rules
from trag_prep.progress import begin_progress, current_progress, dismiss_progress, finish_progress, update_progress
from trag_prep.prompts import PROMPT_IDS, list_prompts, load_prompt, migrate_saved_prompts, restore_prompt, restore_version, save_prompt
from trag_prep.catalogs import load_catalog
from trag_prep.parts import load_plan, plan_summary
from trag_prep.propose import budget_state, load_prep_settings, part_request, propose_document, save_prep_settings
from trag_prep.sources import load_source
from trag_prep.questions import (
    apply_text_edits,
    load_decisions,
    mark_needs_rebuild,
    needs_rebuild,
    open_count,
    refresh_quotes,
    reject_stale_ai,
    save_decisions,
    save_paragraph_edit,
)
from trag_prep.rules import validate_rule

WEB = Path(__file__).resolve().parent
DOCUMENT = PROJECT_ROOT / "prep" / "to-al3u"


class PrepServer(ThreadingHTTPServer):
    def __init__(self, port: int) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.port = port
        self.csrf = secrets.token_urlsafe(24)
        self.job_lock = threading.Lock()
        self.job_running = False


class Handler(BaseHTTPRequestHandler):
    server: PrepServer

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in {"/", "/index.html"}:
            self._file(WEB / "pages" / "index.html", "text/html; charset=utf-8")
            return
        if parsed.path.startswith("/pages/"):
            self._file(WEB / "pages" / Path(parsed.path).name, _mime(parsed.path))
            return
        if parsed.path.startswith("/brand/"):
            self._file(WEB / "brand" / Path(parsed.path).name, _mime(parsed.path))
            return
        if parsed.path == "/api/trial":
            self._json({"happened": "Нужен расчёт через форму.", "where": "trial", "action": "нажать Рассчитать"}, 405)
            return
        if parsed.path == "/api/state":
            self._json(self._state())
            return
        if parsed.path == "/api/progress":
            self._json(current_progress(DOCUMENT))
            return
        if parsed.path == "/api/help":
            self._json(yaml.safe_load((WEB / "help.yaml").read_text(encoding="utf-8")))
            return
        if parsed.path == "/api/file":
            name = parse_qs(parsed.query).get("name", [""])[0]
            self._preview_file(name)
            return
        self._json({"error": "нет такой страницы"}, 404)

    def do_POST(self) -> None:
        if urlparse(self.path).path == "/api/trial":
            if not self._allowed():
                self._json({"happened": "Запрос отклонён.", "where": "сервер", "action": "открыть форму с этого компьютера"}, 403)
                return
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
            try:
                self._json(trial_chunks(DOCUMENT, payload.get("size"), payload.get("overlap")))
            except PrepError as exc:
                self._json({"happened": exc.happened, "where": exc.where, "action": exc.action}, 400)
            except Exception:
                self._json({"happened": "Запрос не выполнен.", "where": "сервер", "action": "повторить"}, 500)
            return
        if not self._allowed():
            self._json({"happened": "Запрос отклонён.", "where": "сервер", "action": "открыть форму с этого компьютера"}, 403)
            return
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length) or b"{}")
        try:
            self._json(self._action(payload))
        except PrepError as exc:
            self._json({"happened": exc.happened, "where": exc.where, "action": exc.action}, 400)
        except Exception:
            self._json({"happened": "Запрос не выполнен.", "where": "сервер", "action": "повторить"}, 500)

    def _allowed(self) -> bool:
        origin = self.headers.get("Origin") or self.headers.get("Referer") or ""
        expected = f"http://127.0.0.1:{self.server.port}"
        token = self.headers.get("X-CSRF-Token") or ""
        return origin.startswith(expected) and token == self.server.csrf

    def _state(self) -> dict[str, Any]:
        migrate_saved_prompts(DOCUMENT)
        document = load_document(DOCUMENT)
        profile = load_profile(str(document["profile"]))
        decisions = load_decisions(DOCUMENT)
        current = current_build_dir(DOCUMENT)
        manifest = {}
        if (current / "manifest.json").is_file():
            manifest = json.loads((current / "manifest.json").read_text(encoding="utf-8"))
        final_manifest = {}
        final_path = DOCUMENT / "out" / "manifest.json"
        if final_path.is_file():
            final_manifest = json.loads(final_path.read_text(encoding="utf-8"))
        source_files = sorted(
            path.name
            for path in PROJECT_ROOT.glob("*.docx")
            if path.is_file() and not path.name.startswith("~$")
        )
        chunks = _jsonl(current / "chunks.jsonl")
        links = _jsonl(current / "links.jsonl")
        cleaned = []
        cleaned_path = DOCUMENT / "out" / "cleaned.json"
        if cleaned_path.is_file():
            cleaned = json.loads(cleaned_path.read_text(encoding="utf-8"))
            cleaned = apply_text_edits(copy.deepcopy(cleaned), decisions)
            decisions = refresh_quotes(decisions, cleaned)
            decisions = reject_stale_ai(decisions, cleaned)
        log = []
        log_path = current / "log.jsonl"
        if log_path.is_file():
            log = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line]
        inspect = {}
        source_path = Path(str(document.get("source") or ""))
        if not source_path.is_absolute():
            source_path = PROJECT_ROOT / source_path
        if source_path.is_file():
            try:
                inspect = inspect_document(source_path, str(document["profile"]), {**document, "dir": str(DOCUMENT)})
            except PrepError:
                inspect = {}
        warnings = []
        if not (WEB / "brand" / "logo-ru-on-dark.png").is_file():
            warnings.append("Логотип не найден.")
        if not (WEB / "brand" / "GolosText-Regular.ttf").is_file():
            warnings.append("Шрифты не найдены. Форма работает с системным шрифтом.")
        return {
            "csrf": self.server.csrf,
            "document": {
                "id": document.get("id"),
                "source": document.get("source"),
                "sha256": document.get("sha256"),
                "profile": document.get("profile"),
                "section_style": document.get("section_style"),
                "protected": document.get("protected") or [],
                "critical_words": profile.get("critical_words") or [],
            },
            "rules": merged_rules(DOCUMENT, str(document["profile"])),
            "chunking": load_chunking(DOCUMENT, str(document["profile"])),
            "decisions": decisions,
            "open_questions": open_count(decisions),
            "manifest": manifest,
            "final_manifest": final_manifest,
            "source_files": source_files,
            "chunks": chunks,
            "links": links,
            "cleaned": cleaned,
            "log": log,
            "files": sorted(path.name for path in current.iterdir() if path.is_file()) if current.is_dir() else [],
            "brand_warning": " ".join(warnings),
            "needs_rebuild": needs_rebuild(DOCUMENT),
            "prompts": list_prompts(DOCUMENT),
            "glossary": glossary_for_screen(DOCUMENT)[0],
            "glossary_source": glossary_for_screen(DOCUMENT)[1],
            "query_variants": load_query_rows(DOCUMENT),
            "glossary_settings": load_settings(DOCUMENT),
            "budget": {**budget_state(), **load_prep_settings()},
            "progress": current_progress(DOCUMENT),
            "figures": load_catalog(DOCUMENT, "figures.yaml"),
            "tables": load_catalog(DOCUMENT, "tables.yaml"),
            "parts": load_plan(DOCUMENT),
            "parts_summary": plan_summary(load_plan(DOCUMENT)),
            "inspect": inspect,
        }

    def _action(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action")
        if action == "build":
            return build_document(DOCUMENT, preview_only=False)
        if action == "progress_dismiss":
            with self.server.job_lock:
                if self.server.job_running:
                    raise PrepError("Запуск ещё идёт.", "промпты", "дождаться окончания и повторить")
            return dismiss_progress(DOCUMENT)
        if action == "clear_build":
            if not payload.get("confirm"):
                raise PrepError("Удаление не подтверждено.", "сборка", "подтвердить удаление")
            with self.server.job_lock:
                if self.server.job_running:
                    raise PrepError("Запуск ещё идёт.", "сборка", "дождаться окончания и повторить")
            return clear_build(DOCUMENT)
        if action == "trial":
            return trial_chunks(DOCUMENT, payload.get("size"), payload.get("overlap"))
        if action == "decision":
            return _save_decision(payload)
        if action == "text_edit":
            return _save_text_edit(payload)
        if action == "source":
            return _set_source(payload)
        if action == "rule_preview":
            return _rule_preview(payload)
        if action == "rule_toggle":
            return _rule_toggle(payload)
        if action == "chunking_apply":
            return _apply_chunking(payload)
        if action == "prompt_save":
            return save_prompt(DOCUMENT, str(payload.get("id")), str(payload.get("text") or ""), str(payload.get("level") or "document"), str(payload.get("comment") or ""))
        if action == "prompt_restore":
            if payload.get("version"):
                return restore_version(DOCUMENT, str(payload.get("id")), str(payload.get("version")))
            return restore_prompt(DOCUMENT, str(payload.get("id")))
        if action == "prompt_preview":
            prompt_id = str(payload.get("id") or "P1")
            part_id = str(payload.get("part") or "")
            return {"text": part_request(DOCUMENT, prompt_id, part_id), "prompt": load_prompt(DOCUMENT, prompt_id)}
        if action == "glossary_save":
            entries = list(payload.get("entries") or [])
            if load_work(DOCUMENT):
                save_work(DOCUMENT, entries)
                save_entries(DOCUMENT, [row for row in entries if row.get("status") == "approved"])
            else:
                save_entries(DOCUMENT, entries)
            mark_needs_rebuild(DOCUMENT)
            return {"ok": True}
        if action == "query_save":
            save_query_rows(DOCUMENT, list(payload.get("entries") or []))
            rows = load_query_rows(DOCUMENT)
            return {"ok": True, "total": len(rows), "message": f"Варианты запросов сохранены. Записей: {len(rows)}."}
        if action == "query_load":
            return load_p3_query_variants(DOCUMENT)
        if action == "glossary_settings":
            saved = save_settings(DOCUMENT, payload.get("settings") or {})
            mark_needs_rebuild(DOCUMENT)
            return saved
        if action == "budget_save":
            return save_prep_settings(payload.get("settings") or {})
        if action == "propose":
            if not payload.get("confirm"):
                raise PrepError("Платный запрос не подтверждён.", "промпты", "подтвердить запуск")
            prompt_ids = (str(payload.get("id") or "P1"),) if payload.get("id") else PROMPT_IDS
            return _start_propose(
                self.server,
                prompt_ids,
                payload.get("limit"),
                bool(payload.get("trial")),
                str(payload.get("part") or ""),
            )
        raise PrepError("Неизвестное действие.", str(action), "обновить страницу")

    def _preview_file(self, name: str) -> None:
        path = current_build_dir(DOCUMENT) / Path(name).name
        if not path.is_file():
            self._json({"happened": "Файл не найден.", "where": name, "action": "сначала выполнить сборку"}, 404)
            return
        self._file(path, "text/plain; charset=utf-8")

    def _file(self, path: Path, mime: str) -> None:
        if not path.is_file():
            self.send_error(404)
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, payload: Any, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def _start_propose(server: PrepServer, prompt_ids: tuple[str, ...], limit_rub: Any, trial: bool, part_id: str = "") -> dict[str, Any]:
    with server.job_lock:
        if server.job_running:
            raise PrepError("Запуск уже идёт.", "промпты", "дождаться окончания текущего запуска")
        server.job_running = True
    begin_progress(DOCUMENT, prompt_ids, trial)

    def work() -> None:
        reports: list[dict[str, Any]] = []
        try:
            result = propose_document(
                DOCUMENT,
                allow_paid=True,
                limit_rub=limit_rub,
                prompt_ids=prompt_ids,
                trial=trial,
                on_progress=lambda fields: update_progress(DOCUMENT, status="running", **fields),
                part_id=part_id or None,
                continue_run=not part_id,
            )
            reports = list(result.get("reports") or [])
            errors = [row for row in reports if row.get("error")]
            error = None
            if errors:
                error = {
                    "happened": "Часть промптов не дала ответа.",
                    "where": ", ".join(str(row.get("prompt")) for row in errors),
                    "action": "посмотреть отчёт и при необходимости запустить снова",
                }
            finish_progress(DOCUMENT, reports, error)
        except PrepError as exc:
            finish_progress(
                DOCUMENT,
                reports,
                {"happened": exc.happened, "where": exc.where, "action": exc.action},
            )
        except Exception:
            finish_progress(
                DOCUMENT,
                reports,
                {"happened": "Запуск остановился.", "where": "промпты", "action": "повторить позже"},
            )
        finally:
            with server.job_lock:
                server.job_running = False

    threading.Thread(target=work, daemon=True).start()
    return {"ok": True, "started": True, "progress": current_progress(DOCUMENT)}


def _jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _save_decision(payload: dict[str, Any]) -> dict[str, Any]:
    decision_id = str(payload.get("id") or "").strip()
    if not decision_id or decision_id in {"undefined", "null", "None"}:
        raise PrepError("Вопрос не выбран.", "решения", "выбрать карточку в списке")
    rows = load_decisions(DOCUMENT)
    for row in rows:
        if str(row.get("id") or "") != decision_id:
            continue
        previous = {"answer": row.get("answer"), "value": row.get("value"), "status": row.get("status")}
        row.setdefault("history", []).append(previous)
        status = payload.get("status") or "approved"
        row["status"] = status
        row["answer"] = payload.get("answer")
        row["value"] = payload.get("value")
        row["reason"] = payload.get("reason") or ""
        if row.get("type") == "title" and payload.get("answer") == "keep":
            row["value"] = ""
        if payload.get("answer") == "edit" and not str(payload.get("value") or "").strip():
            raise PrepError("Текст пустой.", str(payload.get("id")), "исправить текст и сохранить")
        if "Верно" in (row.get("options") or []):
            _check_term_answer(payload)
        if row.get("type") == "synonym_conflict" and status == "approved":
            apply_synonym_conflict(DOCUMENT, row, str(payload.get("value") or payload.get("answer") or ""))
        if payload.get("answer") == "defer" or status == "deferred":
            row["status"] = "deferred"
        save_decisions(DOCUMENT, rows)
        mark_needs_rebuild(DOCUMENT)
        return {"ok": True, "open_questions": open_count(rows)}
    raise PrepError("Вопрос не найден.", str(payload.get("id")), "выбрать вопрос в списке")


def _check_term_answer(payload: dict[str, Any]) -> None:
    answer = str(payload.get("answer") or "")
    value = str(payload.get("value") or "")
    if answer == "defer":
        return
    if answer == "option" and value in {"Верно", "Это не ссылка"}:
        return
    if answer == "custom" and value:
        cleaned_path = DOCUMENT / "out" / "cleaned.json"
        numbers = set()
        if cleaned_path.is_file():
            cleaned = json.loads(cleaned_path.read_text(encoding="utf-8"))
            numbers = {str(item.get("number") or "") for item in cleaned if item.get("number")}
        if value in numbers:
            return
        raise PrepError("Раздел не найден.", value, "выбрать раздел из списка")
    raise PrepError("Нужен ответ по ссылке.", str(payload.get("id") or ""), "выбрать «Верно», «Другой раздел» или «Это не ссылка»")


def _save_text_edit(payload: dict[str, Any]) -> dict[str, Any]:
    cleaned_path = DOCUMENT / "out" / "cleaned.json"
    if not cleaned_path.is_file():
        raise PrepError("Текста ещё нет.", "сборка", "сначала выполнить сборку")
    cleaned = json.loads(cleaned_path.read_text(encoding="utf-8"))
    try:
        return save_paragraph_edit(
            DOCUMENT,
            str(payload.get("id") or ""),
            str(payload.get("value") or ""),
            cleaned,
        )
    except ValueError:
        raise PrepError("Текст пустой.", str(payload.get("id") or ""), "исправить текст и сохранить") from None
    except KeyError:
        raise PrepError("Абзац не найден.", str(payload.get("id") or ""), "выбрать абзац на экране Текст") from None


def _set_source(payload: dict[str, Any]) -> dict[str, Any]:
    return load_source(DOCUMENT, str(payload.get("source") or "").strip())


def _rule_toggle(payload: dict[str, Any]) -> dict[str, Any]:
    rule_id = str(payload.get("id") or "")
    enabled = bool(payload.get("enabled"))
    rules = merged_rules(DOCUMENT, str(load_document(DOCUMENT)["profile"]))
    source = next((row for row in rules if row.get("id") == rule_id), None)
    if source is None:
        raise PrepError("Правило не найдено.", rule_id, "выбрать правило из таблицы")
    path = DOCUMENT / "rules.yaml"
    rows = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    if not isinstance(rows, list):
        rows = []
    stored = {key: value for key, value in source.items() if key != "source"}
    stored["enabled"] = enabled
    stored["level"] = "document"
    rows = [row for row in rows if row.get("id") != rule_id]
    rows.append(stored)
    from trag_prep.io_text import write_text

    write_text(path, yaml.safe_dump(rows, allow_unicode=True, sort_keys=False))
    return {"ok": True, "id": rule_id, "enabled": enabled}


def _rule_preview(payload: dict[str, Any]) -> dict[str, Any]:
    rule = payload.get("rule") or {}
    profile = load_profile(str(load_document(DOCUMENT)["profile"]))
    validate_rule(rule, list(profile.get("critical_words") or []))
    cleaned_path = DOCUMENT / "out" / "cleaned.json"
    rows = json.loads(cleaned_path.read_text(encoding="utf-8")) if cleaned_path.is_file() else []
    from trag_prep.rules import apply_rule_text

    changed = []
    for row in rows:
        after = apply_rule_text(rule, row["text"])
        if after != row["text"]:
            changed.append({"id": row["id"], "before": row["text"], "after": after})
    return {"changed": changed}


def _apply_chunking(payload: dict[str, Any]) -> dict[str, Any]:
    settings = payload.get("settings") or {}
    path = DOCUMENT / "chunking.yaml"
    current = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    current.update(settings)
    if current.get("mode", "sections") == "sections":
        current["overlap"] = 0
    elif "overlap" not in settings and int(current.get("overlap") or 0) == 0:
        current["overlap"] = 100
    from trag_prep.io_text import write_text
    write_text(path, yaml.safe_dump(current, allow_unicode=True, sort_keys=False))
    return build_document(DOCUMENT, preview_only=False)


def _mime(path: str) -> str:
    if path.endswith(".css"):
        return "text/css; charset=utf-8"
    if path.endswith(".js"):
        return "text/javascript; charset=utf-8"
    if path.endswith(".png"):
        return "image/png"
    if path.endswith(".webp"):
        return "image/webp"
    return "text/plain; charset=utf-8"


def serve(port: int = 8770) -> None:
    load_project_env()
    server = PrepServer(port)
    print(f"http://127.0.0.1:{port}")
    server.serve_forever()
