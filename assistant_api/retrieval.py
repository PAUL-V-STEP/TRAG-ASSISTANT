"""Детерминированный hybrid retrieval по частям разделов (ТЗ 6.8).

Чистые функции принимают обычные словари и не обращаются к Chroma, сети или
настройкам процесса. ``HybridRetriever.from_chroma`` — необязательный адаптер,
который один раз загружает все части текущей версии и строит BM25 в памяти.
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Sequence

import numpy as np

from assistant_api.normalization.canonicalizer import lemmatize_token
from assistant_api.normalization.text_clean import tokenize

RETRIEVER_CANDIDATE_K = 20
RETRIEVER_LEXICAL_K = 20
RETRIEVER_SEMANTIC_WEIGHT = 0.7
RETRIEVER_LEXICAL_WEIGHT = 0.3
RETRIEVER_MMR_LAMBDA = 0.75
CONTEXT_UNITS_K = 4
BM25_K1 = 1.5
BM25_B = 0.75


def _field(part: Mapping[str, Any], name: str, default: Any = None) -> Any:
    """Читает flattened row реестра либо metadata результата Chroma."""
    if name in part:
        return part[name]
    metadata = part.get("metadata")
    if isinstance(metadata, Mapping) and name in metadata:
        return metadata[name]
    return default


def _chunk_id(part: Mapping[str, Any]) -> str:
    value = part.get("chunk_id", part.get("id"))
    if value in (None, ""):
        raise ValueError("У части индекса отсутствует chunk_id")
    return str(value)


def _text(part: Mapping[str, Any]) -> str:
    value = part.get("text", part.get("document"))
    if value is None:
        raise ValueError(f"У части {_chunk_id(part)} отсутствует text")
    return str(value)


def _text_sha256(part: Mapping[str, Any]) -> str:
    value = _field(part, "text_sha256")
    if value:
        return str(value)
    return hashlib.sha256(_text(part).encode("utf-8")).hexdigest()


def _embedding_text(part: Mapping[str, Any]) -> str:
    value = part.get("embedding_text")
    if value is not None:
        return str(value)
    text = _text(part)
    part_no = int(_field(part, "section_part_no", 1))
    path = str(_field(part, "section_path", "") or "")
    # Documents в Chroma не содержат prefix. Восстанавливаем его ровно один раз.
    return text if part_no == 1 or not path else path + "\n\n" + text


def _embedding(part: Mapping[str, Any]) -> np.ndarray:
    value = part.get("embedding")
    if value is None:
        raise ValueError(f"У части {_chunk_id(part)} отсутствует embedding")
    vector = np.asarray(value, dtype=np.float64)
    if vector.ndim != 1 or vector.size == 0 or not np.all(np.isfinite(vector)):
        raise ValueError(f"Некорректный embedding части {_chunk_id(part)}")
    return vector


def _cosine_similarity(left: np.ndarray, right: np.ndarray) -> float:
    denominator = float(np.linalg.norm(left) * np.linalg.norm(right))
    if denominator == 0.0:
        return 0.0
    return float(np.dot(left, right) / denominator)


def _distance(query_embedding: np.ndarray, embedding: np.ndarray) -> float:
    # Для hnsw:space=cosine Chroma distance = 1 - cosine similarity.
    return 1.0 - _cosine_similarity(query_embedding, embedding)


def bm25_tokens(text: str) -> list[str]:
    """Леммы документа и запроса для BM25 (ТЗ 1.4.24, 6.8.1 п. 2)."""
    return [lemmatize_token(token) for token in tokenize(text)]


class BM25Index:
    """Небольшой in-memory Okapi BM25 без внешних моделей и зависимостей."""

    def __init__(
        self,
        documents: Sequence[str],
        *,
        k1: float = BM25_K1,
        b: float = BM25_B,
        token_fn: Callable[[str], list[str]] = bm25_tokens,
    ) -> None:
        if k1 <= 0 or not 0 <= b <= 1:
            raise ValueError("Требуется k1 > 0 и 0 <= b <= 1")
        self.k1 = float(k1)
        self.b = float(b)
        self.token_fn = token_fn
        self.document_tokens = [token_fn(document) for document in documents]
        self.document_lengths = np.asarray(
            [len(tokens) for tokens in self.document_tokens], dtype=np.float64
        )
        self.average_length = (
            float(self.document_lengths.mean()) if len(self.document_tokens) else 0.0
        )
        self.term_frequencies = [Counter(tokens) for tokens in self.document_tokens]
        document_frequency: Counter[str] = Counter()
        for tokens in self.document_tokens:
            document_frequency.update(set(tokens))
        self.document_frequency = document_frequency

    def scores(self, query: str) -> np.ndarray:
        """Возвращает score для каждого документа в исходном порядке."""
        count = len(self.document_tokens)
        result = np.zeros(count, dtype=np.float64)
        if not count:
            return result
        length_normalizer = (
            self.document_lengths / self.average_length
            if self.average_length
            else np.zeros(count, dtype=np.float64)
        )
        for term in set(self.token_fn(query)):
            df = self.document_frequency.get(term, 0)
            if not df:
                continue
            # Robertson/Sparck Jones IDF с +1 внутри ln (неотрицательный IDF).
            idf = math.log(1.0 + (count - df + 0.5) / (df + 0.5))
            for index, frequencies in enumerate(self.term_frequencies):
                frequency = frequencies.get(term, 0)
                if not frequency:
                    continue
                denominator = frequency + self.k1 * (
                    1.0 - self.b + self.b * float(length_normalizer[index])
                )
                result[index] += idf * frequency * (self.k1 + 1.0) / denominator
        return result


@dataclass(frozen=True)
class RetrievalResult:
    """Пул нужен для журнала/chunk fallback, sections — для сборки и MMR порядка."""

    pool: list[dict[str, Any]]
    sections: list[dict[str, Any]]


def _deduplicated_order(
    parts: Sequence[Mapping[str, Any]],
    scores: np.ndarray,
    *,
    semantic: bool,
) -> list[int]:
    representatives: dict[str, int] = {}
    for index, part in enumerate(parts):
        digest = _text_sha256(part)
        if digest not in representatives:
            representatives[digest] = index
            continue
        current = representatives[digest]

        def tie_key(candidate: int) -> tuple[Any, ...]:
            score_key = float(scores[candidate]) if semantic else -float(scores[candidate])
            return (
                score_key,
                int(_field(parts[candidate], "char_start", 0)),
                _chunk_id(parts[candidate]),
            )

        if tie_key(index) < tie_key(current):
            representatives[digest] = index

    indices = list(representatives.values())
    if semantic:
        indices.sort(
            key=lambda index: (
                float(scores[index]),
                int(_field(parts[index], "char_start", 0)),
                _chunk_id(parts[index]),
            )
        )
    else:
        indices.sort(
            key=lambda index: (
                -float(scores[index]),
                int(_field(parts[index], "char_start", 0)),
                _chunk_id(parts[index]),
            )
        )
    return indices


def _normalized(values: Sequence[float]) -> list[float]:
    if not values:
        return []
    minimum = min(values)
    maximum = max(values)
    if maximum == minimum:
        return [0.0 for _ in values]
    scale = maximum - minimum
    return [(value - minimum) / scale for value in values]


def _public_part(part: Mapping[str, Any]) -> dict[str, Any]:
    """Сохраняет metadata/registry поля, не мутируя входной словарь."""
    result = dict(part)
    result["chunk_id"] = _chunk_id(part)
    result["text"] = _text(part)
    result["text_sha256"] = _text_sha256(part)
    for name in (
        "section_id",
        "section_no",
        "section_part_no",
        "section_parts_total",
        "section_path",
        "char_start",
        "char_end",
        "section_char_start",
        "section_char_end",
        "section_norm_sha256",
    ):
        value = _field(part, name)
        if value is not None:
            result[name] = value
    return result


def build_candidate_pool(
    parts: Iterable[Mapping[str, Any]],
    query: str,
    query_embedding: Sequence[float],
    *,
    semantic_k: int = RETRIEVER_CANDIDATE_K,
    lexical_k: int = RETRIEVER_LEXICAL_K,
    semantic_weight: float = RETRIEVER_SEMANTIC_WEIGHT,
    lexical_weight: float = RETRIEVER_LEXICAL_WEIGHT,
    bm25_index: BM25Index | None = None,
) -> list[dict[str, Any]]:
    """Строит объединённый пул строго в порядке 6.8.1.

    Дедупликация по ``text_sha256`` выполняется независимо в двух списках и
    обязательно до top-K. Оценки затем вычислены для каждого представителя пула,
    включая оценку списка, в который он не попал.
    """
    rows = list(parts)
    if semantic_k < 1 or lexical_k < 1:
        raise ValueError("semantic_k и lexical_k должны быть положительными")
    if semantic_weight < 0 or lexical_weight < 0:
        raise ValueError("Веса retrieval не могут быть отрицательными")
    if not rows:
        return []

    ids = [_chunk_id(part) for part in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("chunk_id частей индекса должны быть уникальными")
    query_vector = np.asarray(query_embedding, dtype=np.float64)
    if query_vector.ndim != 1 or query_vector.size == 0 or not np.all(np.isfinite(query_vector)):
        raise ValueError("Некорректный query_embedding")
    embeddings = [_embedding(part) for part in rows]
    if any(vector.shape != query_vector.shape for vector in embeddings):
        raise ValueError("Размерность query_embedding не совпадает с индексом")

    distances = np.asarray([_distance(query_vector, vector) for vector in embeddings])
    bm25 = bm25_index or BM25Index([_embedding_text(part) for part in rows])
    if len(bm25.document_tokens) != len(rows):
        raise ValueError("BM25Index построен для другого набора частей")
    lexical_scores = bm25.scores(query)

    semantic_order = _deduplicated_order(rows, distances, semantic=True)
    lexical_order = _deduplicated_order(rows, lexical_scores, semantic=False)
    semantic_top = semantic_order[:semantic_k]
    lexical_top = lexical_order[:lexical_k]

    # Объединение именно по chunk_id: разные representatives одной text_sha256
    # группы остаются двумя самостоятельными частями пула.
    selected_indices = dict.fromkeys(semantic_top + lexical_top)
    pool_indices = list(selected_indices)
    pool_indices.sort(key=_chunk_id_key(rows))
    similarities = [1.0 - float(distances[index]) for index in pool_indices]
    semantic_norm = _normalized(similarities)
    pool_lexical = [float(lexical_scores[index]) for index in pool_indices]
    lexical_norm = _normalized(pool_lexical)

    semantic_ranks = {index: rank for rank, index in enumerate(semantic_top, 1)}
    lexical_ranks = {index: rank for rank, index in enumerate(lexical_top, 1)}
    pool: list[dict[str, Any]] = []
    for position, index in enumerate(pool_indices):
        item = _public_part(rows[index])
        item.update(
            {
                "distance": float(distances[index]),
                "similarity": similarities[position],
                "bm25_score": pool_lexical[position],
                "semantic_norm": semantic_norm[position],
                "lexical_norm": lexical_norm[position],
                "relevance": (
                    semantic_weight * semantic_norm[position]
                    + lexical_weight * lexical_norm[position]
                ),
                "semantic_rank": semantic_ranks.get(index),
                "lexical_rank": lexical_ranks.get(index),
            }
        )
        pool.append(item)
    pool.sort(key=lambda item: (-float(item["relevance"]), str(item["chunk_id"])))
    for rank, item in enumerate(pool, 1):
        item["pool_rank"] = rank
    return pool


def _chunk_id_key(rows: Sequence[Mapping[str, Any]]):
    return lambda index: _chunk_id(rows[index])


def group_sections(pool: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Один candidate на section_id, с детерминированным best_part_no."""
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for part in pool:
        section_id = _field(part, "section_id")
        if section_id in (None, ""):
            raise ValueError(f"У части {_chunk_id(part)} отсутствует section_id")
        grouped.setdefault(str(section_id), []).append(part)

    result: list[dict[str, Any]] = []
    for section_id, section_parts in grouped.items():
        ordered = sorted(
            section_parts,
            key=lambda part: (
                -float(part["relevance"]),
                int(_field(part, "section_part_no", 0)),
                _chunk_id(part),
            ),
        )
        best = ordered[0]
        section_no = int(_field(best, "section_no", 0))
        result.append(
            {
                "section_id": section_id,
                "section_no": section_no,
                "section_path": str(_field(best, "section_path", "") or ""),
                "section_score": float(best["relevance"]),
                "best_part_no": int(_field(best, "section_part_no", 1)),
                "best_part": best,
                "pool_parts": sorted(
                    (dict(part) for part in section_parts),
                    key=lambda part: int(_field(part, "section_part_no", 0)),
                ),
            }
        )
    result.sort(key=lambda section: (-section["section_score"], section["section_no"], section["section_id"]))
    return result


