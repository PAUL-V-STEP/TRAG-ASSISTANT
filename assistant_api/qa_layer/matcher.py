from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Optional

from assistant_api.normalization.canonicalizer import lemmatize_token
from assistant_api.normalization.schema import NormalizedQuery
from assistant_api.normalization.text_clean import fold_yo, tokenize


@dataclass
class QADecision:
    decision: str = "none"
    qa_id: Optional[str] = None
    record: Optional[dict] = None
    d1: Optional[float] = None
    margin: Optional[float] = None
    reason: Optional[str] = None
    candidates: list[dict] = field(default_factory=list)
    skipped: bool = False
    verified_state: Optional[str] = None
    needs_confirm: bool = False
    direct_band: Optional[str] = None
    qa_direct_basis: Optional[str] = None
    confirm_qa_id: Optional[str] = None
    confirm_scope: Optional[str] = None
    confirm_intent: Optional[str] = None
    slot_unknown: bool = False
    wide_direct_ok: bool = True
    wide_block_reason: Optional[str] = None
    slot_soft: Optional[str] = None
    step: int = 1  # 2 — решение второго шага по пунктам ответа (1.4.22)
    ref_replaced: Optional[dict] = None  # решение, заменённое правилом ref_absent (1.4.25)


SECOND_STEP_REASONS = {"above_hybrid", "no_candidates"}


def stop_rules(text: str, out_of_corpus_units: list[str]) -> Optional[str]:
    low = fold_yo(text)
    if re.search(r"ТО-\d", text, re.I):
        m = re.search(r"ТО-(\d+)", text, re.I)
        if m and m.group(1) not in {"1"}:
            return "level_out_of_corpus"
    for u in out_of_corpus_units:
        if u.lower() in low.lower():
            return "unit_out_of_corpus"
    return None


def _overlap(query: str, rec: dict) -> float:
    q = set(tokenize(query or ""))
    if not q:
        return 0.0
    texts = [rec.get("question") or ""] + list(rec.get("paraphrases") or [])
    best = 0.0
    for text in texts:
        s = set(tokenize(text))
        if not s:
            continue
        best = max(best, len(q & s) / len(q | s))
    return best


def _lemma_overlap(query: str, rec: dict) -> float:
    q = {lemmatize_token(t) for t in tokenize(query or "")}
    if not q:
        return 0.0
    best = 0.0
    for text in [rec.get("question") or "", *(rec.get("paraphrases") or [])]:
        s = {lemmatize_token(t) for t in tokenize(text)}
        if s:
            best = max(best, len(q & s) / len(q | s))
    return best


def _lexical_score(nq: NormalizedQuery, rec: dict) -> float:
    """Леммы плюс признаки, различающие intent, вид обслуживания и слоты. Вес 0,3 задаётся снаружи."""
    overlap = _lemma_overlap(nq.standalone or nq.raw, rec)
    comparisons = []
    if nq.intent and rec.get("intent"):
        comparisons.append(rec.get("intent") == nq.intent)
    level = nq.entities.maintenance_level
    if level and rec.get("maintenance_level"):
        comparisons.append(rec.get("maintenance_level") == level)
    for slot in ("operation", "part", "condition"):
        expected = getattr(nq.entities, slot)
        if expected:
            comparisons.append(rec.get(slot) == expected)
    if nq.intent == "parameter_value" and rec.get("intent") == "parameter_value":
        markers = _parameter_markers(nq.standalone or nq.raw)
        if len(markers) == 1:
            blob = " ".join([rec.get("question") or "", rec.get("answer") or ""]).lower()
            broad = sum(marker in blob for marker in ("температур", "вод", "загрязн", "класс"))
            comparisons.append(markers[0] in blob and broad <= 2)
    if not comparisons:
        return overlap
    slot_match = sum(comparisons) / len(comparisons)
    return min(1.0, 0.8 * overlap + 0.2 * slot_match)


def _parameter_markers(text: str) -> list[str]:
    low = (text or "").lower()
    return [marker for marker in ("вод", "температур", "загрязн", "класс чистот", "момент") if marker in low]


