"""Единый клиент ProxyAPI для всех платных вызовов рабочего конвейера."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable, Iterable, Sequence

import tiktoken
from openai import OpenAI

from assistant_api.settings import SECRET_SUFFIXES, ConfigError, Settings, get_settings
from assistant_api.errors import AccountingUnavailableError, TRAGError
from assistant_api.pricing import PriceBook

logger = logging.getLogger(__name__)

PROXYAPI_BASE_URL = "https://api.proxyapi.ru/v1"
EMBED_BATCH_TOKEN_LIMIT = 50_000


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _number(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _money(value: Any) -> float | None:
    if value is None:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not result.is_finite() or result < 0:
        return None
    return float(result.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def mask_sensitive(text: Any, secrets: Iterable[Any] = (), *, limit: int | None = 500) -> str:
    """Маскирует секреты и похожие на ключи строки перед записью в журнал."""
    result = str(text or "")
    for secret in secrets:
        value = str(secret or "")
        if value:
            result = result.replace(value, "***")
    result = re.sub(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+", r"\1***", result)
    result = re.sub(r"\bsk-[A-Za-z0-9._-]{4,}", "sk-***", result)
    return result[:limit] if limit is not None else result


def classify_payment_reason(message: Any) -> str:
    text = str(message or "").lower()
    insufficient = (
        "insufficient funds",
        "insufficient balance",
        "недостаточно средств",
        "недостаточный баланс",
        "не хватает средств",
    )
    key_budget = (
        "key budget",
        "budget limit",
        "бюджет ключа",
        "лимит бюджета ключа",
        "превышен бюджет ключа",
    )
    if any(marker in text for marker in insufficient):
        return "insufficient_funds"
    if any(marker in text for marker in key_budget):
        return "key_budget"
    return "unknown"


@dataclass
class LLMAttempt:
    kind: str
    attempt_no: int
    model: str
    latency_ms: float
    ts_utc: str = field(default_factory=_utc_now)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    embedding_tokens: int | None = None
    total_tokens: int | None = None
    reasoning_effort: str | None = None
    reasoning_tokens: int | None = None
    cost_rub: float | None = None
    cost_source: str = "unknown"
    budget_amount_rub: float | None = None
    http_status: int | None = None
    error_type: str | None = None
    error_message: str | None = None
    finish_reason: str | None = None
    request_uuid: str | None = None
    origin: str = "request"
    index_version: str | None = None
    ledger_id: int | None = None
    reserved_rub: float | None = None
    payment_reason: str | None = None


@dataclass
class LLMResult:
    response: Any
    attempts: list[LLMAttempt]

    @property
    def content(self) -> str:
        choices = _get(self.response, "choices", []) or []
        if not choices:
            return ""
        message = _get(choices[0], "message")
        return _get(message, "content", "") or ""

    @property
    def finish_reason(self) -> str | None:
        choices = _get(self.response, "choices", []) or []
        return _get(choices[0], "finish_reason") if choices else None


@dataclass
class EmbeddingBatchResult:
    vectors: list[list[float]]
    attempts: list[LLMAttempt]
    responses: list[Any]


class LLMError(RuntimeError):
    """Типизированная ошибка ProxyAPI с историей всех выполненных попыток."""

    def __init__(
        self,
        message: str,
        *,
        kind: str,
        model: str,
        attempts: list[LLMAttempt],
        http_status: int | None = None,
        error_type: str | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.model = model
        self.attempts = attempts
        self.http_status = http_status
        self.error_type = error_type or "LLMError"
        self.payment_reason = (
            classify_payment_reason(message) if http_status == 402 else None
        )

    @property
    def status(self) -> str:
        if self.http_status == 402:
            return "payment_required"
        if self.http_status == 429:
            return "provider_429"
        if self.http_status in {401, 403} or self.error_code == "TRAG-302":
            return "provider_unavailable"
        return "error"

    @property
    def error_code(self) -> str:
        if self.http_status == 402:
            return {
                "insufficient_funds": "TRAG-201",
                "key_budget": "TRAG-202",
                "unknown": "TRAG-203",
            }[self.payment_reason or "unknown"]
        if self.http_status == 429:
            return "TRAG-301"
        if self.http_status in (401, 403):
            return "TRAG-303"
        if self.http_status is not None and self.http_status >= 500:
            return "TRAG-302"
        if self.error_type in {"APITimeoutError", "TimeoutError", "APIConnectionError", "ConnectionError"}:
            return "TRAG-302"
        if self.error_type == "AttemptLogError":
            return "TRAG-401"
        if self.error_type == "LengthLimit":
            return "TRAG-901"
        return "TRAG-901"


class ProxyAPIClient:
    """OpenAI-совместимый клиент с единым контуром повторов и учёта."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        sdk_client: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
        on_attempt: Callable[[LLMAttempt], None] | None = None,
        accounting: Any | None = None,
        price_book: PriceBook | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        if self.settings.LLM_PROVIDER != "proxyapi":
            raise ConfigError("LLM_PROVIDER допускает только proxyapi")
        self._sleep = sleep
        self._on_attempt = on_attempt
        self._accounting = accounting
        self.prices = price_book or (accounting.prices if accounting is not None else PriceBook())
        self._secrets = [
            value
            for name, value in self.settings.values.items()
            if name.endswith(SECRET_SUFFIXES)
        ]
        if sdk_client is None:
            key = self.settings.PROXYAPI_API_KEY
            if not key:
                raise ConfigError("PROXYAPI_API_KEY не установлен")
            sdk_client = OpenAI(
                api_key=key,
                base_url=self.settings.PROXYAPI_BASE_URL,
                timeout=self.settings.LLM_TIMEOUT_S,
                max_retries=0,
            )
        self._client = sdk_client

    def configure_accounting(self, accounting: Any) -> None:
        self._accounting = accounting
        self.prices = accounting.prices

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        kind: str = "generate",
        model: str | None = None,
        max_completion_tokens: int | None = None,
        temperature: float | None = None,
        response_format: dict[str, Any] | None = None,
        request_uuid: str | None = None,
        origin: str = "request",
    ) -> LLMResult:
        if kind not in {"normalize", "generate", "qa_confirm", "call1", "call2"}:
            raise ValueError(f"Недопустимый kind chat-вызова: {kind}")
        selected_model = model or (
            self.settings.NORMALIZER_MODEL if kind == "normalize" else self.settings.LLM_MODEL
        )
        tokens = max_completion_tokens or (
            self.settings.NORMALIZER_MAX_TOKENS
            if kind == "normalize"
            else (
                self.settings.QA_CONFIRM_MAX_TOKENS
                if kind == "qa_confirm"
                else self.settings.LLM_MAX_TOKENS
            )
        )
        payload: dict[str, Any] = {
            "model": selected_model,
            "messages": messages,
            "reasoning_effort": self.settings.LLM_REASONING_EFFORT,
            "max_completion_tokens": tokens,
            "temperature": (
                self.settings.LLM_TEMPERATURE if temperature is None else temperature
            ),
            "timeout": (
                self.settings.NORMALIZER_TIMEOUT_S
                if kind == "normalize"
                else self.settings.LLM_TIMEOUT_S
            ),
        }
        if response_format is not None:
            payload["response_format"] = response_format
        return self._perform(
            "chat",
            kind,
            selected_model,
            payload,
            request_uuid=request_uuid,
            origin=origin,
        )

    def embed(
        self,
        texts: str | Sequence[str],
        *,
        kind: str = "embed_retrieval",
        request_uuid: str | None = None,
        origin: str = "request",
        index_version: str | None = None,
    ) -> LLMResult:
        values = [texts] if isinstance(texts, str) else list(texts)
        if not values:
            raise ValueError("Для embeddings нужен хотя бы один текст")
        if kind not in {"embed_index", "embed_retrieval", "embed_cache", "embed_qa", "embed_norms"}:
            raise ValueError(f"Недопустимый kind embeddings: {kind}")
        result = self._perform(
            "embeddings",
            kind,
            self.settings.EMBEDDING_MODEL,
            {
                "model": self.settings.EMBEDDING_MODEL,
                "input": values,
                "timeout": self.settings.LLM_TIMEOUT_S,
            },
            request_uuid=request_uuid,
            origin=origin,
            index_version=index_version,
        )
        data = list(_get(result.response, "data", []) or [])
        indexes = [_get(item, "index") for item in data]
        if any(not isinstance(index, int) for index in indexes) or sorted(indexes) != list(range(len(values))):
            attempt = result.attempts[-1]
            attempt.error_type = "EmbeddingOrder"
            attempt.error_message = "Индексы embeddings не соответствуют входным строкам"
            raise LLMError(
                attempt.error_message,
                kind=kind,
                model=self.settings.EMBEDDING_MODEL,
                attempts=result.attempts,
                http_status=attempt.http_status,
                error_type="EmbeddingOrder",
            )
        if indexes != list(range(len(values))):
            # API может вернуть элементы не по порядку; index восстанавливает соответствие.
            ordered = sorted(data, key=lambda item: _get(item, "index"))
            if isinstance(_get(result.response, "data"), list):
                result.response.data = ordered
            else:
                raise LLMError(
                    "Невозможно восстановить порядок embeddings",
                    kind=kind,
                    model=self.settings.EMBEDDING_MODEL,
                    attempts=result.attempts,
                    http_status=result.attempts[-1].http_status,
                    error_type="EmbeddingOrder",
                )
        return result

    def embed_many(
        self,
        texts: Sequence[str],
        *,
        kind: str = "embed_index",
        request_uuid: str | None = None,
        origin: str = "index",
        index_version: str | None = None,
    ) -> EmbeddingBatchResult:
        vectors: list[list[float]] = []
        attempts: list[LLMAttempt] = []
        responses: list[Any] = []
        for batch in self.embedding_batches(texts):
            result = self.embed(
                batch,
                kind=kind,
                request_uuid=request_uuid,
                origin=origin,
                index_version=index_version,
            )
            attempts.extend(result.attempts)
            responses.append(result.response)
            vectors.extend(
                list(_get(item, "embedding", []) or [])
                for item in _get(result.response, "data", [])
            )
        return EmbeddingBatchResult(vectors, attempts, responses)

    def embedding_batches(self, texts: Sequence[str]) -> Iterable[list[str]]:
        """Формирует пачки не более 100 строк и 50 000 входных токенов."""
        try:
            encoding = tiktoken.encoding_for_model("text-embedding-3-small")
        except KeyError:
            encoding = tiktoken.get_encoding("cl100k_base")
        batch: list[str] = []
        token_count = 0
        for text in texts:
            count = len(encoding.encode(text))
            if count > EMBED_BATCH_TOKEN_LIMIT:
                raise ValueError(
                    f"Фрагмент содержит {count} токенов; максимум для embeddings — "
                    f"{EMBED_BATCH_TOKEN_LIMIT}"
                )
            if batch and (
                len(batch) >= self.settings.EMBED_BATCH_SIZE
                or token_count + count > EMBED_BATCH_TOKEN_LIMIT
            ):
                yield batch
                batch = []
                token_count = 0
            batch.append(text)
            token_count += count
        if batch:
            yield batch

    def _perform(
        self,
        endpoint: str,
        kind: str,
        model: str,
        payload: dict[str, Any],
        *,
        request_uuid: str | None,
        origin: str,
        index_version: str | None = None,
    ) -> LLMResult:
        attempts: list[LLMAttempt] = []
        for attempt_no in range(1, self.settings.LLM_RETRIES + 2):
            reservation = None
            if self._accounting is not None:
                try:
                    reservation = self._accounting.before_call(
                        kind=kind,
                        model=model,
                        payload=payload,
                        request_uuid=request_uuid,
                        origin=origin,
                        index_version=index_version,
                    )
                except TRAGError:
                    raise
                except Exception as exc:
                    raise AccountingUnavailableError(
                        mask_sensitive(exc, self._secrets),
                        request_uuid=request_uuid,
                    ) from exc
            started = time.perf_counter()
            try:
                response, http_status, headers = self._request(endpoint, payload)
                attempt = self._success_attempt(
                    kind,
                    attempt_no,
                    model,
                    response,
                    http_status,
                    headers,
                    started,
                    request_uuid,
                    origin,
                )
                attempt.index_version = index_version
                attempts.append(attempt)
                if endpoint == "chat" and attempt.finish_reason == "length":
                    logger.warning("ProxyAPI finish_reason=length, model=%s", model)
                    if not self._chat_content(response).strip():
                        attempt.error_type = "LengthLimit"
                        attempt.error_message = "Модель вернула пустой ответ при finish_reason=length"
                        self._record_attempt(attempt, attempts, reservation)
                        raise LLMError(
                            attempt.error_message,
                            kind=kind,
                            model=model,
                            attempts=attempts,
                            http_status=http_status,
                            error_type="LengthLimit",
                        )
                self._record_attempt(attempt, attempts, reservation)
                return LLMResult(response=response, attempts=attempts)
            except (LLMError, TRAGError):
                raise
            except Exception as exc:
                http_status = self._exception_status(exc)
                error_type = type(exc).__name__
                message = mask_sensitive(exc, self._secrets)
                attempt = LLMAttempt(
                    kind=kind,
                    attempt_no=attempt_no,
                    model=model,
                    latency_ms=round((time.perf_counter() - started) * 1000, 3),
                    http_status=http_status,
                    error_type=error_type,
                    error_message=message,
                    reasoning_effort=(
                        self.settings.LLM_REASONING_EFFORT if endpoint == "chat" else None
                    ),
                    request_uuid=request_uuid,
                    origin=origin,
                )
                attempt.index_version = index_version
                attempt.payment_reason = (
                    classify_payment_reason(message) if http_status == 402 else None
                )
                attempts.append(attempt)
                self._record_attempt(attempt, attempts, reservation)
                error = LLMError(
                    message,
                    kind=kind,
                    model=model,
                    attempts=attempts,
                    http_status=http_status,
                    error_type=error_type,
                )
                if not self._retryable(exc, http_status) or attempt_no > self.settings.LLM_RETRIES:
                    raise error from exc
                self._sleep(float(attempt_no))
        raise AssertionError("Недостижимый контур повторов")

    def _request(self, endpoint: str, payload: dict[str, Any]) -> tuple[Any, int, Any]:
        api = self._client.chat.completions if endpoint == "chat" else self._client.embeddings
        raw_api = getattr(api, "with_raw_response", None)
        if raw_api is not None:
            raw = raw_api.create(**payload)
            response = raw.parse()
            return response, int(getattr(raw, "status_code", 200)), getattr(raw, "headers", {})
        response = api.create(**payload)
        return response, int(getattr(response, "status_code", 200)), getattr(response, "headers", {})

    def _success_attempt(
        self,
        kind: str,
        attempt_no: int,
        model: str,
        response: Any,
        http_status: int,
        headers: Any,
        started: float,
        request_uuid: str | None,
        origin: str,
    ) -> LLMAttempt:
        usage = _get(response, "usage")
        prompt_tokens = _number(_get(usage, "prompt_tokens"))
        completion_tokens = _number(_get(usage, "completion_tokens"))
        total_tokens = _number(_get(usage, "total_tokens"))
        is_embedding = kind.startswith("embed_")
        cost_rub = _money(_get(usage, "cost_rub"))
        cost_source = "actual" if cost_rub is not None else "unknown"
        if cost_rub is None:
            cost_rub = _money(self._header(headers, "x-cost-rub"))
            if cost_rub is not None:
                cost_source = "actual"
        embedding_tokens = (prompt_tokens or total_tokens) if is_embedding else None
        if cost_rub is None:
            cost_rub = self.prices.estimate_usage(
                kind=kind,
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                embedding_tokens=embedding_tokens,
            )
            if cost_rub is not None:
                cost_source = "estimated"
        details = _get(usage, "completion_tokens_details")
        choices = _get(response, "choices", []) or []
        finish_reason = _get(choices[0], "finish_reason") if choices else None
        return LLMAttempt(
            kind=kind,
            attempt_no=attempt_no,
            model=model,
            latency_ms=round((time.perf_counter() - started) * 1000, 3),
            prompt_tokens=None if is_embedding else prompt_tokens,
            completion_tokens=None if is_embedding else completion_tokens,
            embedding_tokens=embedding_tokens,
            total_tokens=total_tokens,
            reasoning_effort=self.settings.LLM_REASONING_EFFORT if not is_embedding else None,
            reasoning_tokens=_number(_get(details, "reasoning_tokens")),
            cost_rub=cost_rub,
            cost_source=cost_source,
            http_status=http_status,
            finish_reason=finish_reason,
            request_uuid=request_uuid,
            origin=origin,
        )

    def _record_attempt(
        self,
        attempt: LLMAttempt,
        attempts: list[LLMAttempt],
        reservation: Any | None,
    ) -> None:
        try:
            logger.info(
                "ProxyAPI kind=%s attempt=%s model=%s status=%s latency_ms=%.3f "
                "cost_source=%s cost_rub=%s error=%s",
                attempt.kind,
                attempt.attempt_no,
                attempt.model,
                attempt.http_status,
                attempt.latency_ms,
                attempt.cost_source,
                attempt.cost_rub,
                attempt.error_type,
            )
            if self._accounting is not None:
                self._accounting.after_call(attempt, reservation)
            if self._on_attempt is not None:
                self._on_attempt(attempt)
        except TRAGError:
            attempt.error_type = attempt.error_type or "AccountingError"
            raise
        except Exception as exc:
            # Неучтённый вызов запрещает продолжение: никаких дополнительных попыток.
            attempt.error_type = "AttemptLogError"
            attempt.error_message = mask_sensitive(exc, self._secrets)
            raise LLMError(
                attempt.error_message,
                kind=attempt.kind,
                model=attempt.model,
                attempts=attempts,
                http_status=attempt.http_status,
                error_type="AttemptLogError",
            ) from exc

    @staticmethod
    def _chat_content(response: Any) -> str:
        choices = _get(response, "choices", []) or []
        if not choices:
            return ""
        return _get(_get(choices[0], "message"), "content", "") or ""

    @staticmethod
    def _header(headers: Any, name: str) -> Any:
        if not headers:
            return None
        getter = getattr(headers, "get", None)
        if getter is not None:
            value = getter(name)
            if value is not None:
                return value
            return getter(name.lower())
        return None

    @staticmethod
    def _exception_status(exc: Exception) -> int | None:
        status = getattr(exc, "status_code", None)
        if status is None:
            status = getattr(getattr(exc, "response", None), "status_code", None)
        try:
            return int(status) if status is not None else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _retryable(exc: Exception, status: int | None) -> bool:
        if status == 429 or (status is not None and status >= 500):
            return True
        if status is not None:
            return False
        return isinstance(exc, (TimeoutError, ConnectionError)) or type(exc).__name__ in {
            "APITimeoutError",
            "APIConnectionError",
        }