def mmr_select_sections(
    candidates: Iterable[Mapping[str, Any]],
    *,
    context_units_k: int = CONTEXT_UNITS_K,
    mmr_lambda: float = RETRIEVER_MMR_LAMBDA,
) -> list[dict[str, Any]]:
    """MMR над лучшими частями разделов, включая особый первый шаг и ties."""
    if context_units_k < 0:
        raise ValueError("context_units_k не может быть отрицательным")
    if not 0 <= mmr_lambda <= 1:
        raise ValueError("mmr_lambda должен находиться в диапазоне [0, 1]")
    remaining = [dict(candidate) for candidate in candidates]
    selected: list[dict[str, Any]] = []
    selected_embeddings: list[np.ndarray] = []

    while remaining and len(selected) < context_units_k:
        scored: list[tuple[float, float, Mapping[str, Any]]] = []
        for candidate in remaining:
            best_embedding = _embedding(candidate["best_part"])
            if selected_embeddings:
                max_similarity = max(
                    _cosine_similarity(best_embedding, other)
                    for other in selected_embeddings
                )
            else:
                # Явно фиксируем первый шаг: сходство с пустым множеством = 0.
                max_similarity = 0.0
            section_score = float(candidate["section_score"])
            mmr_score = (
                mmr_lambda * section_score - (1.0 - mmr_lambda) * max_similarity
            )
            scored.append((mmr_score, max_similarity, candidate))

        scored.sort(
            key=lambda item: (
                -item[0],
                -float(item[2]["section_score"]),
                int(item[2]["section_no"]),
                str(item[2]["section_id"]),
            )
        )
        mmr_score, max_similarity, winner = scored[0]
        chosen = dict(winner)
        chosen["mmr_score"] = float(mmr_score)
        chosen["max_similarity_to_selected"] = float(max_similarity)
        chosen["mmr_rank"] = len(selected) + 1
        selected.append(chosen)
        selected_embeddings.append(_embedding(winner["best_part"]))
        remaining = [
            candidate
            for candidate in remaining
            if str(candidate["section_id"]) != str(winner["section_id"])
        ]
    return selected