def slots_ok(nq: NormalizedQuery, rec: dict) -> tuple[bool, str]:
    e = nq.entities
    if e.maintenance_level and rec.get("maintenance_level") and e.maintenance_level != rec.get("maintenance_level"):
        return False, "level"
    if e.node and rec.get("node") and e.node != rec.get("node"):
        return False, "node"
    rec_period = rec.get("period")
    periods = rec_period if isinstance(rec_period, list) else ([rec_period] if rec_period else [])
    if e.period and periods and e.period not in periods:
        return False, "period"
    rc = rec.get("condition")
    qc = e.condition
    if (rc or None) != (qc or None):
        return False, "condition"
    return True, "ok"


def slot_soft_reason(nq: NormalizedQuery, rec: dict) -> str | None:
    """Мягкое несовпадение: запись можно показать модели, но прямой ответ запрещён.

    level — в вопросе названы несколько видов обслуживания, вид записи среди них;
    period — период вопроса отличается от периода записи;
    condition — условие есть у записи, но в вопросе не названо и не исключено.
    Два и более несовпадения сразу, другой узел или условие, которого нет в записи, — конфликт.
    """
    entities = nq.entities
    level = rec.get("maintenance_level")
    level_bad = bool(entities.maintenance_level and level and entities.maintenance_level != level)
    if level_bad and level not in nq.named_levels:
        return None
    if entities.node and rec.get("node") and entities.node != rec.get("node"):
        return None
    recorded = rec.get("period")
    periods = recorded if isinstance(recorded, list) else ([recorded] if recorded else [])
    period_bad = bool(entities.period and periods and entities.period not in periods)
    condition = rec.get("condition") or None
    condition_bad = condition != (entities.condition or None)
    if condition_bad and (entities.condition or nq.condition_excluded):
        return None
    found = [
        name
        for name, bad in (("level", level_bad), ("period", period_bad), ("condition", condition_bad))
        if bad
    ]
    return found[0] if len(found) == 1 else None


def _promote_soft(nq: NormalizedQuery, pool: list[dict], soft: list[dict], settings, limit: float) -> list[dict]:
    """Ставит мягкие записи первыми, если точных записей ближе QA_HYBRID_MAX_DISTANCE нет.

    Мягкая запись должна быть ближе любой точной не менее чем на QA_MIN_MARGIN.
    Иначе пул не меняется, поэтому решения с d1 <= QA_HYBRID_MAX_DISTANCE остаются прежними.
    """
    if pool and pool[0]["d_eff"] <= settings.QA_HYBRID_MAX_DISTANCE:
        return pool
    nearest = min((c["d_eff"] for c in pool), default=math.inf)
    eligible = [
        c
        for c in soft
        if c["d_eff"] <= limit
        and nearest - c["d_eff"] >= settings.QA_MIN_MARGIN
        and nq.intent in {"other", c["record"].get("intent")}
    ]
    if not eligible:
        return pool
    _score(nq, eligible, settings)
    return eligible + pool


def _score(nq: NormalizedQuery, pool: list[dict], settings) -> None:
    lexical = [_lexical_score(nq, c["record"]) for c in pool]
    emb_norm = _minmax([1.0 - c["d_eff"] for c in pool])
    lex_norm = _minmax(lexical)
    lexical_weight = getattr(settings, "QA_LEXICAL_WEIGHT", 0.3)
    embedding_weight = 1.0 - lexical_weight
    for i, candidate in enumerate(pool):
        candidate["emb_score"] = 1.0 - candidate["d_eff"]
        candidate["lex_score"] = lexical[i]
        candidate["emb_norm"] = emb_norm[i]
        candidate["lex_norm"] = lex_norm[i]
        candidate["combined_score"] = embedding_weight * emb_norm[i] + lexical_weight * lex_norm[i]
    pool.sort(key=lambda c: (-c["combined_score"], c["d_eff"], c["record"]["id"]))


def _prefer_intent(nq: NormalizedQuery, pool: list[dict], settings) -> None:
    """При почти равном расстоянии победителем становится запись с типом ответа вопроса.

    Пороги и веса не меняются.
    Правило действует только до QA_HYBRID_MAX_DISTANCE: в широкой полосе решает модель.
    """
    best = pool[0]
    if nq.intent == "other" or best["record"].get("intent") == nq.intent:
        return
    limit = settings.QA_HYBRID_MAX_DISTANCE
    if best["d_eff"] > limit:
        return
    for index, candidate in enumerate(pool[1:], 1):
        if (
            candidate["record"].get("intent") == nq.intent
            and candidate["d_eff"] <= limit
            and candidate["d_eff"] - best["d_eff"] < settings.QA_MIN_MARGIN
        ):
            pool.insert(0, pool.pop(index))
            return


