"""Сравнение значений норм. Совпадение единиц не заменяет решение человека."""

from __future__ import annotations

from dataclasses import dataclass

_MINUTES = {
    "мин": 1.0,
    "минута": 1.0,
    "минуты": 1.0,
    "минут": 1.0,
    "ч": 60.0,
    "час": 60.0,
    "часа": 60.0,
    "часов": 60.0,
}


@dataclass(frozen=True)
class NormValue:
    operator: str
    number: float
    unit: str


def _minutes(value: NormValue) -> float | None:
    factor = _MINUTES.get(value.unit.strip().casefold())
    if factor is None:
        return None
    return value.number * factor


def values_coincide(left: NormValue, right: NormValue) -> bool:
    """15 мин и 0,25 ч совпадают. Разные операторы сами по себе не совпадают."""
    if left.operator != right.operator:
        return False
    left_minutes = _minutes(left)
    right_minutes = _minutes(right)
    if left_minutes is not None and right_minutes is not None:
        return abs(left_minutes - right_minutes) < 1e-9
    return left.number == right.number and left.unit.strip().casefold() == right.unit.strip().casefold()


def needs_human_decision(left: NormValue, right: NormValue) -> bool:
    return not values_coincide(left, right)