def rank_parts(
    parts: Iterable[Mapping[str, Any]],
    query: str,
    query_embedding: Sequence[float],
    *,
    semantic_k: int = RETRIEVER_CANDIDATE_K,
    lexical_k: int = RETRIEVER_LEXICAL_K,
    semantic_weight: float = RETRIEVER_SEMANTIC_WEIGHT,
    lexical_weight: float = RETRIEVER_LEXICAL_WEIGHT,
    context_units_k: int = CONTEXT_UNITS_K,
    mmr_lambda: float = RETRIEVER_MMR_LAMBDA,
    bm25_index: BM25Index | None = None,
) -> RetrievalResult:
    """Полный чистый 6.8: part dicts + query text/embedding -> pool + MMR sections."""
    pool = build_candidate_pool(
        parts,
        query,
        query_embedding,
        semantic_k=semantic_k,
        lexical_k=lexical_k,
        semantic_weight=semantic_weight,
        lexical_weight=lexical_weight,
        bm25_index=bm25_index,
    )
    sections = mmr_select_sections(
        group_sections(pool),
        context_units_k=context_units_k,
        mmr_lambda=mmr_lambda,
    )
    return RetrievalResult(pool=pool, sections=sections)


class HybridRetriever:
    """Построенный на загрузке индекса BM25 и embeddings текущей версии."""

    def __init__(self, parts: Iterable[Mapping[str, Any]]) -> None:
        self.parts = [_public_part(part) for part in parts]
        # Сохраняем embedding_text явно: BM25 не должен зависеть от Chroma documents.
        self.embedding_texts = [_embedding_text(part) for part in self.parts]
        self.bm25 = BM25Index(self.embedding_texts)

    @classmethod
    def from_chroma(
        cls,
        collection: Any,
        registry: Any,
        index_version: str,
    ) -> "HybridRetriever":
        rows = registry.chunks(index_version)
        ids = [str(row["chunk_id"]) for row in rows]
        if not ids:
            return cls([])
        result = collection.get(ids=ids, include=["documents", "metadatas", "embeddings"])
        documents = result.get("documents") or []
        metadatas = result.get("metadatas") or []
        embeddings = result.get("embeddings")
        result_ids = result.get("ids") or []
        if embeddings is None:
            embeddings = []
        fetched = {
            str(chunk_id): (documents[index], metadatas[index], embeddings[index])
            for index, chunk_id in enumerate(result_ids)
        }
        missing = [chunk_id for chunk_id in ids if chunk_id not in fetched]
        if missing:
            raise ValueError(f"В Chroma отсутствуют части индекса: {missing}")
        parts: list[dict[str, Any]] = []
        for row in rows:
            chunk_id = str(row["chunk_id"])
            document, metadata, embedding = fetched[chunk_id]
            combined = dict(row)
            combined.update(dict(metadata or {}))
            combined.update(
                {
                    "chunk_id": chunk_id,
                    "text": document,
                    "embedding": embedding,
                }
            )
            combined["embedding_text"] = _embedding_text(combined)
            parts.append(combined)
        return cls(parts)

    def rank(
        self,
        query: str,
        query_embedding: Sequence[float],
        **kwargs: Any,
    ) -> RetrievalResult:
        kwargs["bm25_index"] = self.bm25
        return rank_parts(self.parts, query, query_embedding, **kwargs)


__all__ = [
    "BM25Index",
    "CONTEXT_UNITS_K",
    "HybridRetriever",
    "RetrievalResult",
    "bm25_tokens",
    "build_candidate_pool",
    "group_sections",
    "mmr_select_sections",
    "rank_parts",
]
