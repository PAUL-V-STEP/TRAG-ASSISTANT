"""Отчёт о перекрытиях формулировок Q-A (ТЗ 1.4.19, 5.9.11)."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from assistant_api.indexing import canonical_json
from assistant_api.normalization.canonicalizer import canonicalize
from assistant_api.normalization.intent_rules import INTENT_RULES_VERSION, detect_intent
from assistant_api.normalization.schema import Entities, InputFix, NormalizedQuery
from assistant_api.qa_layer.loader import fact_norm, load_qa_base
from assistant_api.qa_layer.matcher import _slot_extra, slots_ok

CLASS_RANK = {"rewrite": 0, "confirm_only": 1, "separable": 2, "group": 3}


def working_band_max(settings) -> float:
    if getattr(settings, "QA_CONFIRM_BAND_SELECTED", False):
        return float(settings.QA_CONFIRM_BAND_MAX_DISTANCE)
    return 0.40


def cosine_distance(left: list[float], right: list[float]) -> float:
    dot = 0.0
    norm_l = 0.0
    norm_r = 0.0
    for a, b in zip(left, right):
        dot += a * b
        norm_l += a * a
        norm_r += b * b
    if norm_l == 0 or norm_r == 0:
        return 1.0
    return 1.0 - dot / math.sqrt(norm_l * norm_r)


def _forms(record: dict) -> list[tuple[str, str, int, str]]:
    texts = [record.get("question") or "", *(record.get("paraphrases") or [])]
    rows = []
    for index, text in enumerate(texts):
        kind = "question" if index == 0 else "paraphrase"
        rows.append((f"{record['id']}:{kind}:{index}", kind, index, text))
    return rows


_NQ_CACHE: dict[tuple[str, str], NormalizedQuery] = {}


def _nq(text: str, settings) -> NormalizedQuery:
    key = (text, str(getattr(settings, "LEMMA_RULES_VERSION", "")))
    cached = _NQ_CACHE.get(key)
    if cached is not None:
        return cached
    can = canonicalize(text, settings=settings)
    query = NormalizedQuery(
        raw=text,
        cleaned=text,
        input_fix=InputFix(text=text),
        standalone=text,
        canonical=can["canonical"],
        intent=can["intent"],
        entities=can["entities"] if can.get("entities") is not None else Entities(),
    )
    _NQ_CACHE[key] = query
    return query


def blocks_direct(text: str, record: dict, settings) -> bool:
    intent, _ = detect_intent(text)
    if intent != "other" and intent != record.get("intent"):
        return True
    query = _nq(text, settings)
    if not slots_ok(query, record)[0]:
        return True
    extra, _unknown = _slot_extra(query, record)
    return extra


def formulation_class(left: dict, right: dict, left_text: str, right_text: str, settings, rewrite: bool) -> str:
    if fact_norm(left.get("answer") or "") == fact_norm(right.get("answer") or ""):
        return "group"
    if blocks_direct(left_text, right, settings) and blocks_direct(right_text, left, settings):
        return "separable"
    if rewrite:
        return "rewrite"
    return "confirm_only"


def pair_sha256(left: dict, right: dict, settings) -> str:
    def payload(record: dict) -> dict:
        forms = []
        for vid, _kind, _index, text in _forms(record):
            forms.append({"vid": vid, "text": fact_norm(text)})
        return {
            "forms": forms,
            "answer": fact_norm(record.get("answer") or ""),
            "intent": record.get("intent"),
            "slots": {
                key: record.get(key)
                for key in ("maintenance_level", "node", "part", "operation", "period", "condition")
            },
        }

    ordered = sorted([left, right], key=lambda item: item["id"])
    blob = {
        "records": [payload(ordered[0]), payload(ordered[1])],
        "embedding_model": settings.EMBEDDING_MODEL,
        "qa_embed_text_version": str(getattr(settings, "QA_EMBED_TEXT_VERSION", "1")),
        "intent_rules_version": INTENT_RULES_VERSION,
        "lemma_rules_version": str(settings.LEMMA_RULES_VERSION),
    }
    return hashlib.sha256(canonical_json(blob).encode("utf-8")).hexdigest()


def analyze(records: list[dict], embeddings: dict[str, list[float]], settings, band_max: float) -> dict:
    active = [record for record in records if record.get("status") not in {"disabled", "invalid"}]
    by_id = {record["id"]: record for record in active}
    forms = []
    for record in active:
        group = record.get("answer_group") or record["id"]
        for vid, kind, index, text in _forms(record):
            if vid not in embeddings:
                raise ValueError(f"нет embedding для {vid}")
            forms.append({"vid": vid, "qa_id": record["id"], "group": group, "kind": kind, "index": index, "text": text})
    distances = {}
    for i, left in enumerate(forms):
        for right in forms[i + 1 :]:
            distances[(left["vid"], right["vid"])] = cosine_distance(embeddings[left["vid"]], embeddings[right["vid"]])
            distances[(right["vid"], left["vid"])] = distances[(left["vid"], right["vid"])]

    margin = float(settings.QA_MIN_MARGIN)
    hybrid = float(settings.QA_HYBRID_MAX_DISTANCE)
    isolated = float(getattr(settings, "QA_OVERLAP_ISOLATED_DISTANCE", 0.40))
    form_rows = []
    pair_rows = []
    for form in forms:
        own = [
            distances[(form["vid"], other["vid"])]
            for other in forms
            if other["vid"] != form["vid"] and other["group"] == form["group"]
        ]
        d_own = min(own) if own else None
        codes = []
        if d_own is not None and d_own > isolated:
            codes.append("O-05")
        foreign_ids = sorted({other["qa_id"] for other in forms if other["group"] != form["group"]})
        nearest_foreign = None
        nearest_d = None
        nearest_gap = None
        for foreign_id in foreign_ids:
            candidates = [other for other in forms if other["qa_id"] == foreign_id]
            best = min(candidates, key=lambda other: (distances[(form["vid"], other["vid"])], other["vid"]))
            d_foreign = distances[(form["vid"], best["vid"])]
            gap = None if d_own is None else d_foreign - d_own
            row_codes = []
            if gap is not None and gap < 0:
                row_codes.append("O-01")
            if gap is not None and 0 <= gap < margin:
                row_codes.append("O-02")
            if d_foreign <= hybrid and (gap is None or gap < margin):
                row_codes.append("O-03")
            if d_foreign <= band_max and not row_codes:
                row_codes.append("O-04")
            rewrite = "O-01" in row_codes
            klass = formulation_class(by_id[form["qa_id"]], by_id[foreign_id], form["text"], best["text"], settings, rewrite)
            switch = None
            if klass == "separable" and d_foreign <= band_max:
                switch = "near" if any(code in row_codes for code in ("O-01", "O-02", "O-03")) else "wide"
            if row_codes or switch:
                pair_rows.append(
                    {
                        "vid": form["vid"],
                        "foreign_vid": best["vid"],
                        "qa_id": form["qa_id"],
                        "foreign_id": foreign_id,
                        "d_own": d_own,
                        "d_foreign": d_foreign,
                        "gap": gap,
                        "codes": row_codes,
                        "class": klass,
                        "switch_risk": switch,
                        "text": form["text"],
                        "foreign_text": best["text"],
                    }
                )
            if nearest_d is None or d_foreign < nearest_d:
                nearest_d = d_foreign
                nearest_foreign = foreign_id
                nearest_gap = gap
        form_rows.append(
            {
                "vid": form["vid"],
                "d_own": d_own,
                "nearest_foreign_id": nearest_foreign,
                "d_foreign": nearest_d,
                "gap": nearest_gap,
                "codes": codes,
            }
        )

    record_pairs = {}
    for row in pair_rows:
        key = tuple(sorted((row["qa_id"], row["foreign_id"])))
        record_pairs.setdefault(key, []).append(row)
    pairs = []
    for (left_id, right_id), rows in record_pairs.items():
        high = [row for row in rows if any(code in row["codes"] for code in ("O-01", "O-02", "O-03"))]
        basis = high or rows
        klass = min((row["class"] for row in basis), key=lambda name: CLASS_RANK[name])
        switches = {row["switch_risk"] for row in rows if row["switch_risk"]}
        switch = "near" if "near" in switches else ("wide" if "wide" in switches else None)
        pairs.append(
            {
                "qa_id1": left_id,
                "qa_id2": right_id,
                "overlap_key": f"O:{left_id}:{right_id}",
                "class": klass,
                "switch_risk": switch,
                "min_distance": min(row["d_foreign"] for row in rows),
                "pair_sha256": pair_sha256(by_id[left_id], by_id[right_id], settings),
                "rows": rows,
            }
        )
    pairs.sort(key=lambda item: (_pair_order(item), item["min_distance"], item["qa_id1"], item["qa_id2"]))
    return {"forms": form_rows, "pairs": pairs, "band_max": band_max, "form_count": len(forms), "pair_count": len(distances) // 2}


def _pair_order(item: dict) -> int:
    high = any(
        row["class"] in {"rewrite", "confirm_only"} and any(code in row["codes"] for code in ("O-01", "O-03"))
        for row in item["rows"]
    )
    if high:
        return 0
    if item["switch_risk"] == "near":
        return 1
    if any(any(code in row["codes"] for code in ("O-01", "O-03")) for row in item["rows"]):
        return 2
    if any("O-02" in row["codes"] for row in item["rows"]):
        return 3
    if item["switch_risk"] == "wide":
        return 4
    return 5


def accepted_keys(settings, report: dict) -> set[str]:
    path = settings.resolve_path("QA_REVIEW_LOG")
    latest = {}
    if path and path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("action") == "overlap_reviewed" and row.get("phase") == "done":
                latest[row.get("overlap_key")] = row
    accepted = set()
    by_key = {item["overlap_key"]: item for item in report["pairs"]}
    for key, row in latest.items():
        current = by_key.get(key)
        if current and row.get("decision") == "accepted" and row.get("pair_sha256") == current["pair_sha256"]:
            accepted.add(key)
    return accepted


def unreviewed_high(report: dict, accepted: set[str]) -> list[dict]:
    found = []
    for item in report["pairs"]:
        if item["overlap_key"] in accepted:
            continue
        if item["class"] in {"rewrite", "confirm_only"} and any(
            any(code in row["codes"] for code in ("O-01", "O-03")) for row in item["rows"]
        ):
            found.append(item)
    return found


def report_freshness(settings, manifest: dict | None) -> tuple[bool, str]:
    if not manifest or not manifest.get("overlap_report"):
        return False, "отчёт отсутствует"
    info = manifest["overlap_report"]
    path = Path(info.get("path") or "")
    if not path.is_file():
        return False, "файла отчёта нет"
    base = settings.resolve_path("QA_BASE_FILE")
    digest = hashlib.sha256(base.read_bytes()).hexdigest()
    if info.get("qa_base_sha256") != digest:
        return False, "другой SHA-256 базы"
    if info.get("band_max") is None:
        return False, "band_max отсутствует"
    if float(info["band_max"]) != working_band_max(settings):
        return False, "band_max не равен рабочему"
    return True, "актуален"


def load_embeddings(store) -> dict[str, list[float]]:
    from assistant_api.qa_layer.store import record_hash

    try:
        coll = store.client.get_collection(store.name)
    except Exception as exc:
        raise RuntimeError("коллекция Q-A отсутствует; выполните qa_tool build") from exc
    got = coll.get(include=["embeddings", "metadatas"])
    ids = got.get("ids") or []
    vectors = got.get("embeddings")
    metas = got.get("metadatas") or []
    if vectors is None or len(ids) == 0:
        raise RuntimeError("коллекция Q-A пуста; выполните qa_tool build")
    records = {
        record["id"]: record
        for record in load_qa_base(store.settings.resolve_path("QA_BASE_FILE")).get("records") or []
        if record.get("status") not in {"disabled", "invalid"}
    }
    expected_version = str(getattr(store.settings, "QA_EMBED_TEXT_VERSION", "1"))
    manifest_path = store.settings.resolve_path("QA_MANIFEST_FILE")
    if manifest_path and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("kb_version") and manifest.get("kb_version") != store.kb_version:
            raise RuntimeError("коллекция Q-A устарела; выполните qa_tool build")
        stored_text = manifest.get("qa_embed_text_version")
        if stored_text is not None and str(stored_text) != expected_version:
            raise RuntimeError("коллекция Q-A устарела; выполните qa_tool build")
    for vid, meta in zip(ids, metas):
        qa_id = (meta or {}).get("qa_id")
        record = records.get(qa_id)
        if record is None or (meta or {}).get("rec_hash") != record_hash(record):
            raise RuntimeError("коллекция Q-A устарела; выполните qa_tool build")
        if (meta or {}).get("kb_version") not in {None, "", store.kb_version}:
            raise RuntimeError("коллекция Q-A устарела; выполните qa_tool build")
    return {vid: [float(value) for value in vector] for vid, vector in zip(ids, vectors)}


def build_overlap_report(settings, store, *, band_max: float | None = None, ids: set[str] | None = None, update_manifest: bool = True) -> dict:
    records = load_qa_base(settings.resolve_path("QA_BASE_FILE")).get("records") or []
    if ids:
        records = [record for record in records if record.get("id") in ids]
    band = working_band_max(settings) if band_max is None else float(band_max)
    if not 0.25 <= band <= 0.40:
        raise ValueError("band_max должен быть от 0.25 до 0.40")
    embeddings = load_embeddings(store)
    report = analyze(records, embeddings, settings, band)
    accepted = accepted_keys(settings, report)
    report["unreviewed"] = [item["overlap_key"] for item in unreviewed_high(report, accepted)]
    report["qa_base_sha256"] = hashlib.sha256(settings.resolve_path("QA_BASE_FILE").read_bytes()).hexdigest()
    report["kb_version"] = getattr(store, "kb_version", "")
    report["embedding_model"] = settings.EMBEDDING_MODEL
    report["qa_embed_text_version"] = str(getattr(settings, "QA_EMBED_TEXT_VERSION", "1"))
    report["qa_hybrid_max_distance"] = float(settings.QA_HYBRID_MAX_DISTANCE)
    report["qa_min_margin"] = float(settings.QA_MIN_MARGIN)
    report["qa_overlap_isolated_distance"] = float(getattr(settings, "QA_OVERLAP_ISOLATED_DISTANCE", 0.40))
    report["diagnostic"] = bool(ids) or band != working_band_max(settings)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = settings.resolve_path("QA_REPORTS_DIR")
    out_dir.mkdir(parents=True, exist_ok=True)
    previous = _previous_report(settings, out_dir)
    _mark_changes(report, previous)
    json_path = out_dir / f"overlap_{stamp}.json"
    md_path = out_dir / f"overlap_{stamp}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(_markdown(report), encoding="utf-8")
    report["path"] = str(md_path)
    diagnostic = bool(ids) or band != working_band_max(settings)
    if update_manifest and not diagnostic:
        manifest_path = settings.resolve_path("QA_MANIFEST_FILE")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
        manifest["overlap_report"] = {
            "path": str(md_path),
            "built_at": datetime.now(timezone.utc).isoformat(),
            "qa_base_sha256": report["qa_base_sha256"],
            "band_max": band,
        }
        manifest["overlap_unreviewed_high"] = len(report["unreviewed"])
        manifest["overlap_switch_risk_near"] = sum(1 for item in report["pairs"] if item["switch_risk"] == "near")
        manifest["overlap_switch_risk_wide"] = sum(1 for item in report["pairs"] if item["switch_risk"] == "wide")
        manifest["overlap_warn"] = sum(1 for item in report["pairs"] if any("O-02" in row["codes"] for row in item["rows"]))
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def _previous_report(settings, out_dir: Path) -> dict | None:
    manifest_path = settings.resolve_path("QA_MANIFEST_FILE")
    if manifest_path and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        info = manifest.get("overlap_report") or {}
        raw = info.get("path") or ""
        if raw:
            path = Path(raw).with_suffix(".json")
            if path.is_file():
                return json.loads(path.read_text(encoding="utf-8"))
    files = sorted(out_dir.glob("overlap_*.json"))
    if not files:
        return None
    return json.loads(files[-1].read_text(encoding="utf-8"))


def _warning_keys(report: dict) -> set[str]:
    keys = set()
    for item in report.get("pairs") or []:
        for row in item.get("rows") or []:
            for code in row.get("codes") or []:
                keys.add(f"{code}:{row['vid']}:{row['foreign_vid']}")
    return keys


def _mark_changes(report: dict, previous: dict | None) -> None:
    current = _warning_keys(report)
    old = _warning_keys(previous) if previous else set()
    report["new_warnings"] = sorted(current - old)
    report["gone_warnings"] = sorted(old - current)
    for item in report["pairs"]:
        for row in item["rows"]:
            row["new"] = any(f"{code}:{row['vid']}:{row['foreign_vid']}" in report["new_warnings"] for code in row["codes"])


def review_overlap(settings, overlap_key: str, decision: str, by: str, note: str) -> str:
    from assistant_api.qa_layer.commands import _append_journal, _ensure_no_pending, _journal_record, _require_reviewer

    if decision not in {"accepted", "fix"}:
        raise ValueError("decision должен быть accepted или fix")
    _require_reviewer(settings, by)
    _ensure_no_pending(settings)
    manifest_path = settings.resolve_path("QA_MANIFEST_FILE")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    fresh, reason = report_freshness(settings, manifest)
    if not fresh:
        raise ValueError(f"отчёт неактуален: {reason}; выполните qa_tool overlap")
    report_path = Path(manifest["overlap_report"]["path"]).with_suffix(".json")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    pair = next((item for item in report["pairs"] if item["overlap_key"] == overlap_key), None)
    if pair is None:
        raise ValueError("пары нет в текущем отчёте")
    import uuid

    op_id = str(uuid.uuid4())
    extra = {"overlap_key": overlap_key, "pair_sha256": pair["pair_sha256"], "decision": decision}
    _append_journal(settings, _journal_record(settings, op_id=op_id, phase="intent", action="overlap_reviewed", qa_id=pair["qa_id1"], by=by, note=note, **extra))
    fresh, reason = report_freshness(settings, json.loads(manifest_path.read_text(encoding="utf-8")))
    if not fresh:
        _append_journal(settings, _journal_record(settings, op_id=op_id, phase="aborted", action="overlap_reviewed", qa_id=pair["qa_id1"], by=by, note=note, **extra))
        raise ValueError(f"отчёт стал неактуален: {reason}")
    _append_journal(settings, _journal_record(settings, op_id=op_id, phase="done", action="overlap_reviewed", qa_id=pair["qa_id1"], by=by, note=note, **extra))
    accepted = accepted_keys(settings, report)
    manifest["overlap_unreviewed_high"] = len(unreviewed_high(report, accepted))
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return "done"


def _markdown(report: dict) -> str:
    lines = [
        "# Перекрытия формулировок",
        "",
        f"- qa_base_sha256: {report.get('qa_base_sha256')}",
        f"- kb_version: {report.get('kb_version')}",
        f"- embedding_model: {report.get('embedding_model')}",
        f"- qa_embed_text_version: {report.get('qa_embed_text_version')}",
        f"- band_max: {report['band_max']}",
        f"- QA_HYBRID_MAX_DISTANCE: {report.get('qa_hybrid_max_distance')}",
        f"- QA_MIN_MARGIN: {report.get('qa_min_margin')}",
        f"- QA_OVERLAP_ISOLATED_DISTANCE: {report.get('qa_overlap_isolated_distance')}",
        f"- формулировок: {report['form_count']}",
        f"- пар: {report['pair_count']}",
        f"- необработанных: {len(report['unreviewed'])}",
        "",
        "## Формулировки",
        "",
    ]
    for form in report["forms"]:
        lines.append(
            f"- {form['vid']} d_own={form['d_own']} foreign={form['nearest_foreign_id']} "
            f"d_foreign={form['d_foreign']} gap={form['gap']} codes={','.join(form['codes']) or '-'}"
        )
    lines.extend(["", "## Пары формулировок", ""])
    for item in report["pairs"]:
        for row in item["rows"]:
            mark = " new" if row.get("new") else ""
            lines.append(
                f"- {','.join(row['codes']) or '-'} {row['vid']} ↔ {row['foreign_vid']} "
                f"d={row['d_foreign']:.4f} gap={row['gap']} class={row['class']} "
                f"switch_risk={row['switch_risk'] or '-'}{mark}"
            )
            if any(code in row["codes"] for code in ("O-01", "O-02", "O-03")):
                lines.append(f"  - {row['text']}")
                lines.append(f"  - {row['foreign_text']}")
    lines.extend(["", "## Пары записей", ""])
    for item in report["pairs"]:
        lines.append(
            f"- {item['overlap_key']} class={item['class']} switch_risk={item['switch_risk'] or '-'} "
            f"d={item['min_distance']:.4f} pair_sha256={item['pair_sha256']}"
        )
    if report.get("gone_warnings"):
        lines.extend(["", "## Исчезнувшие предупреждения", ""])
        lines.extend(f"- {key}" for key in report["gone_warnings"])
    return "\n".join(lines) + "\n"
