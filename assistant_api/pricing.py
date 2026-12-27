"""Консервативный резерв и расчётная стоимость по config/prices.yaml."""

from __future__ import annotations

import math
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
from typing import Any

import tiktoken
import yaml

from assistant_api.errors import AccountingUnavailableError
from assistant_api.settings import PROJECT_ROOT


def money(value: float) -> float:
    return round(value + 1e-12, 4)


def reserve_money(value: float) -> float:
    """Резерв округляется вверх и никогда не становится нулём при положительной цене."""
    return float(Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_CEILING))


class PriceBook:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or PROJECT_ROOT / "config" / "prices.yaml"
        self.data = yaml.safe_load(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        self.models = (self.data or {}).get("models") or {}

    def _encoding(self):
        return tiktoken.get_encoding("cl100k_base")

    def count_text_tokens(self, text: str) -> int:
        return len(self._encoding().encode(text))

    def chat_input_tokens(self, messages: list[dict[str, Any]]) -> int:
        # Небольшой запас на роль и обрамление каждого сообщения.
        total = 0
        for message in messages:
            total += 4
            for value in message.values():
                total += self.count_text_tokens(str(value))
        return total

    def reserve(
        self,
        *,
        kind: str,
        model: str,
        payload: dict[str, Any],
        safety_factor: float,
    ) -> float:
        if kind.startswith("embed_"):
            tokens = sum(self.count_text_tokens(str(text)) for text in payload["input"])
            rate = self._rate(model, "input_rub_per_million")
            return reserve_money(tokens * rate / 1_000_000 * safety_factor)
        if kind in {"normalize", "generate", "qa_confirm", "call1", "call2"}:
            input_tokens = self.chat_input_tokens(payload["messages"])
            output_tokens = int(payload["max_completion_tokens"])
            input_rate, output_rate = self._chat_rates(model, input_tokens)
            amount = (
                input_tokens * input_rate + output_tokens * output_rate
            ) / 1_000_000
            return reserve_money(amount * safety_factor)
        raise AccountingUnavailableError(f"Неизвестный тип платного вызова: {kind}")

    def estimate_usage(
        self,
        *,
        kind: str,
        model: str,
        prompt_tokens: int | None,
        completion_tokens: int | None,
        embedding_tokens: int | None,
    ) -> float | None:
        try:
            if kind.startswith("embed_"):
                if embedding_tokens is None:
                    return None
                return money(
                    embedding_tokens * self._rate(model, "input_rub_per_million") / 1_000_000
                )
            if kind in {"normalize", "generate", "qa_confirm", "call1", "call2"}:
                if prompt_tokens is None or completion_tokens is None:
                    return None
                input_rate, output_rate = self._chat_rates(model, prompt_tokens)
                return money(
                    (prompt_tokens * input_rate + completion_tokens * output_rate) / 1_000_000
                )
        except AccountingUnavailableError:
            return None
        return None

    def _chat_rates(self, model: str, input_tokens: int) -> tuple[float, float]:
        config = self.models.get(model) or {}
        threshold = config.get("large_context_threshold_tokens")
        suffix = "large_context_" if threshold is not None and input_tokens >= threshold else ""
        input_rate = self._rate(model, suffix + "input_rub_per_million")
        output_rate = self._rate(model, suffix + "output_rub_per_million")
        return input_rate, output_rate

    def _rate(self, model: str, name: str) -> float:
        value = (self.models.get(model) or {}).get(name)
        if value is None or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise AccountingUnavailableError(
                f"Не задан проверенный тариф {name} для {model}; платный вызов запрещён"
            )
        return float(value)
