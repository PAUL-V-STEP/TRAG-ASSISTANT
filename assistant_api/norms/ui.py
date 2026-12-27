"""Локальная форма реестра. Слушает только 127.0.0.1."""

from __future__ import annotations

import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from assistant_api.norms.form import NormsForm, reviewers
from assistant_api.norms.store import NormsError, NormsStore

PAGE = Path(__file__).with_name("ui.html")


class NormsServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], form: NormsForm) -> None:
        if address[0] != "127.0.0.1":
            raise ValueError("Форма слушает только 127.0.0.1")
        super().__init__(address, NormsHandler)
        self.form = form
        self.csrf = secrets.token_urlsafe(24)


class NormsHandler(BaseHTTPRequestHandler):
    server: NormsServer

    def log_message(self, format: str, *args) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            body = PAGE.read_text(encoding="utf-8").replace("{{CSRF}}", self.server.csrf)
            self._send(200, body, "text/html; charset=utf-8")
            return
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        try:
            payload = self._get(parsed.path, query)
        except NormsError as exc:
            self._json(400, {"error": str(exc)})
            return
        if payload is None:
            self._json(404, {"error": "Нет такого адреса"})
            return
        self._json(200, payload)

    def do_POST(self) -> None:
        if not self._local_request():
            self._json(403, {"error": "Запрос с чужой страницы отклонён"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
            payload = self._post(urlparse(self.path).path, data)
        except (NormsError, json.JSONDecodeError, KeyError) as exc:
            self._json(400, {"error": str(exc)})
            return
        self._json(200, payload)

    def _local_request(self) -> bool:
        token = self.headers.get("X-CSRF-Token") or ""
        if token != self.server.csrf:
            return False
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"):
            return False
        host = self.headers.get("Host") or ""
        return host.startswith("127.0.0.1") or host.startswith("localhost")

    def _get(self, path: str, query: dict) -> dict | list | None:
        form = self.server.form
        if path == "/api/reviewers":
            return {"reviewers": reviewers()}
        if path == "/api/queue":
            return {
                "rows": form.queue(
                    query.get("product", ""),
                    query.get("document", ""),
                    query.get("kind", ""),
                    query.get("state", ""),
                )
            }
        if path == "/api/topic":
            return form.topic(query["id"])
        if path == "/api/norm":
            return form.norm(query["id"])
        if path == "/api/documents":
            return {"documents": form.documents()}
        if path == "/api/publication":
            return form.publication()
        if path == "/api/formulations":
            pending = query.get("pending", "1") != "0"
            return {"rows": form.formulations(pending_only=pending)}
        if path == "/api/formulation":
            return form.formulation(query["id"])
        return None

    def _post(self, path: str, data: dict) -> dict:
        form = self.server.form
        if path == "/api/decision":
            return form.save_decision(
                topic_id=data["topic_id"],
                kind=data["kind"],
                basis=data.get("basis", ""),
                actor=data.get("actor", ""),
                stamp=data.get("stamp", ""),
            )
        if path == "/api/norm/approve":
            return form.approve_norm(
                norm_id=data["norm_id"],
                actor=data.get("actor", ""),
                comment=data.get("comment", ""),
                stamp=data.get("stamp", ""),
                ban_words=data.get("ban_words", ""),
                show_topic=data.get("show_topic", ""),
            )
        if path == "/api/norm/reject":
            return form.reject_norm(
                norm_id=data["norm_id"],
                actor=data.get("actor", ""),
                comment=data.get("comment", ""),
                stamp=data.get("stamp", ""),
            )
        if path == "/api/norm/save":
            return form.save_norm(
                norm_id=data["norm_id"],
                actor=data.get("actor", ""),
                comment=data.get("comment", ""),
                stamp=data.get("stamp", ""),
                quote=data.get("quote", ""),
                topic_id=data.get("topic_id", ""),
                lead_ins=data.get("lead_ins") or [],
                ban_words=data.get("ban_words", ""),
            )
        if path == "/api/norm/split":
            return form.split_norm(
                norm_id=data["norm_id"],
                actor=data.get("actor", ""),
                comment=data.get("comment", ""),
                stamp=data.get("stamp", ""),
                parts=data.get("parts") or [],
            )
        if path == "/api/norm/merge":
            return form.merge_norms(
                norm_id=data["norm_id"],
                other_id=data["other_id"],
                actor=data.get("actor", ""),
                comment=data.get("comment", ""),
                stamp=data.get("stamp", ""),
            )
        if path == "/api/formulation/confirm":
            return form.confirm_formulation(
                form_id=data["form_id"],
                topic_ids=data.get("topic_ids") or [],
                actor=data.get("actor", ""),
                comment=data.get("comment", ""),
                stamp=data.get("stamp", ""),
            )
        if path == "/api/formulation/reject":
            return form.reject_formulation(
                form_id=data["form_id"],
                actor=data.get("actor", ""),
                comment=data.get("comment", ""),
                stamp=data.get("stamp", ""),
            )
        if path == "/api/publish":
            return form.publish(actor=data.get("actor", ""), comment=data.get("comment", ""))
        if path == "/api/rollback":
            return form.rollback(actor=data.get("actor", ""), comment=data.get("comment", ""))
        raise NormsError("Нет такого адреса")

    def _json(self, status: int, payload: dict | list) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _send(self, status: int, body: str | bytes, content_type: str) -> None:
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def serve(db_path: Path, host: str = "127.0.0.1", port: int = 8765) -> NormsServer:
    store = NormsStore(db_path)
    form = NormsForm(store)
    form.repair_separated_topics()
    return NormsServer((host, port), form)
