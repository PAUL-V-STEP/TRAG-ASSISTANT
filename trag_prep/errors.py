"""Ошибки утилиты подготовки текста."""

from __future__ import annotations


class PrepError(Exception):
    """Ошибка, которую можно показать владельцу: что случилось, где, что сделать."""

    def __init__(self, happened: str, where: str, action: str) -> None:
        self.happened = happened
        self.where = where
        self.action = action
        super().__init__(f"{happened} Где: {where}. Что сделать: {action}")