def _minmax(values: list[float]) -> list[float]:
    lo = min(values)
    hi = max(values)
    if hi == lo:
        return [0.0] * len(values)
    return [(x - lo) / (hi - lo) for x in values]


def decide(
    nq: NormalizedQuery,
    records: list[dict],
    distances: dict[str, float],
    settings,
    ignore_verified: bool = False,
    out_units: list[str] | None = None,
) -> QADecision:
    if settings.QA_STOP_RULES_ENABLED:
        reason = stop_rules(nq.standalone or nq.raw, out_units or [])
        if reason:
            return QADecision(decision="none", reason=reason)

    # 1.2: vector hits агрегируются до уникальных записей и ограничиваются пулом.
    by_id = {r["id"]: r for r in records if r.get("status") not in {"disabled", "invalid"}}
    ranked = sorted(
        ((distances[rid], rid) for rid in by_id if distances.get(rid) is not None),
        key=lambda item: (item[0], item[1]),
    )
    candidate_k = getattr(settings, "QA_CANDIDATE_K", 20)
    pool = []
    for raw_distance, rid in ranked[:candidate_k]:
        pool.append({"record": by_id[rid], "raw_distance": raw_distance, "d_eff": raw_distance})

    # 1.3: только действительно уникальный canonical получает d_eff=0.
    canonical_ids = [
        rid for rid, rec in by_id.items() if nq.canonical and rec.get("_canonical") == nq.canonical
    ]
    canonical_unique_id = canonical_ids[0] if len(canonical_ids) == 1 else None
    if canonical_unique_id:
        existing = next((c for c in pool if c["record"]["id"] == canonical_unique_id), None)
        if existing is None:
            pool.append(
                {
                    "record": by_id[canonical_unique_id],
                    "raw_distance": distances.get(canonical_unique_id),
                    "d_eff": 0.0,
                }
            )
        else:
            existing["d_eff"] = 0.0

    # 1.4: конфликтующие slots удаляются до rerank.
    # Мягкие несовпадения откладываются: они участвуют только после точных записей (1.4.20).
    direct_mode = getattr(settings, "QA_DIRECT_MODE", "confirmed")
    band_max = float(getattr(settings, "QA_CONFIRM_BAND_MAX_DISTANCE", 0.25))
    confirm_limit = max(
        float(getattr(settings, "QA_DIRECT_CONFIRM_MAX_DISTANCE", settings.QA_HYBRID_MAX_DISTANCE)),
        band_max,
    )
    standalone_ok = getattr(nq, "rewrite_source", "raw") != "fallback" and not nq.needs_clarification
    verification_override = ignore_verified or not settings.QA_REQUIRE_VERIFIED
    exact, soft = [], []
    for c in pool:
        if slots_ok(nq, c["record"])[0]:
            exact.append(c)
            continue
        soft_reason = slot_soft_reason(nq, c["record"])
        usable = verification_override or (c["record"].get("_verified_state") or "draft") == "verified"
        if soft_reason and usable and direct_mode == "confirmed" and standalone_ok:
            c["slot_soft"] = soft_reason
            soft.append(c)
    pool = exact

    # 1.5: lexical/embedding rerank.
    if pool:
        _score(nq, pool, settings)
        _prefer_intent(nq, pool, settings)
    pool = _promote_soft(nq, pool, soft, settings, confirm_limit)
    if not pool:
        return QADecision(decision="none", reason="no_candidates")

    # 1.6: победитель и margin по d_eff между answer groups.
    # У мягкого победителя запас проверен по точным записям; прямой ответ ему всё равно запрещён.
    best = pool[0]
    slot_soft = best.get("slot_soft")
    best_group = best["record"].get("answer_group") or best["record"]["id"]
    other_distances = [
        c["d_eff"]
        for c in pool
        if (c["record"].get("answer_group") or c["record"]["id"]) != best_group
        and not (slot_soft and c.get("slot_soft"))
    ]
    margin = min(other_distances) - best["d_eff"] if other_distances else math.inf
    rec = best["record"]
    d1 = best["d_eff"]

    review_state = rec.get("_verified_state") or "draft"
    verified = (review_state == "verified") or verification_override
    intent_ok = rec.get("intent") == nq.intent
    nums_block_direct = False
    blob = " ".join([rec.get("question", ""), " ".join(rec.get("paraphrases") or []), rec.get("answer", "")])
    for n in nq.entities.numbers:
        if n.split()[0] not in blob and n not in blob:
            nums_block_direct = True

    # 1.7: режим distance сохраняет пороги 1.4.8; confirmed и off обрабатываются ниже.
    decision = "none"
    reason = "above_hybrid"
    direct_band = None
    if d1 <= settings.QA_DIRECT_MAX_DISTANCE:
        direct_band = "core"
    elif d1 <= settings.QA_HYBRID_MAX_DISTANCE:
        direct_band = "extended"
    elif d1 <= band_max:
        direct_band = "wide"
    rules_intent = nq.intent
    intent_allows_confirm = rules_intent == rec.get("intent") or rules_intent == "other"
    slot_extra, slot_unknown = _slot_extra(nq, rec)
    wide = direct_band == "wide" and band_max > settings.QA_HYBRID_MAX_DISTANCE
    confirm_ready = (
        direct_mode == "confirmed"
        and d1 <= confirm_limit
        and margin >= settings.QA_MIN_MARGIN
        and verified
        and standalone_ok
        and (
            wide
            or slot_soft
            or (intent_allows_confirm and not nums_block_direct and not slot_extra)
        )
    )
    wide_direct_ok = (not wide) or (intent_allows_confirm and not nums_block_direct and not slot_extra)
    wide_block_reason = None
    if wide and not intent_allows_confirm:
        wide_block_reason = "intent_mismatch"
    elif wide and nums_block_direct:
        wide_block_reason = "query_number"
    elif wide and slot_extra:
        wide_block_reason = "slot_extra"
    if slot_soft:
        wide_direct_ok = False
        wide_block_reason = "slot_soft"
    distance_direct = (
        d1 <= settings.QA_DIRECT_MAX_DISTANCE
        and margin >= settings.QA_MIN_MARGIN
        and intent_ok
        and verified
        and not nums_block_direct
    )
    if direct_mode == "distance" and distance_direct:
        decision = "direct"
        reason = "within_direct"
    elif direct_mode == "off" and distance_direct:
        decision = "hybrid"
        reason = "direct_off"
    elif confirm_ready:
        decision = "hybrid"
        reason = "confirm_pending"
    elif d1 <= settings.QA_HYBRID_MAX_DISTANCE:
        if review_state in {"stale_record", "stale_sections"} and not verification_override:
            decision = "none"
            reason = review_state
        elif not verified and settings.QA_REQUIRE_VERIFIED and getattr(settings, "QA_HYBRID_DRAFT_MODE", "exclude") == "exclude":
            decision = "none"
            reason = "draft_excluded"
        else:
            decision = "hybrid"
            reason = "within_hybrid" if (verified or not settings.QA_REQUIRE_VERIFIED) else "draft-ai"
            if direct_mode == "confirmed" and not intent_allows_confirm:
                reason = "intent_mismatch"
            elif not intent_ok:
                reason = "intent_mismatch"
            if nums_block_direct:
                reason = "query_number"
            elif slot_extra and direct_mode == "confirmed":
                reason = "slot_extra"
            elif margin < 0:
                reason = "rerank_inversion"
    if settings.QA_MODE == "hybrid_only" and decision == "direct":
        decision = "hybrid"
        reason = "hybrid_only"

    # 1.8: в отчёт попадают кандидаты после rerank, а не исходный nearest-порядок.
    vector_ranks = {
        c["record"]["id"]: rank for rank, c in enumerate(
            sorted(pool, key=lambda x: (x["raw_distance"] if x["raw_distance"] is not None else 1.0, x["record"]["id"])),
            1,
        )
    }
    candidates = []
    for rank, candidate in enumerate(pool, 1):
        rid = candidate["record"]["id"]
        match_kind = "canonical_unique" if rid == canonical_unique_id else (
            "hybrid" if rank != vector_ranks[rid] else "embedding"
        )
        candidates.append(
            {
                "qa_id": rid,
                "distance": candidate["raw_distance"],
                "d": candidate["d_eff"],
                "d_eff": candidate["d_eff"],
                "raw_distance": candidate["raw_distance"],
                "emb_score": candidate["emb_score"],
                "lex_score": candidate["lex_score"],
                "combined_score": candidate["combined_score"],
                "emb_norm": candidate["emb_norm"],
                "lex_norm": candidate["lex_norm"],
                "rank_vector": vector_ranks[rid],
                "rank": rank,
                "match_kind": match_kind,
                "slots_ok": not candidate.get("slot_soft"),
                "slot_soft": candidate.get("slot_soft"),
                "group": candidate["record"].get("answer_group") or rid,
                "overlap": _overlap(nq.standalone or nq.raw, candidate["record"]),
                "decision_reason": reason if rid == rec["id"] else None,
            }
        )
    top_k = getattr(settings, "QA_TOP_K", getattr(settings, "TRACE_SHOW_CANDIDATES", 5))
    return QADecision(
        decision=decision,
        qa_id=rec["id"] if decision != "none" else None,
        record=rec if decision != "none" else None,
        d1=d1,
        margin=None if margin is math.inf else margin,
        reason=reason,
        candidates=candidates[:top_k],
        verified_state=review_state,
        needs_confirm=bool(confirm_ready) and decision != "direct",
        direct_band=direct_band if (confirm_ready or decision == "direct" or reason == "direct_off") else None,
        qa_direct_basis="distance" if decision == "direct" and direct_mode == "distance" else None,
        slot_unknown=bool(slot_unknown and (confirm_ready or decision == "direct")),
        wide_direct_ok=wide_direct_ok,
        wide_block_reason=wide_block_reason,
        slot_soft=slot_soft,
    )


