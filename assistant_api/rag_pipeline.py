"""TRAG RAG pipeline: нормализация, Q-A, cache_v2, retrieval, генерация и журнал."""

from __future__ import annotations

import hashlib
import json
import logging
import gzip
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from assistant_api.accounting import SpendAccounting
from assistant_api.assembly import SectionAssembler
from assistant_api.budget_alerts import BudgetAlerts
from assistant_api.cache import RAGCache
from assistant_api.context import RequestContext
from assistant_api.errors import TRAGError, unavailable_message
from assistant_api.disk_guard import DiskGuard
from assistant_api.index_manager import IndexManager
from assistant_api.index_registry import IndexRegistry
from assistant_api.indexing import kb_source_path
from assistant_api.external_docs import format_ref_notices, qa_record_notices
from assistant_api.kb import load_kb_text
from assistant_api.llm_client import LLMError, ProxyAPIClient, mask_sensitive
from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.normalization.topic_guard import extract_slots
from assistant_api.normalization.state import update_state
from assistant_api.process_lock import ProcessLock
from assistant_api.qa_layer.responder import format_direct, hybrid_numbers_ok
from assistant_api.references import extract_references, load_reference_catalog
from assistant_api.reference_prompt import ReferencePromptBuilder
from assistant_api.retrieval import HybridRetriever
from assistant_api.section_chunking import parse_canonical_sections
from assistant_api.qa_layer.runtime import QARuntime
from assistant_api.request_log import RequestLog
from assistant_api.settings import get_settings
from assistant_api.trace import Tracer


def _topic_guard_event(nq, settings) -> dict | None:
    if nq is None:
        return None
    original = getattr(nq, "input_fix", None)
    original_text = getattr(original, "text", None) or getattr(nq, "cleaned", "") or ""
    standalone = getattr(nq, "standalone", "") or ""
    return {
        "event": "topic_guard",
        "value": getattr(nq, "topic_guard", "none"),
        "reason": getattr(nq, "fallback_reason", None),
        "rewrite_source": getattr(nq, "rewrite_source", None),
        "original_slots": extract_slots(original_text, settings),
        "standalone_slots": extract_slots(standalone, settings),
    }

EXTENDED_PROMPT = Path(__file__).resolve().parent / "prompts" / "generate_extended_ru.txt"
logger = logging.getLogger(__name__)


