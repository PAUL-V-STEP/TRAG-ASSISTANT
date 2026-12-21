from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from assistant_api.qa_layer.loader import load_qa_base
from assistant_api.qa_layer.document import DocumentParts
from assistant_api.qa_layer.review import qa_content_version, verified_state
from assistant_api.kb import load_kb_text
from assistant_api.qa_layer.matcher import QADecision, decide
from assistant_api.qa_layer.store import QAStore
from assistant_api.normalization.canonicalizer import canonicalize


class QARuntime:
    def __init__(self, settings, vector_store, kb_version: str):
        self.settings = settings
        self.vs = vector_store
        self.kb_version = kb_version
        self.store = QAStore(settings, vector_store, kb_version)
        self.records = []
        self.manifest = {}
        self.stale = False
        text, _, _ = load_kb_text(settings)
        self.document = DocumentParts.parse(text)
        self.qa_content_version = ""
        self._load()
        self.qa_content_version = qa_content_version(self.records, self.document)

    def _load(self):
        mpath = self.settings.resolve_path("QA_MANIFEST_FILE")
        if mpath and mpath.exists():
            self.manifest = json.loads(mpath.read_text(encoding="utf-8"))
            if self.manifest.get("kb_version") != self.kb_version:
                self.stale = True
        bpath = self.settings.resolve_path("QA_BASE_FILE")
        if bpath and bpath.exists():
            data = load_qa_base(bpath)
            self.records = data.get("records") or []
            for r in self.records:
                can = canonicalize(r["question"], kb_version=self.kb_version, settings=self.settings)
                r["_canonical"] = can["canonical"]
                r["_verified_state"] = verified_state(r, self.document)

    def lookup(
        self,
        nq,
        ignore_verified=False,
        request_uuid: str | None = None,
        origin: str = "request",
    ) -> QADecision:
        if not self.settings.QA_LAYER_ENABLED or self.settings.QA_MODE == "off":
            return QADecision(decision="none", skipped=True, reason="disabled")
        if self.stale:
            return QADecision(decision="none", skipped=True, reason="stale")
        units = self.manifest.get("out_of_corpus_units") or ["МПа", "Н·м"]
        hits = self.store.query(
            nq.standalone,
            lambda text: self.vs._create_embedding(
                text,
                kind="embed_qa",
                request_uuid=request_uuid,
                origin=origin,
            ),
            getattr(self.settings, "QA_VECTOR_QUERY_K", 60),
        )
        dist = {}
        for h in hits:
            qid = h["qa_id"]
            d = h["distance"] if h["distance"] is not None else 1.0
            dist[qid] = min(dist.get(qid, 1.0), d)
        dec = decide(nq, self.records, dist, self.settings, ignore_verified=ignore_verified, out_units=units)
        self._log(nq, dec, request_uuid)
        return dec

    def _log(self, nq, dec: QADecision, request_uuid=None):
        path = self.settings.resolve_path("QA_LOG_FILE")
        if not path:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "request_uuid": request_uuid,
            "mode": self.settings.QA_MODE,
            "raw": nq.raw,
            "standalone": nq.standalone,
            "canonical": nq.canonical,
            "decision": dec.decision,
            "qa_id": dec.qa_id,
            "d1": dec.d1,
            "margin": dec.margin,
            "reason": dec.reason,
            "verified_state": dec.verified_state,
            "step_id": 7,
            "kb_version": self.kb_version,
            "candidates": dec.candidates,
        }
        from assistant_api.llm_client import mask_sensitive
        secrets = [
            value for name, value in self.settings.values.items()
            if name.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSWORD"))
        ]
        payload = mask_sensitive(
            json.dumps(rec, ensure_ascii=False), secrets, limit=None
        )
        with path.open("a", encoding="utf-8") as f:
            f.write(payload + "\n")
