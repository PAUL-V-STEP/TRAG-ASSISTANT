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
        self.qa_base_sha256 = None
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
            import hashlib

            self.qa_base_sha256 = hashlib.sha256(bpath.read_bytes()).hexdigest()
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
        llm_client=None,
    ) -> QADecision:
        if not self.settings.QA_LAYER_ENABLED or self.settings.QA_MODE == "off":
            return QADecision(decision="none", skipped=True, reason="disabled")
        if self.stale:
            return QADecision(decision="none", skipped=True, reason="stale")
        units = self.manifest.get("out_of_corpus_units") or ["МПа", "Н·м"]
        from assistant_api.qa_layer.query_text import embedding_text

        hits = self.store.query(
            embedding_text(nq.standalone, self.settings),
            lambda text: self.vs._create_embedding(
                text,
                kind="embed_qa",
                request_uuid=request_uuid,
                origin=origin,
            ),
            getattr(self.settings, "QA_VECTOR_QUERY_K", 60),
        )
        from assistant_api.qa_layer.store import collapse_hits

        matched = collapse_hits(hits)
        dist = {qa_id: item["distance"] for qa_id, item in matched.items()}
        dec = decide(nq, self.records, dist, self.settings, ignore_verified=ignore_verified, out_units=units)
        records_by_id = {record["id"]: record for record in self.records}
        mismatch = False
        for candidate in dec.candidates:
            info = matched.get(candidate["qa_id"]) or {}
            candidate.update(info)
            record = records_by_id.get(candidate["qa_id"]) or {}
            forms = [record.get("question") or "", *(record.get("paraphrases") or [])]
            index = info.get("matched_index")
            kind = info.get("matched_kind")
            if not info:
                continue
            if index is None or index < 0 or index >= len(forms) or (index == 0) != (kind == "question"):
                mismatch = True
            else:
                candidate["matched_text"] = forms[index]
        if mismatch and dec.decision != "none":
            dec.decision = "none"
            dec.reason = "qa_matched_mismatch"
            dec.qa_id = None
            dec.record = None
            dec.needs_confirm = False
        if dec.needs_confirm:
            dec = self._confirm(nq, dec, llm_client, request_uuid, origin)
        if self.settings.QA_MODE == "hybrid_only" and dec.decision == "direct":
            dec.decision = "hybrid"
            dec.reason = "hybrid_only"
            dec.qa_direct_basis = None
        if dec.candidates:
            dec.candidates[0]["decision_reason"] = dec.reason
            dec.candidates[0]["confirm_qa_id"] = dec.confirm_qa_id
            dec.candidates[0]["confirm_scope"] = dec.confirm_scope
            dec.candidates[0]["confirm_intent"] = dec.confirm_intent
            for candidate in dec.candidates:
                candidate.pop("matched_text", None)
        self._log(nq, dec, request_uuid)
        return dec

    def _confirm(self, nq, dec: QADecision, llm_client, request_uuid, origin) -> QADecision:
        from assistant_api.qa_layer.confirm import apply_confirm, confirm_messages, parse_confirm_reply

        records = {record["id"]: record for record in self.records}
        top_k = int(getattr(self.settings, "QA_CONFIRM_TOP_K", 5))
        limit = int(getattr(self.settings, "QA_CONFIRM_ANSWER_MAX_CHARS", 1500))
        candidates = dec.candidates[:top_k]
        if llm_client is None:
            return apply_confirm(
                dec, None, records, nq,
                hybrid_max=float(self.settings.QA_HYBRID_MAX_DISTANCE),
                band_max=float(getattr(self.settings, "QA_CONFIRM_BAND_MAX_DISTANCE", 0.25)),
            )
        try:
            result = llm_client.chat(
                confirm_messages(nq, candidates, records, limit, self.settings),
                kind="qa_confirm",
                max_completion_tokens=int(getattr(self.settings, "QA_CONFIRM_MAX_TOKENS", 80)),
                temperature=float(getattr(self.settings, "QA_CONFIRM_TEMPERATURE", 0)),
                request_uuid=request_uuid,
                origin=origin,
            )
        except Exception as exc:
            from assistant_api.errors import TRAGError
            from assistant_api.llm_client import LLMError

            if isinstance(exc, (TRAGError, LLMError)):
                raise
            return apply_confirm(
                dec, None, records, nq,
                hybrid_max=float(self.settings.QA_HYBRID_MAX_DISTANCE),
                band_max=float(getattr(self.settings, "QA_CONFIRM_BAND_MAX_DISTANCE", 0.25)),
            )
        allowed = {item["qa_id"] for item in candidates}
        reply = parse_confirm_reply(getattr(result, "content", "") or "", allowed)
        return apply_confirm(
            dec,
            reply,
            records,
            nq,
            hybrid_max=float(self.settings.QA_HYBRID_MAX_DISTANCE),
            band_max=float(getattr(self.settings, "QA_CONFIRM_BAND_MAX_DISTANCE", 0.25)),
        )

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
            "slot_soft": dec.slot_soft,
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
