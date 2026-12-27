"""Расход этапа: все прогоны вместе, если владелец назвал сумму."""

from __future__ import annotations


def stage_spend(runs: list[float], cap: float | None, daily_left: float, monthly_left: float) -> dict:
    spent = round(sum(runs), 4)
    if cap is None:
        allowed = min(daily_left, monthly_left)
        return {"spent": spent, "cap": None, "allowed": allowed, "stopped": spent >= allowed}
    return {"spent": spent, "cap": cap, "allowed": cap, "stopped": spent >= cap}
