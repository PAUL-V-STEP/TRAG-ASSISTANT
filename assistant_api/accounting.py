"""Связь единого LLM-клиента с резервом, деталью и settlement."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable

from assistant_api.errors import (
    AccountingUnavailableError,
    PaidCallsBlockedError,
)
from assistant_api.llm_client import LLMAttempt, classify_payment_reason
from assistant_api.pricing import PriceBook

logger = logging.getLogger(__name__)


@dataclass
class Reservation:
    ledger_id: int | None
    reserved_rub: float
    origin: str
    request_uuid: str | None
    index_version: str | None


class SpendAccounting:
    def __init__(
        self,
        settings,
        request_log,
        index_registry=None,
        *,
        price_book: PriceBook | None = None,
        on_overrun: Callable[[LLMAttempt, float], None] | None = None,
        on_spend_change: Callable[[], None] | None = None,
    ) -> None:
        self.settings = settings
        self.request_log = request_log
        self.index_registry = index_registry
        self.prices = price_book or PriceBook()
        self.on_overrun = on_overrun
        self.on_spend_change = on_spend_change
        self.failed = False
        self._memory_block: dict[str, Any] | None = None

    def before_call(
        self,
        *,
        kind: str,
        model: str,
        payload: dict,
        request_uuid: str | None,
        origin: str,
        index_version: str | None,
    ) -> Reservation:
        if self.failed:
            raise AccountingUnavailableError(
                "Расходный учёт недоступен после ошибки записи",
                request_uuid=request_uuid,
            )
        if self.request_log is None and self._memory_block:
            block = self._memory_block
            raise PaidCallsBlockedError(
                status=block["status"],
                error_code=block["error_code"],
                payment_reason=block.get("payment_reason"),
                request_uuid=request_uuid,
            )
        reserved = self.prices.reserve(
            kind=kind,
            model=model,
            payload=payload,
            safety_factor=self.settings.PRICE_SAFETY_FACTOR,
        )
        if self.request_log is None:
            return Reservation(None, reserved, origin, request_uuid, index_version)
        try:
            ledger_id = self.request_log.reserve(
                origin=origin,
                request_uuid=request_uuid,
                index_version=index_version,
                kind=kind,
                model=model,
                reserved_rub=reserved,
            )
        except Exception:
            # Ошибка доступности БД не должна превращаться в разрешение вызова.
            raise
        return Reservation(ledger_id, reserved, origin, request_uuid, index_version)

    def preflight(self, query: str, *, request_uuid: str, origin: str) -> None:
        """До Q-A/cache проверяет запрет и самый маленький вероятный платный вызов."""
        if self.failed:
            raise AccountingUnavailableError("Расходный учёт недоступен", request_uuid=request_uuid)
        if self.request_log is None and self._memory_block:
            block = self._memory_block
            raise PaidCallsBlockedError(
                status=block["status"], error_code=block["error_code"],
                payment_reason=block.get("payment_reason"), request_uuid=request_uuid,
            )
        chat_reserve = self.prices.reserve(
            kind="normalize",
            model=self.settings.NORMALIZER_MODEL,
            payload={
                "messages": [{"role": "user", "content": query}],
                "max_completion_tokens": self.settings.NORMALIZER_MAX_TOKENS,
            },
            safety_factor=self.settings.PRICE_SAFETY_FACTOR,
        )
        embed_reserve = self.prices.reserve(
            kind="embed_retrieval",
            model=self.settings.EMBEDDING_MODEL,
            payload={"input": [query]},
            safety_factor=self.settings.PRICE_SAFETY_FACTOR,
        )
        if self.request_log is not None:
            self.request_log.assert_available(
                origin=origin,
                request_uuid=request_uuid,
                reserved_rub=min(chat_reserve, embed_reserve),
            )

    def after_call(self, attempt: LLMAttempt, reservation: Reservation | None) -> None:
        if reservation is None:
            return
        attempt.ledger_id = reservation.ledger_id
        attempt.reserved_rub = reservation.reserved_rub
        if reservation.ledger_id is None:
            attempt.budget_amount_rub = attempt.cost_rub
            self._set_memory_block(attempt)
            return
        try:
            if reservation.origin == "index":
                if self.index_registry is None:
                    raise AccountingUnavailableError("Реестр индексации недоступен")
                detail_id = self.index_registry.record_call(
                    reservation.index_version,
                    attempt,
                )
            else:
                detail_id = self.request_log.record_request_attempt(attempt)
            attempt.budget_amount_rub = self.request_log.settle(
                attempt,
                detail_id=detail_id,
            )
        except Exception as exc:
            self.failed = True
            raise AccountingUnavailableError(
                f"Не удалось сохранить деталь или settlement: {exc}",
                request_uuid=attempt.request_uuid,
            ) from exc
        if self.on_spend_change:
            try:
                self.on_spend_change()
            except Exception:
                logger.exception("Ошибка уведомления об изменении расхода")
        if attempt.cost_rub is not None and attempt.cost_rub > reservation.reserved_rub:
            logger.warning(
                "Фактическая стоимость %.4f превысила резерв %.4f, ledger=%s",
                attempt.cost_rub,
                reservation.reserved_rub,
                reservation.ledger_id,
            )
            if self.on_overrun:
                self.on_overrun(attempt, reservation.reserved_rub)

    def _set_memory_block(self, attempt: LLMAttempt) -> None:
        if attempt.http_status == 402:
            reason = classify_payment_reason(attempt.error_message)
            self._memory_block = {
                "status": "payment_required",
                "error_code": {"insufficient_funds": "TRAG-201", "key_budget": "TRAG-202"}.get(reason, "TRAG-203"),
                "payment_reason": reason,
            }
        elif attempt.http_status in {401, 403}:
            self._memory_block = {
                "status": "provider_unavailable",
                "error_code": "TRAG-303",
                "payment_reason": None,
            }
