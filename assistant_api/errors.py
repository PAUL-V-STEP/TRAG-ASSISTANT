"""Ошибки службы с публичными кодами TRAG, без технических деталей для пользователя."""

from __future__ import annotations


class TRAGError(RuntimeError):
    status = "error"
    error_code = "TRAG-901"
    payment_reason = None

    def __init__(self, message: str = "", *, request_uuid: str | None = None) -> None:
        super().__init__(message)
        self.request_uuid = request_uuid


class BudgetLimitError(TRAGError):
    status = "budget_limit"

    def __init__(self, period: str, message: str = "", **kwargs) -> None:
        super().__init__(message or f"Исчерпан лимит: {period}", **kwargs)
        self.period = period
        self.error_code = "TRAG-101" if period == "day" else "TRAG-102"


class PaidCallsBlockedError(TRAGError):
    def __init__(
        self,
        *,
        status: str,
        error_code: str,
        payment_reason: str | None = None,
        message: str = "",
        request_uuid: str | None = None,
    ) -> None:
        super().__init__(message, request_uuid=request_uuid)
        self.status = status
        self.error_code = error_code
        self.payment_reason = payment_reason


class AccountingUnavailableError(TRAGError):
    error_code = "TRAG-401"


class EvaluationIncompleteError(TRAGError):
    pass


def unavailable_message(error_code: str, request_uuid: str) -> str:
    return (
        "Сервис временно недоступен. "
        f"Код ошибки: {error_code}. Номер обращения: {request_uuid[:8]}."
    )