class RAGPipeline:
    def __init__(
        self,
        collection_name: str = "rag_collection",
        cache_db_path: str = "rag_cache.db",
        data_file: str = "data/docs.txt",
        model: str = "openai/gpt-6-luna",
        settings=None,
        rebuild_kb: bool = False,
        rebuild_index: bool = False,
        llm_client: ProxyAPIClient | None = None,
    ):
        self.settings = settings or get_settings()
        from assistant_api.normalization.canonicalizer import require_morph

        require_morph()
        from assistant_api.qa_layer.confirm import require_confirm_prompt

        require_confirm_prompt(self.settings)
        if self.settings.source_of("RETRIEVER_TOP_K") != "default":
            logger.warning("RETRIEVER_TOP_K устарел; используется CONTEXT_UNITS_K")
        self.model = self.settings.LLM_MODEL or model
        self.settings.data_dir().mkdir(parents=True, exist_ok=True)
        self.disk_guard = DiskGuard(self.settings)
        self.disk_guard.check()
        self.request_log = RequestLog(self.settings) if self.settings.REQUEST_LOG_ENABLED else None
        self.startup_notifications: list[str] = []
        self._repair_pipeline_jsonl()
        self.index_registry = IndexRegistry(self.settings.resolve_path("INDEX_REGISTRY_DB"))
        if self.request_log:
            self.request_log.recover(self.index_registry)
        self.budget_alerts = BudgetAlerts(self.settings, self.request_log)
        self.accounting = SpendAccounting(
            self.settings,
            self.request_log,
            self.index_registry,
            on_spend_change=self.budget_alerts.on_spend,
            on_overrun=self.budget_alerts.on_overrun,
        )
        if llm_client is None:
            self.llm_client = ProxyAPIClient(
                self.settings,
                accounting=self.accounting,
            )
        else:
            self.llm_client = llm_client
            if hasattr(self.llm_client, "configure_accounting"):
                self.llm_client.configure_accounting(self.accounting)

        kb_text, kb_path, self.kb_version = load_kb_text(self.settings)
        self.kb_text = kb_text
        for name in ("QA_BASE_FILE", "MISSING_DOCS_FILE"):
            input_path = self.settings.resolve_path(name)
            digest = hashlib.sha256(input_path.read_bytes()).hexdigest() if input_path and input_path.exists() else None
            logger.info("Входной файл %s: path=%s sha256=%s", name, input_path, digest)
        self.index_manager = IndexManager(
            self.settings,
            self.llm_client,
            registry=self.index_registry,
        )
        logger.info("Проверка согласованной версии индекса...")
        if rebuild_index or rebuild_kb:
            with ProcessLock(self.settings.data_dir(), "rebuild", "trag.qa.lock"):
                self.vector_store = self.index_manager.rebuild(kb_text, kb_path, self.kb_version)
        else:
            self.vector_store = self.index_manager.open_ready(self.kb_version)
        self.index_version = self.vector_store.index_version
        self.startup_notifications.extend(getattr(self.index_manager, "startup_warnings", []))
        self.hybrid_retriever = None
        self.section_assembler = None
        self.reference_catalog = None
        self.extracted_references = []
        if self.settings.CHUNKER_VERSION == "2" and hasattr(self.vector_store, "collection"):
            self.hybrid_retriever = HybridRetriever.from_chroma(
                self.vector_store.collection,
                self.index_registry,
                self.index_version,
            )
            self.section_assembler = SectionAssembler(
                self.vector_store.collection,
                self.index_registry,
                self.index_version,
                self.kb_text,
                section_max_chars=self.settings.SECTION_MAX_CHARS,
                window_radius=self.settings.SECTION_WINDOW_RADIUS,
                min_unit_chars=self.settings.CONTEXT_MIN_UNIT_CHARS,
            )
            self.reference_catalog = load_reference_catalog(
                self.settings.resolve_path("MISSING_DOCS_FILE")
            )
            sections = parse_canonical_sections(
                self.kb_text,
                source_path=kb_source_path(kb_path),
                heading_max_chars=self.settings.HEADING_MAX_CHARS,
                section_context_prefix=self.settings.SECTION_CONTEXT_PREFIX.strip(),
            )
            self.extracted_references = extract_references(
                self.kb_text,
                sections,
                catalog=self.reference_catalog,
            )

        cache_dir = self.settings.resolve_path("CACHE_DIR")
        cache_path = cache_dir / f"{self.settings.CACHE_INDEX_PREFIX}{self.index_version}.db"
        self.cache = RAGCache(
            db_path=str(cache_path),
            embed_fn=self._cache_embedding,
            settings=self.settings,
            kb_version=self.kb_version,
            index_version=self.index_version,
            prompt_version=hashlib.sha256(EXTENDED_PROMPT.read_bytes()).hexdigest(),
        )
        self.memory = DialogMemory(self.settings)
        self._session_memory: dict[str, DialogMemory] = {}
        self._session_order: list[str] = []
        self.qa = QARuntime(self.settings, self.vector_store, self.kb_version)
        self.cache.qa_content_version = self.qa.qa_content_version
        self._log_overlap_status()
        self._request_counter = 0
        logger.info("TRAG Pipeline инициализирован")

    def _qa_base_sha256(self) -> str | None:
        return getattr(self.qa, "qa_base_sha256", None)

    def _log_overlap_status(self) -> None:
        from assistant_api.qa_layer.overlap import report_freshness

        manifest_path = self.settings.resolve_path("QA_MANIFEST_FILE")
        manifest = {}
        if manifest_path and manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        fresh, reason = report_freshness(self.settings, manifest)
        if fresh:
            logger.info(
                "qa_overlap_warnings unreviewed=%s near=%s wide=%s warn=%s",
                manifest.get("overlap_unreviewed_high"),
                manifest.get("overlap_switch_risk_near"),
                manifest.get("overlap_switch_risk_wide"),
                manifest.get("overlap_warn"),
            )
        else:
            logger.info("qa_overlap_missing %s", reason)

    def _memory_for(self, ctx: RequestContext) -> DialogMemory:
        if ctx.memory is not None:
            return ctx.memory
        session_id = ctx.session_id or ""
        memory = self._session_memory.get(session_id)
        if memory is None:
            memory = DialogMemory(self.settings)
            self._session_memory[session_id] = memory
            self._session_order.append(session_id)
            limit = max(1, int(getattr(self.settings, "SESSION_MEMORY_MAX", 1000)))
            while len(self._session_order) > limit:
                old = self._session_order.pop(0)
                dropped = self._session_memory.pop(old, None)
                if dropped is self.memory:
                    self.memory = DialogMemory(self.settings)
        elif session_id in self._session_order:
            self._session_order.remove(session_id)
            self._session_order.append(session_id)
        self.memory = memory
        return memory

    def _cache_embedding(self, text: str, request_uuid=None, origin="request"):
        return self.vector_store._create_embedding(
            text,
            kind="embed_cache",
            request_uuid=request_uuid,
            origin=origin,
        )

    def _create_prompt(self, query: str, context_docs: List[Dict[str, Any]]) -> str:
        context_parts = []
        for i, doc in enumerate(context_docs, 1):
            context_parts.append(f"Документ {i}:\n{doc['text']}\n")
        context = "\n".join(context_parts)
        return f"""Ты - полезный AI ассистент. Ответь на вопрос пользователя на основе предоставленного контекста.

Контекст:
{context}

Вопрос: {query}

Инструкции:
- Отвечай только на основе предоставленного контекста
- Если в контексте нет информации для ответа, скажи об этом
- Будь точным и кратким
- Отвечай на русском языке

Ответ:"""

    def _extended_prompt(self, raw, standalone, chunks, history, verified=None) -> str:
        tpl = EXTENDED_PROMPT.read_text(encoding="utf-8")
        verified_intro = verified_or = verified_rules = verified_block = ""
        if verified:
            rec = verified
            src = ", ".join(str(x) for x in rec.get("source") or [])
            is_draft = rec.get("_verified_state") == "draft"
            if is_draft:
                verified_intro = " и непроверенная справка на близкий вопрос"
                verified_or = " или непроверенной справки"
                verified_rules = (
                    "- Непроверенная справка не является подтверждённым ответом; сверяй её с фрагментами.\n"
                    "- При расхождении следуй фрагментам руководства.\n"
                )
                verified_block = (
                    f"Непроверенная справка ({rec.get('id')}): сверить с фрагментами руководства; "
                    f"при расхождении следовать фрагментам\n{rec.get('answer')}"
                )
            else:
                verified_intro = " и проверенный ответ на близкий вопрос"
                verified_or = " или проверенного ответа"
                verified_rules = (
                    "- Если проверенный ответ отвечает на вопрос — опирайся на него.\n"
                    "- Если вопрос отличается (другое условие, другое число), ответь по смыслу "
                    "проверенного ответа и фрагментов, явно указав норму из документа.\n"
                )
                verified_block = f"Проверенный ответ ({rec.get('id')}, пп. {src}): {rec.get('answer')}"
        history_block = f"История: {history}" if history else ""
        standalone_line = f"Уточнённый вопрос: {standalone}" if standalone and standalone != raw else ""
        return tpl.format(
            verified_intro=verified_intro,
            verified_or=verified_or,
            verified_rules=verified_rules,
            verified_block=verified_block,
            chunks=chunks,
            history_block=history_block,
            raw=raw,
            standalone_line=standalone_line,
        )

    def _generate_answer(
        self,
        prompt: str,
        context: RequestContext,
        messages: list | None = None,
        call_log: list | None = None,
    ) -> tuple[str, list]:
        msgs = messages or [
            {
                "role": "system",
                "content": "Ты - полезный AI ассистент, который отвечает на вопросы на основе предоставленного контекста.",
            },
            {"role": "user", "content": prompt},
        ]
        result = self.llm_client.chat(
            messages=msgs,
            kind="generate",
            request_uuid=context.request_uuid,
            origin=context.origin,
        )
        if call_log is not None:
            call_log.extend(result.attempts)
        return result.content.strip(), msgs

    def _context(
        self,
        context: RequestContext | None,
        source: str | None,
        session_id: str | None,
        user_id: str | None,
        username: str | None,
    ) -> RequestContext:
        if context is not None:
            if context.tracer is None:
                context.tracer = Tracer(self.settings)
            return context
        self._request_counter += 1
        selected_source = source or self.settings.APP_MODE
        return RequestContext(
            request_no=self._request_counter,
            session_id=session_id or f"{selected_source}:local",
            source=selected_source,
            user_id=user_id,
            username=username,
            tracer=Tracer(self.settings),
        )

    def query(
        self,
        user_query: str,
        use_cache: bool = True,
        *,
        context: RequestContext | None = None,
        source: str | None = None,
        session_id: str | None = None,
        user_id: str | None = None,
        username: str | None = None,
    ) -> Dict[str, Any]:
        ctx = self._context(context, source, session_id, user_id, username)
        return self._execute(ctx, user_query, lambda: self._query_impl(user_query, use_cache, ctx))

    def normalize_only(
        self,
        user_query: str,
        *,
        use_llm: bool,
        context: RequestContext | None = None,
        source: str | None = None,
        session_id: str | None = None,
    ) -> Dict[str, Any]:
        ctx = self._context(context, source, session_id, None, None)

        def operation():
            nq = normalize_query(
                user_query,
                self._memory_for(ctx),
                self.llm_client if use_llm else None,
                self.kb_version,
                self.settings,
                ctx.tracer,
                request_uuid=ctx.request_uuid,
                origin=ctx.origin,
            )
            return {
                "query": user_query,
                "answer": nq.clarification_question or "" if nq.needs_clarification else "",
                "status": "clarification" if nq.needs_clarification else "ok",
                "answer_source": "none",
                "normalized": nq,
                "clarification": nq.needs_clarification,
            }

        return self._execute(ctx, user_query, operation)

    def _execute(self, ctx: RequestContext, user_query: str, operation) -> dict[str, Any]:
        started = time.perf_counter()
        if self.disk_guard.critical:
            return self.disk_guard.refusal(user_query, ctx.request_uuid)
        if self.request_log:
            try:
                if ctx.request_log_id is None:
                    self.request_log.create_request(ctx, user_query)
            except Exception as exc:
                logger.exception("Не удалось создать обязательную строку запроса")
                result = self._error_result(
                    user_query,
                    ctx,
                    error_code="TRAG-401",
                    status="error",
                    error_type="RequestLogError",
                    error=exc,
                )
                return self._complete_without_journal(ctx, result, started)
        try:
            self.accounting.preflight(
                user_query,
                request_uuid=ctx.request_uuid,
                origin=ctx.origin,
            )
            result = operation()
        except LLMError as exc:
            result = self._error_result(
                user_query,
                ctx,
                error_code=exc.error_code,
                status=exc.status,
                error_type=exc.error_type,
                error=exc,
                payment_reason=exc.payment_reason,
            )
        except TRAGError as exc:
            result = self._error_result(
                user_query,
                ctx,
                error_code=exc.error_code,
                status=exc.status,
                error_type=type(exc).__name__,
                error=exc,
                payment_reason=exc.payment_reason,
            )
        except Exception as exc:
            logger.exception("Внутренняя ошибка запроса %s", ctx.request_uuid)
            result = self._error_result(
                user_query,
                ctx,
                error_code="TRAG-901",
                status="error",
                error_type=type(exc).__name__,
                error=exc,
            )

        result.setdefault("query", user_query)
        result.setdefault("status", self._success_status(result))
        result.setdefault("answer_source", self._answer_source(result))
        result.setdefault("request_uuid", ctx.request_uuid)
        result.setdefault("kb_version", self.kb_version)
        result.setdefault("index_version", self.index_version)
        result["total_ms"] = round((time.perf_counter() - started) * 1000, 3)
        try:
            result["trace"] = ctx.tracer.emit(ctx.request_uuid) if ctx.tracer else None
        except Exception:
            logger.exception("Не удалось сохранить trace %s", ctx.request_uuid)
            result["trace"] = None
        self._write_pipeline_log(ctx, result)
        if self.request_log and ctx.request_log_id is not None:
            try:
                self.request_log.finalize(ctx, result)
                result["request_log_finalized"] = True
            except Exception as first_error:
                logger.exception("Финализация запроса %s не удалась; повторяю один раз", ctx.request_uuid)
                try:
                    self.request_log.finalize(ctx, result)
                    result["request_log_finalized"] = True
                except Exception as finalize_error:
                    logger.exception("Повторная финализация запроса %s не удалась", ctx.request_uuid)
                    self.cache.discard_request(ctx.request_uuid)
                    try:
                        self.request_log.record_incident(
                            "finalize_failed",
                            ctx.request_uuid,
                            {
                                "error_type": type(finalize_error).__name__,
                                "first_error_type": type(first_error).__name__,
                            },
                        )
                    except Exception:
                        logger.exception("Не удалось записать incident для %s", ctx.request_uuid)
                    total_ms = result.get("total_ms")
                    trace = result.get("trace")
                    result = self._error_result(
                        user_query,
                        ctx,
                        error_code="TRAG-401",
                        status="error",
                        error_type=type(finalize_error).__name__,
                        error=finalize_error,
                    )
                    result.update({
                        "kb_version": self.kb_version,
                        "index_version": self.index_version,
                        "total_ms": total_ms,
                        "trace": trace,
                        "request_log_finalized": False,
                    })
        return result

    def _complete_without_journal(self, ctx, result, started):
        result["total_ms"] = round((time.perf_counter() - started) * 1000, 3)
        result["request_log_finalized"] = False
        self._write_pipeline_log(ctx, result)
        return result

    @staticmethod
    def _success_status(result) -> str:
        if result.get("clarification"):
            return "clarification"
        answer = result.get("answer", "").lower()
        if "нет информации" in answer or "документ отсутствует" in answer:
            return "no_context"
        return "ok"

    @staticmethod
    def _answer_source(result) -> str:
        if result.get("error_code"):
            return "none"
        if result.get("from_cache"):
            return "cache_semantic" if result.get("match_type") == "semantic" else "cache_exact"
        if result.get("qa_decision") == "direct":
            return "qa_direct"
        if result.get("qa_decision") == "hybrid":
            return "qa_hybrid"
        return "rag"

    @staticmethod
    def _error_result(user_query, ctx, *, error_code, status, error_type, error, payment_reason=None):
        return {
            "query": user_query,
            "answer": unavailable_message(error_code, ctx.request_uuid),
            "status": status,
            "answer_source": "none",
            "request_uuid": ctx.request_uuid,
            "error_code": error_code,
            "error_type": error_type,
            "error_message": str(error),
            "payment_reason": payment_reason,
            "clarification": False,
        }

    def _retrieve_context(self, search_text: str, ctx: RequestContext, tracer) -> dict[str, Any]:
        if self.hybrid_retriever is None:
            documents = self.vector_store.search(
                search_text,
                top_k=self.settings.RETRIEVER_TOP_K,
                request_uuid=ctx.request_uuid,
                origin=ctx.origin,
            )
            return {
                "chunks": "\n".join(document["text"] for document in documents),
                "context_docs": documents,
                "retrieved_docs": documents,
                "context_units": [],
                "selected_sections": [],
                "events": [],
                "reference_builder": None,
                "section_incomplete": False,
            }

        query_embedding = self.vector_store._create_embedding(
            search_text,
            kind="embed_retrieval",
            request_uuid=ctx.request_uuid,
            origin=ctx.origin,
        )
        ranking = self.hybrid_retriever.rank(
            search_text,
            query_embedding,
            semantic_k=self.settings.RETRIEVER_CANDIDATE_K,
            lexical_k=self.settings.RETRIEVER_LEXICAL_K,
            semantic_weight=self.settings.RETRIEVER_SEMANTIC_WEIGHT,
            lexical_weight=self.settings.RETRIEVER_LEXICAL_WEIGHT,
            context_units_k=self.settings.CONTEXT_UNITS_K,
            mmr_lambda=self.settings.RETRIEVER_MMR_LAMBDA,
        )
        builder = ReferencePromptBuilder(
            self.settings,
            self.index_registry,
            self.index_version,
            self.extracted_references,
            self.reference_catalog,
        )
        assembled = self.section_assembler.assemble_selected(
            ranking.sections,
            request_uuid=ctx.request_uuid,
            context_max_chars=self.settings.CONTEXT_MAX_CHARS,
            budget_extras=builder.budget_extras,
        )
        raw_results = list(assembled["results"])
        extra_events = []
        if self.settings.REF_EXPAND_ENABLED:
            selected_ids = {result.context_unit["section_id"] for result in raw_results if result.added}
            ref_count = 0
            remaining = self.settings.CONTEXT_MAX_CHARS - sum(result.budget_chars for result in raw_results if result.added)
            for parent in list(raw_results):
                if not parent.added:
                    continue
                parent_id = parent.context_unit["section_id"]
                section = self.section_assembler.sections[parent_id]
                refs = json.loads(section.get("refs_json") or "{}").get("refs_internal") or []
                for ref in refs:
                    target_id = ref.get("target_section_id")
                    if not target_id or target_id in selected_ids:
                        continue
                    if ref_count >= self.settings.REF_UNITS_K:
                        extra_events.append({
                            "event": "ref_unit_skipped",
                            "request_uuid": ctx.request_uuid,
                            "section_id": target_id,
                            "ref_from": parent_id,
                            "reason": "quota",
                            "budget_left": remaining,
                        })
                        continue
                    candidate = {
                        "section_id": target_id,
                        "section_score": parent.context_unit["section_score"],
                        "best_part_no": 1,
                        "pool_parts": [],
                    }
                    expanded = self.section_assembler.assemble(
                        candidate,
                        request_uuid=ctx.request_uuid,
                        unit_rank=sum(result.added for result in raw_results) + 1,
                        budget_left=remaining,
                        pool_parts=[],
                        via_ref=True,
                        ref_from=parent_id,
                        budget_extras=builder.budget_extras,
                    )
                    raw_results.append(expanded)
                    extra_events.extend(expanded.events)
                    if expanded.added:
                        selected_ids.add(target_id)
                        ref_count += 1
                        remaining -= expanded.budget_chars
        results = [builder.finalize(result) for result in raw_results]
        context_units = [result.context_unit for result in results if result.added]
        context_docs = [document for result in results for document in result.context_docs]
        retrieved_by_id: dict[str, dict] = {}
        for part in ranking.pool:
            retrieved_by_id[part["chunk_id"]] = {
                **part,
                "rank": part.get("pool_rank"),
                "in_pool": True,
                "used_in_prompt": False,
            }
        for document in context_docs:
            current = retrieved_by_id.get(document["chunk_id"], {})
            retrieved_by_id[document["chunk_id"]] = {**current, **document, "used_in_prompt": True}
        retrieved_docs = list(retrieved_by_id.values())
        events = list(assembled["events"]) + extra_events
        has_incomplete = False
        for event in events:
            if event.get("event") == "section_incomplete":
                has_incomplete = True
                alert = self.index_registry.record_alert(self.index_version, "section_incomplete")
                notifier = getattr(self, "index_alert_notifier", None)
                if notifier and alert.get("notified_ts_utc") is None:
                    notifier(
                        f"Повреждение индекса {self.index_version}: раздел {event.get('section_id')}, "
                        f"проверка {event.get('check_failed')}; событий: {alert['events_count']}."
                    )
                    self.index_registry.mark_alert_notified(self.index_version, "section_incomplete")
                if self.request_log:
                    self.request_log.record_incident(
                        "index_alert",
                        ctx.request_uuid,
                        {
                            "index_version": self.index_version,
                            "section_id": event.get("section_id"),
                            "check_failed": event.get("check_failed"),
                        },
                    )
        return {
            "chunks": builder.context(results),
            "context_docs": context_docs,
            "retrieved_docs": retrieved_docs,
            "context_units": context_units,
            "selected_sections": list(ranking.sections),
            "context_units_count": len(context_units),
            "context_chars": sum(len(result.block) for result in results if result.added)
            + max(0, 2 * (len(context_units) - 1)),
            "events": events,
            "reference_builder": builder,
            "section_incomplete": has_incomplete,
        }

    def _query_impl(self, user_query: str, use_cache: bool, ctx: RequestContext) -> Dict[str, Any]:
        tracer = ctx.tracer
        memory = self._memory_for(ctx)
        llm_attempts = []
        nq = normalize_query(
            user_query,
            memory,
            self.llm_client,
            self.kb_version,
            self.settings,
            tracer,
            request_uuid=ctx.request_uuid,
            origin=ctx.origin,
        )
        note = ""
        if nq.input_fix.action == "answer_with_note":
            note = f"Вопрос распознан как: «{nq.input_fix.text}»\n"
        if nq.needs_clarification:
            answer = nq.clarification_question or "Уточните вопрос."
            memory.add_user(nq.input_fix.text, raw=nq.raw)
            memory.add_assistant(answer)
            memory.last_normalized = nq
            return {
                "query": user_query,
                "answer": note + answer,
                "from_cache": False,
                "normalized": nq,
                "clarification": True,
                "answer_source": "none",
            }

        qa_dec = None
        if self.settings.QA_LAYER_ENABLED and self.settings.QA_MODE != "off":
            qa_dec = self.qa.lookup(
                nq,
                request_uuid=ctx.request_uuid,
                origin=ctx.origin,
                llm_client=self.llm_client,
            )
            tracer.add(7, "qa_layer", f"decision={qa_dec.decision} {qa_dec.qa_id} {qa_dec.reason}")
        else:
            tracer.add(7, "qa_layer", "пропущен", skipped=True)

        shadow = self.settings.QA_MODE == "shadow"
        if qa_dec and qa_dec.decision == "direct" and not shadow:
            ref_notices = qa_record_notices(qa_dec.record, self.settings)
            answer = format_direct(qa_dec, ref_notices=ref_notices)
            self._finish(nq, answer, ctx, cache=False, tracer=tracer)
            return {
                "query": user_query,
                "answer": note + answer,
                "from_cache": False,
                "qa_decision": qa_dec.decision,
                "qa_id": qa_dec.qa_id,
                "qa_candidates": qa_dec.candidates,
                "qa_direct_basis": qa_dec.qa_direct_basis,
                "direct_band": qa_dec.direct_band,
                "slot_unknown": bool(getattr(qa_dec, "slot_unknown", False)),
                "qa_base_sha256": self._qa_base_sha256(),
                "qa_reason": qa_dec.reason,
                "ref_notices": [notice.as_dict() for notice in ref_notices],
                "normalized": nq,
                "model": self.model,
                "mode": "API",
            }

        flags_on = self.settings.NORMALIZATION_ENABLED or self.settings.INPUT_FIX_ENABLED or self.settings.QA_LAYER_ENABLED
        search_text = nq.standalone if flags_on and self.settings.NORMALIZATION_ENABLED else nq.raw
        if not self.settings.NORMALIZATION_ENABLED and self.settings.INPUT_FIX_ENABLED:
            search_text = nq.input_fix.text

        cached = None
        cache_qa_decision = qa_dec.decision if qa_dec and not shadow else "none"
        cache_qa_id = qa_dec.qa_id if qa_dec and qa_dec.decision == "hybrid" and not shadow else None
        if use_cache:
            cached = self.cache.get(
                nq.raw,
                cache_key=nq.cache_key,
                standalone=nq.standalone,
                canonical=nq.canonical,
                slots={
                    "intent": nq.intent,
                    "node": nq.entities.node,
                    "maintenance_level": nq.entities.maintenance_level,
                },
                request_uuid=ctx.request_uuid,
                origin=ctx.origin,
                qa_decision=cache_qa_decision,
                qa_id=cache_qa_id,
            )
        if cached:
            tracer.add(8, "cache", f"hit {cached.get('match_type')}")
            self._finish(nq, cached["answer"], ctx, cache=False, tracer=tracer)
            return {
                "query": user_query,
                "matched_query": cached.get("query"),
                "answer": note + cached["answer"],
                "from_cache": True,
                "match_type": cached.get("match_type"),
                "similarity": cached.get("similarity"),
                "cache_ref_request_uuid": cached.get("cache_ref_request_uuid"),
                "normalized": nq,
                "qa_decision": cache_qa_decision,
                "qa_id": cache_qa_id,
                "ref_notices": cached.get("ref_notices") or [],
                "qa_candidates": (qa_dec.candidates if qa_dec else []),
            }
        tracer.add(8, "cache", "miss")

        retrieval = self._retrieve_context(search_text, ctx, tracer)
        context_docs = retrieval["context_docs"]
        chunks = retrieval["chunks"]
        tracer.add(9, "retrieval", f"k={len(retrieval['context_units'])}")
        for event in retrieval["events"]:
            tracer.add(9, "retrieval_event", json.dumps(event, ensure_ascii=False, default=str))
        hist = ""
        if flags_on and self.settings.NORMALIZATION_ENABLED:
            hist = " | ".join(f"{t['role']}: {t['content']}" for t in memory.history_for_llm())

        verified_rec = None
        if qa_dec and qa_dec.decision == "hybrid" and not shadow:
            verified_rec = dict(qa_dec.record or {})
            verified_rec["id"] = qa_dec.qa_id

        prompt = (
            self._extended_prompt(nq.raw, nq.standalone, chunks, hist, verified_rec)
            if flags_on else self._create_prompt(nq.raw, context_docs)
        )
        answer, msgs = self._generate_answer(prompt, ctx, call_log=llm_attempts)
        tracer.add(10, "LLM request", f"model={self.model}", messages=msgs)

        draft_hybrid = bool(verified_rec) and verified_rec.get("_verified_state") == "draft"
        if verified_rec and self.settings.QA_HYBRID_NUMBER_CHECK and not hybrid_numbers_ok(
            answer,
            "" if draft_hybrid else verified_rec.get("answer", ""),
            chunks,
            "" if draft_hybrid else nq.raw + nq.standalone,
        ):
            prompt2 = self._extended_prompt(nq.raw, nq.standalone, chunks, hist, None)
            answer, msgs = self._generate_answer(prompt2, ctx, call_log=llm_attempts)
            tracer.add(10, "LLM request", "hybrid_number_mismatch retry", messages=msgs)

        reference_builder = retrieval["reference_builder"]
        reference_result = reference_builder.process_answer(answer) if reference_builder else None
        if reference_result:
            answer = reference_result.answer
        ref_notices = list(reference_result.notices) if reference_result else []
        seen_notice_ids = {notice.notice_identity for notice in ref_notices}
        for notice in qa_record_notices(verified_rec, self.settings) if verified_rec else []:
            if notice.notice_identity not in seen_notice_ids and len(ref_notices) < self.settings.REF_NOTICE_MAX:
                ref_notices.append(notice)
                seen_notice_ids.add(notice.notice_identity)
        if ref_notices:
            answer = answer.rstrip() + "\n\n" + format_ref_notices(ref_notices)
        ref_marker_invalid = reference_result.ref_marker_invalid if reference_result else []
        store = not retrieval["section_incomplete"]
        store_key = nq.cache_key
        if nq.rewrite_source == "fallback" and nq.depends_on_history and not self.settings.CACHE_STORE_FALLBACK:
            store_key = None
        if "нет информации" in answer.lower() or "документ отсутствует" in answer.lower():
            store = False
        self._finish(
            nq,
            answer,
            ctx,
            cache=store and use_cache,
            tracer=tracer,
            context_docs=context_docs,
            cache_key=store_key,
            cost_accounted=self.request_log is not None,
            qa_decision=cache_qa_decision,
            qa_id=cache_qa_id,
            ref_notices=[notice.as_dict() for notice in ref_notices],
        )
        return {
            "query": user_query,
            "answer": note + answer,
            "from_cache": False,
            "context_docs": context_docs,
            "retrieved_docs": retrieval["retrieved_docs"],
            "context_units": retrieval["context_units"],
            "context_units_count": retrieval.get("context_units_count", len(retrieval["context_units"])),
            "context_chars": retrieval.get("context_chars", len(chunks)),
            "retrieval_events": retrieval["events"],
            "section_incomplete": retrieval["section_incomplete"],
            "model": self.model,
            "mode": "API",
            "normalized": nq,
            "qa_decision": qa_dec.decision if qa_dec else None,
            "qa_id": qa_dec.qa_id if qa_dec else None,
            "qa_candidates": qa_dec.candidates if qa_dec else [],
            "qa_direct_basis": getattr(qa_dec, "qa_direct_basis", None) if qa_dec else None,
            "direct_band": getattr(qa_dec, "direct_band", None) if qa_dec else None,
            "slot_unknown": bool(getattr(qa_dec, "slot_unknown", False)) if qa_dec else False,
            "qa_base_sha256": self._qa_base_sha256(),
            "qa_reason": getattr(qa_dec, "reason", None) if qa_dec else None,
            "qa_step": getattr(qa_dec, "step", None) if qa_dec else None,
            "ref_notices": [notice.as_dict() for notice in ref_notices],
            "ref_marker_invalid": ref_marker_invalid,
            "retriever_query": search_text,
            "llm_attempts": llm_attempts,
            "finish_reason": llm_attempts[-1].finish_reason if llm_attempts else None,
        }

    def _finish(
        self,
        nq,
        answer,
        ctx: RequestContext,
        cache=True,
        tracer=None,
        context_docs=None,
        cache_key=...,
        cost_accounted=True,
        qa_decision="none",
        qa_id=None,
        ref_notices=None,
    ):
        memory = self._memory_for(ctx)
        if nq.clarification_kind != "input_fix":
            memory.add_user(nq.input_fix.text, raw=nq.raw)
            memory.add_assistant(answer)
            memory.state = update_state(memory.state, nq.entities, nq.topic_switch, ctx.request_no)
        memory.last_normalized = nq
        if cache:
            self.cache.set(
                nq.raw,
                answer,
                [d["text"] for d in (context_docs or [])],
                standalone=nq.standalone,
                canonical=nq.canonical,
                intent=nq.intent,
                node=nq.entities.node,
                maintenance_level=nq.entities.maintenance_level,
                cache_key=nq.cache_key if cache_key is ... else cache_key,
                answer_source="qa_hybrid" if qa_decision == "hybrid" else "rag",
                cost_accounted=cost_accounted,
                cache_ref_request_uuid=ctx.request_uuid,
                request_uuid=ctx.request_uuid,
                origin=ctx.origin,
                qa_decision=qa_decision,
                qa_id=qa_id,
                ref_notices=ref_notices,
            )
        if tracer:
            tracer.add(11, "answer", answer[:120])

    def _repair_pipeline_jsonl(self) -> None:
        path = self.settings.resolve_path("PIPELINE_LOG_FILE")
        if not path or not path.exists() or path.stat().st_size == 0:
            return
        raw = path.read_bytes()
        if raw.endswith(b"\n"):
            return
        tail_offset = raw.rfind(b"\n") + 1
        tail = raw[tail_offset:]
        try:
            parsed = json.loads(tail.decode("utf-8"))
            complete_object = isinstance(parsed, dict)
        except (UnicodeDecodeError, json.JSONDecodeError):
            complete_object = False
        with path.open("ab") as handle:
            handle.write(b"\n")
        if complete_object:
            logger.warning("pipeline.jsonl завершался полной строкой без перевода строки; добавлен \\n")
            return
        damage_key = hashlib.sha256(tail).hexdigest()
        details = {
            "damage_key": damage_key,
            "file": path.name,
            "offset": tail_offset,
            "length": len(tail),
        }
        if self.request_log:
            self.request_log.record_incident("jsonl_damaged", None, details)
        message = f"Повреждён хвост pipeline.jsonl; damage_key={damage_key}, offset={tail_offset}."
        self.startup_notifications.append(message)
        logger.warning("%s", message)

    def _rotate_pipeline_log(self, path: Path, ctx: RequestContext) -> None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        rotated = path.with_name(f"{path.stem}-{timestamp}-{ctx.request_uuid[:8]}.jsonl.gz")
        with path.open("rb") as source, gzip.open(rotated, "wb") as target:
            shutil.copyfileobj(source, target)
        path.unlink()

    def _write_pipeline_log(self, ctx: RequestContext, result: dict) -> None:
        path = self.settings.resolve_path("PIPELINE_LOG_FILE")
        if not path:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            nq = result.get("normalized")
            rec = {
                "request_uuid": ctx.request_uuid,
                "request_no": ctx.request_no,
                "raw": result.get("query"),
                "standalone": getattr(nq, "standalone", None),
                "canonical": getattr(nq, "canonical", None),
                "intent": getattr(nq, "intent", None),
                "status": result.get("status"),
                "error_code": result.get("error_code"),
                "kb_version": self.kb_version,
                "index_version": self.index_version,
                "retrieval_events": result.get("retrieval_events") or [],
                "ref_marker_invalid": result.get("ref_marker_invalid") or [],
                "section_incomplete": bool(result.get("section_incomplete")),
                "ts": datetime.now(timezone.utc).isoformat(),
                "topic_guard": _topic_guard_event(nq, self.settings),
            }
            payload = json.dumps(rec, ensure_ascii=False)
            secrets = [
                value for name, value in self.settings.values.items()
                if name.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSWORD"))
            ]
            masked = mask_sensitive(payload, secrets, limit=None)
            if (
                path.exists()
                and path.stat().st_size > 0
                and path.stat().st_size + len((masked + "\n").encode("utf-8")) > self.settings.PIPELINE_LOG_MAX_BYTES
            ):
                self._rotate_pipeline_log(path, ctx)
            with path.open("a", encoding="utf-8") as file:
                file.write(masked + "\n")
        except Exception:
            logger.exception("Не удалось записать pipeline.jsonl для %s", ctx.request_uuid)

    def finalize_external_result(self, ctx: RequestContext, result: dict) -> dict:
        """Журналирует отказ до конвейера (квота/диск), не выполняя платных вызовов."""
        result.setdefault("request_uuid", ctx.request_uuid)
        result.setdefault("kb_version", self.kb_version)
        result.setdefault("index_version", self.index_version)
        if ctx.tracer is None:
            ctx.tracer = Tracer(self.settings)
        try:
            result["trace"] = ctx.tracer.emit(ctx.request_uuid)
        except Exception:
            logger.exception("Trace внешнего отказа %s не удался", ctx.request_uuid)
            result["trace"] = None
        self._write_pipeline_log(ctx, result)
        if self.request_log and ctx.request_log_id is not None:
            self.request_log.finalize(ctx, result)
        return result

    def get_stats(self) -> Dict[str, Any]:
        return {
            "vector_store": self.vector_store.get_collection_stats(),
            "cache": self.cache.get_stats(),
            "model": self.model,
            "mode": "API",
            "kb_version": self.kb_version,
            "index_version": self.index_version,
        }
