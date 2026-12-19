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
from assistant_api.budget_alerts import BudgetAlerts
from assistant_api.cache import RAGCache
from assistant_api.context import RequestContext
from assistant_api.errors import TRAGError, unavailable_message
from assistant_api.disk_guard import DiskGuard
from assistant_api.index_manager import IndexManager
from assistant_api.index_registry import IndexRegistry
from assistant_api.kb import load_kb_text
from assistant_api.llm_client import LLMError, ProxyAPIClient, mask_sensitive
from assistant_api.normalization.history import DialogMemory
from assistant_api.normalization.pipeline import normalize_query
from assistant_api.normalization.state import update_state
from assistant_api.qa_layer.responder import format_direct, hybrid_numbers_ok
from assistant_api.qa_layer.runtime import QARuntime
from assistant_api.request_log import RequestLog
from assistant_api.settings import get_settings
from assistant_api.trace import Tracer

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
        self.model = self.settings.LLM_MODEL or model
        self.settings.data_dir().mkdir(parents=True, exist_ok=True)
        self.disk_guard = DiskGuard(self.settings)
        self.disk_guard.check()
        self.request_log = RequestLog(self.settings) if self.settings.REQUEST_LOG_ENABLED else None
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
        self.index_manager = IndexManager(
            self.settings,
            self.llm_client,
            registry=self.index_registry,
        )
        logger.info("Проверка согласованной версии индекса...")
        if rebuild_index or rebuild_kb:
            self.vector_store = self.index_manager.rebuild(kb_text, kb_path, self.kb_version)
        else:
            self.vector_store = self.index_manager.open_ready(self.kb_version)
        self.index_version = self.vector_store.index_version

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
        self.qa = QARuntime(self.settings, self.vector_store, self.kb_version)
        self._request_counter = 0
        logger.info("TRAG Pipeline инициализирован")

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
            verified_intro = " и проверенный ответ на близкий вопрос"
            verified_or = " или проверенного ответа"
            verified_rules = (
                "- Если проверенный ответ отвечает на вопрос — опирайся на него.\n"
                "- Если вопрос отличается (другое условие, другое число), ответь по смыслу "
                "проверенного ответа и фрагментов, явно указав норму из документа.\n"
            )
            rec = verified
            src = ", ".join(str(x) for x in rec.get("source") or [])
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
                ctx.memory or self.memory,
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
            except Exception:
                # После успешных вызовов ответ разрешено отдать; строка остаётся in_progress.
                logger.exception("Финализация запроса %s не удалась", ctx.request_uuid)
                result["request_log_finalized"] = False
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

    def _query_impl(self, user_query: str, use_cache: bool, ctx: RequestContext) -> Dict[str, Any]:
        tracer = ctx.tracer
        memory = ctx.memory or self.memory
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
            )
            tracer.add(7, "qa_layer", f"decision={qa_dec.decision} {qa_dec.qa_id} {qa_dec.reason}")
        else:
            tracer.add(7, "qa_layer", "пропущен", skipped=True)

        shadow = self.settings.QA_MODE == "shadow"
        if qa_dec and qa_dec.decision == "direct" and not shadow:
            answer = format_direct(qa_dec)
            self._finish(nq, answer, ctx, cache=False, tracer=tracer)
            return {
                "query": user_query,
                "answer": note + answer,
                "from_cache": False,
                "qa_decision": qa_dec.decision,
                "qa_id": qa_dec.qa_id,
                "qa_candidates": qa_dec.candidates,
                "normalized": nq,
                "model": self.model,
                "mode": "API",
            }

        flags_on = self.settings.NORMALIZATION_ENABLED or self.settings.INPUT_FIX_ENABLED or self.settings.QA_LAYER_ENABLED
        search_text = nq.standalone if flags_on and self.settings.NORMALIZATION_ENABLED else nq.raw
        if not self.settings.NORMALIZATION_ENABLED and self.settings.INPUT_FIX_ENABLED:
            search_text = nq.input_fix.text

        cached = None
        if use_cache and not (qa_dec and qa_dec.decision in ("direct", "hybrid") and not shadow):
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
                "qa_candidates": (qa_dec.candidates if qa_dec else []),
            }
        tracer.add(8, "cache", "miss")

        context_docs = self.vector_store.search(
            search_text,
            top_k=self.settings.RETRIEVER_TOP_K,
            request_uuid=ctx.request_uuid,
            origin=ctx.origin,
        )
        tracer.add(9, "retrieval", f"k={len(context_docs)}")
        chunks = "\n".join(d["text"] for d in context_docs)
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

        if verified_rec and self.settings.QA_HYBRID_NUMBER_CHECK and not hybrid_numbers_ok(
            answer, verified_rec.get("answer", ""), chunks, nq.raw + nq.standalone
        ):
            prompt2 = self._extended_prompt(nq.raw, nq.standalone, chunks, hist, None)
            answer, msgs = self._generate_answer(prompt2, ctx, call_log=llm_attempts)
            tracer.add(10, "LLM request", "hybrid_number_mismatch retry", messages=msgs)

        store = not (qa_dec and qa_dec.decision in ("direct", "hybrid") and not shadow)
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
        )
        return {
            "query": user_query,
            "answer": note + answer,
            "from_cache": False,
            "context_docs": context_docs,
            "model": self.model,
            "mode": "API",
            "normalized": nq,
            "qa_decision": qa_dec.decision if qa_dec else None,
            "qa_id": qa_dec.qa_id if qa_dec else None,
            "qa_candidates": qa_dec.candidates if qa_dec else [],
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
    ):
        memory = ctx.memory or self.memory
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
                answer_source="rag",
                cost_accounted=cost_accounted,
                cache_ref_request_uuid=ctx.request_uuid,
                request_uuid=ctx.request_uuid,
                origin=ctx.origin,
            )
        if tracer:
            tracer.add(11, "answer", answer[:120])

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
                "ts": datetime.now(timezone.utc).isoformat(),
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
