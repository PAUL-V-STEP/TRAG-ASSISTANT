"""Открытие Chroma с достаточным числом мест для индексов в памяти.

Chroma 1.5.x отводит под индексы «предел открытых файлов // 5» мест и делит их на 64 части.
В Windows это 512 // 5 = 102, то есть одно место на часть. Две коллекции, попавшие в одну
часть, вытесняют друг друга, а индекс коллекции менее чем с 1000 записей на диск не
сохраняется. Следующий поиск завершается ошибкой «Nothing found on disk» до перезапуска.
https://github.com/chroma-core/chroma/issues/7946
"""

from __future__ import annotations

import chromadb

MIN_INDEX_SLOTS = 1024  # 16 мест на каждую из 64 частей

try:
    from chromadb.api.rust import RustBindingsAPI
except ImportError:  # прежние версии Chroma без этого кеша
    RustBindingsAPI = None


def _widen_index_cache() -> None:
    """Открытой настройки в Chroma 1.5.x нет, поэтому размер задаётся перед запуском API."""
    if RustBindingsAPI is None or getattr(RustBindingsAPI.start, "_trag_widened", False):
        return
    original = RustBindingsAPI.start

    def start(self) -> None:
        self.hnsw_cache_size = max(getattr(self, "hnsw_cache_size", 0), MIN_INDEX_SLOTS)
        original(self)

    start._trag_widened = True
    RustBindingsAPI.start = start


def open_chroma(path):
    """PersistentClient проекта с увеличенным кешем индексов."""
    _widen_index_cache()
    return chromadb.PersistentClient(path=str(path))
