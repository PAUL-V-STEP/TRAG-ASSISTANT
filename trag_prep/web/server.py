"""Локальный сервер форм. Слушает только 127.0.0.1."""

from __future__ import annotations

import copy
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import yaml

from trag_prep.build import build_document, load_chunking, trial_chunks
from trag_prep.errors import PrepError
from trag_prep.io_text import sha256_file
from trag_prep.profiles import PROJECT_ROOT, load_document, load_profile, merged_rules
from trag_prep.questions import (
    apply_text_edits,
    load_decisions,
    mark_needs_rebuild,
    needs_rebuild,
    open_count,
    refresh_quotes,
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

    def _allowed(self) -> bool:
        origin = self.headers.get("Origin") or self.headers.get("Referer") or ""
        expected = f"http://127.0.0.1:{self.server.port}"
        token = self.headers.get("X-CSRF-Token") or ""
        return origin.startswith(expected) and token == self.server.csrf

    def _state(self) -> dict[str, Any]:
        document = load_document(DOCUMENT)
        profile = load_profile(str(document["profile"]))
        decisions = load_decisions(DOCUMENT)
        preview = DOCUMENT / "out" / "preview"
        manifest = {}
        if (preview / "manifest.json").is_file():
            manifest = json.loads((preview / "manifest.json").read_text(encoding="utf-8"))
        final_manifest = {}
        final_path = DOCUMENT / "out" / "manifest.json"
        if final_path.is_file():
            final_manifest = json.loads(final_path.read_text(encoding="utf-8"))
        source_files = sorted(
            path.name
            for path in PROJECT_ROOT.glob("*.docx")
            if path.is_file() and not path.name.startswith("~$")
        )
        chunks = _jsonl(preview / "chunks.jsonl")
        links = _jsonl(preview / "links.jsonl")
        cleaned = []
        cleaned_path = DOCUMENT / "out" / "cleaned.json"
        if cleaned_path.is_file():
            cleaned = json.loads(cleaned_path.read_text(encoding="utf-8"))
            decisions = refresh_quotes(decisions, cleaned)
            cleaned = apply_text_edits(copy.deepcopy(cleaned), decisions)
        log = []
        log_path = preview / "log.jsonl"
        if log_path.is_file():
            log = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line]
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
            "files": sorted(path.name for path in preview.iterdir()) if preview.is_dir() else [],
            "brand_warning": " ".join(warnings),
            "needs_rebuild": needs_rebuild(DOCUMENT),
        }

    def _action(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action")
        if action == "build":
            return build_document(DOCUMENT, preview_only=False)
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
        raise PrepError("Неизвестное действие.", str(action), "обновить страницу")

    def _preview_file(self, name: str) -> None:
        path = (DOCUMENT / "out" / "preview" / Path(name).name)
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


def _jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _save_decision(payload: dict[str, Any]) -> dict[str, Any]:
    rows = load_decisions(DOCUMENT)
    for row in rows:
        if row.get("id") != payload.get("id"):
            continue
        previous = {"answer": row.get("answer"), "value": row.get("value"), "status": row.get("status")}
        row.setdefault("history", []).append(previous)
        status = payload.get("status") or "approved"
        row["status"] = status
        row["answer"] = payload.get("answer")
        row["value"] = payload.get("value")
        row["reason"] = payload.get("reason") or ""
        if payload.get("answer") == "edit" and not str(payload.get("value") or "").strip():
            raise PrepError("Текст пустой.", str(payload.get("id")), "исправить текст и сохранить")
        if payload.get("answer") == "defer" or status == "deferred":
            row["status"] = "deferred"
        save_decisions(DOCUMENT, rows)
        mark_needs_rebuild(DOCUMENT)
        return {"ok": True, "open_questions": open_count(rows)}
    raise PrepError("Вопрос не найден.", str(payload.get("id")), "выбрать вопрос в списке")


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
    name = str(payload.get("source") or "").strip()
    if not name or Path(name).name != name:
        raise PrepError("Нужно имя файла.", name or "пусто", "ввести имя файла из папки проекта")
    if Path(name).suffix.lower() != ".docx":
        raise PrepError("Сейчас принимается только .docx.", name, "указать файл .docx")
    path = PROJECT_ROOT / name
    if not path.is_file():
        raise PrepError("Файл не найден.", name, "положить файл в папку проекта и повторить")
    document = load_document(DOCUMENT)
    document["source"] = name
    document["sha256"] = sha256_file(path)
    from trag_prep.io_text import write_text

    write_text(DOCUMENT / "document.yaml", yaml.safe_dump(document, allow_unicode=True, sort_keys=False))
    return {"ok": True, "source": name, "sha256": document["sha256"]}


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
    server = PrepServer(port)
    print(f"http://127.0.0.1:{port}")
    server.serve_forever()
