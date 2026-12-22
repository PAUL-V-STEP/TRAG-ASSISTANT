from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import chromadb

from assistant_api.normalization.canonicalizer import canonicalize
from assistant_api.qa_layer.loader import load_qa_base
from assistant_api.qa_layer.document import DocumentParts
from assistant_api.qa_layer.items import QA_ITEM_RULES_VERSION, configured_rows
from assistant_api.qa_layer.review import verified_state
from assistant_api.kb import load_kb_text


def record_hash(rec: dict) -> str:
    blob = json.dumps(
        {k: rec.get(k) for k in ("id", "question", "paraphrases", "answer", "facts", "status")},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def collection_name(settings, kb_version: str) -> str:
    name = f"{settings.QA_COLLECTION_PREFIX}{kb_version}"
    if str(getattr(settings, "QA_EMBED_TEXT_VERSION", "1")) == "2":
        return f"{name}__t2"
    return name


def items_collection_name(settings, kb_version: str) -> str:
    """Коллекция строк по пунктам: у каждого варианта и версии правил своё имя."""
    source = getattr(settings, "QA_ITEM_ROWS", "off")
    form = "wq" if getattr(settings, "QA_ITEM_TEXT", "with_question") == "with_question" else "io"
    return f"{collection_name(settings, kb_version)}__items_{source}_{form}_r{QA_ITEM_RULES_VERSION}"


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def parse_matched_vid(vid: str) -> tuple[str, str, int]:
    qa_id, kind, index = str(vid).rsplit(":", 2)
    return qa_id, kind, int(index)


def collapse_hits(hits: list[dict]) -> dict[str, dict]:
    """Сворачивает строки коллекции до записей. При равном расстоянии — меньший matched_vid."""
    best: dict[str, dict] = {}
    for hit in hits:
        qa_id = hit.get("qa_id")
        vid = str(hit.get("id") or "")
        if not qa_id or not vid:
            continue
        distance = hit.get("distance")
        distance = 1.0 if distance is None else float(distance)
        previous = best.get(qa_id)
        if previous is None or distance < previous["distance"] or (
            distance == previous["distance"] and vid < previous["matched_vid"]
        ):
            _qa, kind, index = parse_matched_vid(vid)
            best[qa_id] = {
                "distance": distance,
                "matched_vid": vid,
                "matched_kind": kind,
                "matched_index": index,
            }
    return best


class QAStore:
    def __init__(self, settings, vector_store, kb_version: str):
        self.settings = settings
        self.vs = vector_store
        self.kb_version = kb_version
        self.client = vector_store.client
        self.name = collection_name(settings, kb_version)

    def get_or_create(self, rebuild=False):
        if rebuild:
            try:
                self.client.delete_collection(self.name)
            except Exception:
                pass
        try:
            return self.client.get_collection(self.name)
        except Exception:
            return self.client.create_collection(self.name, metadata={"hnsw:space": "cosine"})

    def build(self, records: list[dict], rebuild=False) -> dict:
        coll = self.get_or_create(rebuild=rebuild)
        existing = {}
        try:
            got = coll.get(include=["metadatas"])
            for i, mid in enumerate(got.get("ids") or []):
                existing[mid] = (got["metadatas"][i] or {}).get("rec_hash")
        except Exception:
            existing = {}
        wanted_ids = []
        added = updated = 0
        docs, ids, embs, metas = [], [], [], []
        for rec in records:
            if rec.get("status") in {"disabled", "invalid"}:
                continue
            rh = record_hash(rec)
            texts = [rec["question"], *(rec.get("paraphrases") or [])]
            kinds = ["question"] + ["paraphrase"] * len(rec.get("paraphrases") or [])
            can = canonicalize(rec["question"], kb_version=self.kb_version, settings=self.settings)
            rec["_canonical"] = can["canonical"]
            period = rec.get("period")
            period_s = ";".join(period) if isinstance(period, list) else (period or "")
            for i, (text, kind) in enumerate(zip(texts, kinds)):
                vid = f"{rec['id']}:{kind}:{i}"
                wanted_ids.append(vid)
                if existing.get(vid) == rh and not rebuild:
                    continue
                if vid in existing:
                    updated += 1
                else:
                    added += 1
                docs.append(text)
                ids.append(vid)
                embed_source = text
                if str(getattr(self.settings, "QA_EMBED_TEXT_VERSION", "1")) == "2":
                    from assistant_api.qa_layer.query_text import embedding_text

                    embed_source = embedding_text(text, self.settings)
                embs.append(
                    self.vs._create_embedding(
                        embed_source,
                        kind="embed_qa",
                        origin="index",
                        index_version=self.vs.index_version,
                    )
                )
                metas.append(
                    {
                        "qa_id": rec["id"],
                        "answer_group": rec.get("answer_group") or rec["id"],
                        "kind": kind,
                        "intent": rec.get("intent") or "",
                        "node": rec.get("node") or "",
                        "maintenance_level": rec.get("maintenance_level") or "",
                        "condition": rec.get("condition") or "",
                        "period": period_s,
                        "canonical": rec["_canonical"],
                        "verified": rec.get("verified_by") not in (None, "draft-ai"),
                        "kb_version": self.kb_version,
                        "rec_hash": rh,
                    }
                )
        stale = [i for i in existing if i not in wanted_ids]
        if stale:
            coll.delete(ids=stale)
        if docs:
            # delete updated ids first
            try:
                coll.delete(ids=ids)
            except Exception:
                pass
            coll.add(documents=docs, embeddings=embs, ids=ids, metadatas=metas)
        unchanged = len(wanted_ids) - added - updated
        from assistant_api.normalization.canonicalizer import glossary_abbreviations
        from assistant_api.normalization.glossary import load_glossary

        manifest = {
            "kb_version": self.kb_version,
            "embedding_model": self.settings.EMBEDDING_MODEL,
            "normalizer_version": self.settings.NORMALIZER_VERSION,
            "lemma_rules_version": self.settings.LEMMA_RULES_VERSION,
            "qa_embed_text_version": str(getattr(self.settings, "QA_EMBED_TEXT_VERSION", "1")),
            "abbreviations": glossary_abbreviations(load_glossary(self.settings)),
            "built_at": datetime.now().isoformat(),
            "records": len(records),
            "vectors": len(wanted_ids),
            "hashes": {r["id"]: record_hash(r) for r in records},
            "out_of_corpus_units": ["МПа", "Н·м"],
        }
        document = DocumentParts.parse(load_kb_text(self.settings)[0])
        states = [verified_state(record, document) for record in records]
        base_path = self.settings.resolve_path("QA_BASE_FILE")
        manifest["verified_count"] = states.count("verified")
        manifest["stale_count"] = states.count("stale_record") + states.count("stale_sections")
        manifest["disabled_count"] = states.count("disabled")
        manifest["invalid_count"] = states.count("invalid")
        manifest["unverified_count"] = len(states) - manifest["verified_count"] - manifest["disabled_count"] - manifest["invalid_count"]
        manifest["qa_base_sha256"] = hashlib.sha256(base_path.read_bytes()).hexdigest()
        mpath = self.settings.resolve_path("QA_MANIFEST_FILE")
        mpath.parent.mkdir(parents=True, exist_ok=True)
        mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"added": added, "updated": updated, "deleted": len(stale), "unchanged": unchanged, "vectors": len(wanted_ids)}

    def _item_hashes(self, coll) -> dict[str, str | None]:
        got = coll.get(include=["metadatas"])
        metas = got.get("metadatas") or []
        return {vid: (metas[i] or {}).get("text_hash") for i, vid in enumerate(got.get("ids") or [])}

    def build_items(self, records: list[dict], rebuild=False) -> dict:
        """Строит отдельную коллекцию строк по пунктам. Основная коллекция не затрагивается."""
        rows = configured_rows(records, self.settings)
        name = items_collection_name(self.settings, self.kb_version)
        try:
            coll = self.client.get_collection(name)
        except Exception:
            coll = self.client.create_collection(name, metadata={"hnsw:space": "cosine"})
        existing = self._item_hashes(coll)
        changed = [row for row in rows if rebuild or existing.get(row[0]) != _text_hash(row[2])]
        # Сначала все embeddings: при сбое оплаты прежние строки остаются целыми.
        vectors = []
        for _vid, _qa_id, text in changed:
            source = text
            if str(getattr(self.settings, "QA_EMBED_TEXT_VERSION", "1")) == "2":
                from assistant_api.qa_layer.query_text import embedding_text

                source = embedding_text(text, self.settings)
            vectors.append(
                self.vs._create_embedding(
                    source, kind="embed_qa", origin="index", index_version=self.vs.index_version
                )
            )
        wanted = {vid for vid, _qa_id, _text in rows}
        stale = [vid for vid in existing if vid not in wanted]
        replaced = [vid for vid, _qa_id, _text in changed if vid in existing]
        if stale or replaced:
            coll.delete(ids=stale + replaced)
        if changed:
            coll.add(
                ids=[vid for vid, _qa_id, _text in changed],
                documents=[text for _vid, _qa_id, text in changed],
                embeddings=vectors,
                metadatas=[
                    {"qa_id": qa_id, "kind": "item", "text_hash": _text_hash(text)} for _vid, qa_id, text in changed
                ],
            )
        return {
            "rows": len(rows),
            "records": len({qa_id for _vid, qa_id, _text in rows}),
            "added": len(changed) - len(replaced),
            "updated": len(replaced),
            "deleted": len(stale),
        }

    def items_problem(self, records: list[dict]) -> str | None:
        """None, если коллекция строк построена и соответствует базе; иначе причина."""
        try:
            coll = self.client.get_collection(items_collection_name(self.settings, self.kb_version))
        except Exception:
            return "коллекция строк по пунктам не построена"
        wanted = {vid: _text_hash(text) for vid, _qa_id, text in configured_rows(records, self.settings)}
        if self._item_hashes(coll) != wanted:
            return "коллекция строк по пунктам не соответствует базе"
        return None

    def query(self, text: str, embed, top_k: int) -> list[dict]:
        try:
            coll = self.client.get_collection(self.name)
        except Exception:
            return []
        return self._search(coll, embed(text), top_k)

    def query_items(self, vector, top_k: int) -> list[dict]:
        """Поиск по строкам пунктов готовым вектором вопроса, без нового embedding."""
        try:
            coll = self.client.get_collection(items_collection_name(self.settings, self.kb_version))
        except Exception:
            return []
        return self._search(coll, vector, top_k)

    def _search(self, coll, vector, top_k: int) -> list[dict]:
        res = coll.query(query_embeddings=[vector], n_results=top_k)
        out = []
        if not res.get("ids"):
            return out
        for i, vid in enumerate(res["ids"][0]):
            meta = (res.get("metadatas") or [[{}]])[0][i] or {}
            dist = (res.get("distances") or [[None]])[0][i]
            out.append({"id": vid, "qa_id": meta.get("qa_id"), "distance": dist, "meta": meta})
        return out

    def min_distance(self, text: str, embed, qa_ids: list[str]) -> float | None:
        """Минимальный distance по всем формулировкам указанных записей, без отсечения пула."""
        if not qa_ids:
            return None
        try:
            coll = self.client.get_collection(self.name)
        except Exception:
            return None
        where = {"qa_id": qa_ids[0]} if len(qa_ids) == 1 else {"qa_id": {"$in": list(qa_ids)}}
        got = coll.get(where=where, include=[])
        count = len(got.get("ids") or [])
        if count == 0:
            return None
        qe = embed(text)
        res = coll.query(query_embeddings=[qe], n_results=count, where=where)
        distances = (res.get("distances") or [[]])[0]
        values = [float(item) for item in distances if item is not None]
        return min(values) if values else None
