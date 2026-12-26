from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from assistant_api.qa_layer.absent_ref import absent_subjects, apply_absent_ref
from assistant_api.qa_layer.loader import load_qa_base
from assistant_api.qa_layer.document import DocumentParts
from assistant_api.qa_layer.review import qa_content_version, verified_state
from assistant_api.kb import load_kb_text
from assistant_api.qa_layer.items import configured_rows, enrich, items_enabled
from assistant_api.qa_layer.matcher import QADecision, decide, decide_by_items, second_step_allowed
from assistant_api.qa_layer.store import QAStore
from assistant_api.normalization.canonicalizer import canonicalize

logger = logging.getLogger(__name__)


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
                absent_subjects(r.get("answer") or "")  # заполняет кеш отсылок (1.4.25)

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

        vectors = []

        def embed(text):
            vector = self.vs._create_embedding(
                text,
                kind="embed_qa",
                request_uuid=request_uuid,
                origin=origin,
            )
            vectors.append(vector)
            return vector

        query_k = getattr(self.settings, "QA_VECTOR_QUERY_K", 60)
        hits = self.store.query(embedding_text(nq.standalone, self.settings), embed, query_k)
        from assistant_api.qa_layer.store import collapse_hits

        matched = collapse_hits(hits)
        dist = {qa_id: item["distance"] for qa_id, item in matched.items()}
        dec = decide(nq, self.records, dist, self.settings, ignore_verified=ignore_verified, out_units=units)
        mismatch = self._attach_matched(dec, matched)
        if mismatch and dec.decision != "none":
            dec.decision = "none"
            dec.reason = "qa_matched_mismatch"
            dec.qa_id = None
            dec.record = None
            dec.needs_confirm = False
        if dec.needs_confirm:
            dec = self._confirm(nq, dec, llm_client, request_uuid, origin)
            if dec.decision == "none" and dec.reason == "confirm_other" and vectors and self._items_ready():
                from assistant_api.qa_layer.confirm import switch_by_item

                items = collapse_hits(self.store.query_items(vectors[0], query_k))
                dec = switch_by_item(
                    dec,
                    {record["id"]: record for record in self.records},
                    {qa_id: item["distance"] for qa_id, item in items.items()},
                    float(self.settings.QA_CONFIRM_BAND_MAX_DISTANCE),
                )
        elif (
            not mismatch and vectors and second_step_allowed(dec, nq, self.settings) and self._items_ready()
        ):
            items = collapse_hits(self.store.query_items(vectors[0], query_k))
            second = self._second_step(nq, matched, items, units, llm_client, request_uuid, origin)
            dec = second or dec
        dec = apply_absent_ref(nq.standalone, dec)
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

    def _attach_matched(self, dec: QADecision, matched: dict) -> bool:
        """Дополняет кандидатов найденной строкой. True — строка не соответствует записи базы."""
        records_by_id = {record["id"]: record for record in self.records}
        mismatch = False
        for candidate in dec.candidates:
            info = matched.get(candidate["qa_id"]) or {}
            candidate.update(info)
            if not info or info.get("matched_kind") == "item":
                continue
            record = records_by_id.get(candidate["qa_id"]) or {}
            forms = [record.get("question") or "", *(record.get("paraphrases") or [])]
            index = info.get("matched_index")
            kind = info.get("matched_kind")
            if index is None or index < 0 or index >= len(forms) or (index == 0) != (kind == "question"):
                mismatch = True
            else:
                candidate["matched_text"] = forms[index]
        return mismatch

    def items_problem(self) -> str | None:
        """Причина, по которой строки по пунктам не работают; None — готовы или выключены."""
        if not items_enabled(self.settings):
            return None
        return self.store.items_problem(self.records)

    def _items_ready(self) -> bool:
        if not items_enabled(self.settings):
            return False
        ready = getattr(self, "_items_state", None)
        if ready is None:
            problem = self.items_problem()
            if problem:
                logger.warning("Второй шаг Q-A не работает: %s. Выполните qa_tool build и перезапуск.", problem)
            ready = self._items_state = problem is None
        return ready

    def _second_step(self, nq, matched, items, units, llm_client, request_uuid, origin) -> QADecision | None:
        """Второй шаг по пунктам ответа (5.8.1 п. 10). None — остаётся решение первого шага."""
        from assistant_api.qa_layer.confirm import apply_item_confirm

        item_distance = {qa_id: item["distance"] for qa_id, item in items.items()}
        dec = decide_by_items(
            nq,
            enrich(self.records, configured_rows(self.records, self.settings)),
            {qa_id: item["distance"] for qa_id, item in matched.items()},
            item_distance,
            self.settings,
            out_units=units,
        )
        if dec is None:
            return None
        nearest = dict(matched)
        for qa_id, item in items.items():
            if qa_id not in nearest or item["distance"] < nearest[qa_id]["distance"]:
                nearest[qa_id] = item
        self._attach_matched(dec, nearest)
        reply = self._ask_model(nq, dec, llm_client, request_uuid, origin, timeout_as_unavailable=True)
        return apply_item_confirm(
            dec,
            reply,
            {record["id"]: record for record in self.records},
            item_distance,
            float(self.settings.QA_CONFIRM_BAND_MAX_DISTANCE),
        )

    def _ask_model(
        self, nq, dec: QADecision, llm_client, request_uuid, origin, timeout_as_unavailable=False
    ) -> dict | None:
        """Один вызов qa_confirm. None — ответа нет или он невалиден."""
        from assistant_api.qa_layer.confirm import confirm_messages, parse_confirm_reply

        records = {record["id"]: record for record in self.records}
        top_k = int(getattr(self.settings, "QA_CONFIRM_TOP_K", 5))
        limit = int(getattr(self.settings, "QA_CONFIRM_ANSWER_MAX_CHARS", 1500))
        candidates = dec.candidates[:top_k]
        if llm_client is None:
            return None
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

            if timeout_as_unavailable and isinstance(exc, LLMError) and exc.error_code == "TRAG-302":
                return None
            if isinstance(exc, (TRAGError, LLMError)):
                raise
            return None
        allowed = {item["qa_id"] for item in candidates}
        return parse_confirm_reply(getattr(result, "content", "") or "", allowed)

    def _confirm(self, nq, dec: QADecision, llm_client, request_uuid, origin) -> QADecision:
        from assistant_api.qa_layer.confirm import apply_confirm

        return apply_confirm(
            dec,
            self._ask_model(nq, dec, llm_client, request_uuid, origin),
            {record["id"]: record for record in self.records},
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
            "ref_replaced": dec.ref_replaced,
            "slot_soft": dec.slot_soft,
            "step": dec.step,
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