def second_step_allowed(first: QADecision, nq: NormalizedQuery, settings) -> bool:
    """5.8.1 п. 10.2: первый шаг дал none без вызова модели, standalone надёжен."""
    return (
        first.decision == "none"
        and not first.needs_confirm
        and first.reason in SECOND_STEP_REASONS
        and getattr(settings, "QA_DIRECT_MODE", "confirmed") == "confirmed"
        and getattr(nq, "rewrite_source", "raw") != "fallback"
        and not nq.needs_clarification
    )


def decide_by_items(
    nq: NormalizedQuery,
    enriched: list[dict],
    form_distance: dict[str, float],
    item_distance: dict[str, float],
    settings,
    out_units: list[str] | None = None,
) -> QADecision | None:
    """5.8.1 п. 10.3: решение для вызова модели по пункту ответа или None.

    enriched — копии записей со строками пунктов; в record решения они не попадают.
    """
    both = dict(form_distance)
    for qa_id, value in item_distance.items():
        both[qa_id] = min(value, both.get(qa_id, math.inf))
    decision = decide(nq, enriched, both, settings, out_units=out_units)
    if not decision.candidates or decision.verified_state != "verified":
        return None
    winner = decision.candidates[0]["qa_id"]
    by_item = item_distance.get(winner, math.inf) < form_distance.get(winner, math.inf)
    margin = math.inf if decision.margin is None else decision.margin
    if not by_item or decision.d1 > settings.QA_CONFIRM_BAND_MAX_DISTANCE or margin < settings.QA_MIN_MARGIN:
        return None
    decision.step = 2
    decision.decision = "none"
    decision.qa_id = None
    decision.record = None
    decision.reason = "confirm_pending"
    decision.needs_confirm = True
    decision.direct_band = None
    decision.qa_direct_basis = None
    decision.wide_direct_ok = False
    return decision


def _slot_extra(nq: NormalizedQuery, rec: dict) -> tuple[bool, bool]:
    """Пустое поле записи — неизвестно; другое заполненное значение — slot_extra."""
    entities = nq.entities
    unknown = False
    for slot in ("period", "node", "part", "operation", "maintenance_level"):
        value = getattr(entities, slot)
        if not value:
            continue
        recorded = rec.get(slot)
        if slot == "period":
            periods = recorded if isinstance(recorded, list) else ([recorded] if recorded else [])
            if not periods:
                unknown = True
            elif value not in periods:
                return True, unknown
        elif not recorded:
            unknown = True
        elif recorded != value:
            return True, unknown
    return False, unknown
