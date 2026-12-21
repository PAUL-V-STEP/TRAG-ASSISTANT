"""Канонический исходник, стабильные фрагменты и версии индекса (ТЗ 6.1–6.3)."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from assistant_api.settings import Settings


class ChunkingError(ValueError):
    pass


def canonical_source_bytes(raw: bytes) -> str:
    """UTF-8, единые переводы строк и NFC; табы и прочий текст сохраняются."""
    text = raw.decode("utf-8")
    return unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))


def read_canonical_source(path: Path) -> str:
    return canonical_source_bytes(path.read_bytes())


def kb_source_path(path: Path, kb_root: Path | None = None) -> str:
    """Относительный POSIX-путь без абсолютного пути машины."""
    root = kb_root if kb_root is not None else path.parent
    try:
        relative = path.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("DATA_FILE должен находиться внутри корня базы знаний") from exc
    return relative.as_posix()


def normalize_chunk_text(text: str) -> str:
    return " ".join(text.strip().split())


def base_chunk_id(source_path: str, text: str) -> str:
    normalized_path = _validate_source_path(source_path)
    payload = normalized_path + "\n" + normalize_chunk_text(text)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _validate_source_path(source_path: str) -> str:
    normalized = source_path.replace("\\", "/")
    path = PurePosixPath(normalized)
    if not normalized or path.is_absolute() or ".." in path.parts:
        raise ValueError("source_path должен быть относительным POSIX-путём")
    return path.as_posix()


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )


def index_components(settings: Settings, kb_version: str) -> dict[str, Any]:
    return {
        "kb_version": kb_version,
        "provider": settings.LLM_PROVIDER,
        "embedding_model_canonical": settings.EMBEDDING_MODEL,
        "embedding_dimensions": settings.EMBEDDING_DIMENSIONS,
        "CHUNKER_VERSION": settings.CHUNKER_VERSION,
        "chunk_size": settings.CHUNK_SIZE,
        "overlap": settings.CHUNK_OVERLAP,
        "section_context_prefix": settings.SECTION_CONTEXT_PREFIX.strip(),
        # Версия правил 6.10.1/6.10.5 фиксирована и не настраивается через .env.
        "REF_EXTRACT_VERSION": 1,
    }


def compute_index_version(components: dict[str, Any]) -> str:
    required = {
        "kb_version",
        "provider",
        "embedding_model_canonical",
        "embedding_dimensions",
        "CHUNKER_VERSION",
        "chunk_size",
        "overlap",
        "section_context_prefix",
        "REF_EXTRACT_VERSION",
    }
    if set(components) != required:
        missing = sorted(required - set(components))
        extra = sorted(set(components) - required)
        raise ValueError(f"Некорректные компоненты index_version: missing={missing}, extra={extra}")
    return hashlib.sha256(canonical_json(components).encode("utf-8")).hexdigest()[:12]


def index_collection_name(index_version: str) -> str:
    if not index_version:
        raise ValueError("index_version не должен быть пустым")
    return f"kb__{index_version}"


@dataclass(frozen=True)
class SourceChunk:
    chunk_id: str
    position: int
    source_path: str
    char_start: int
    char_end: int
    text: str
    text_sha256: str


def _normalized_source_with_offsets(text: str) -> tuple[str, list[int]]:
    """Нормализует пробелы, сохраняя отображение символов на исходные offsets."""
    chars: list[str] = []
    offsets: list[int] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char.isspace():
            if chars and chars[-1] != " ":
                chars.append(" ")
                offsets.append(index)
            index += 1
            continue
        chars.append(char)
        offsets.append(index)
        index += 1
    if chars and chars[-1] == " ":
        chars.pop()
        offsets.pop()
    return "".join(chars), offsets


def _legacy_chunk_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Границы базового chunker; исходные whitespace восстанавливаются по offsets."""
    paragraphs = text.split("\n\n")
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(current) + len(paragraph) + 2 <= chunk_size:
            current = current + "\n\n" + paragraph if current else paragraph
        elif current:
            chunks.append(current)
            overlap_text = _overlap_text(current, overlap)
            current = overlap_text + "\n\n" + paragraph if overlap_text else paragraph
        elif len(paragraph) > chunk_size:
            sentences = _split_long_paragraph(paragraph, chunk_size, overlap)
            if sentences:
                chunks.extend(sentences[:-1])
                current = sentences[-1]
        else:
            current = paragraph
    if current:
        chunks.append(current)
    return [chunk for chunk in chunks if len(chunk) >= 50]


def _overlap_text(text: str, overlap_size: int) -> str:
    if overlap_size == 0:
        return ""
    if len(text) <= overlap_size:
        return text
    candidate = text[-overlap_size:]
    best_start = 0
    for delimiter in (". ", "! ", "? ", "\n"):
        position = candidate.find(delimiter)
        if position != -1 and position > best_start:
            best_start = position + len(delimiter)
    return (candidate[best_start:] if best_start else candidate).strip()


def _split_long_paragraph(paragraph: str, chunk_size: int, overlap: int) -> list[str]:
    parts = re.split(r"([.!?]+\s+)", paragraph)
    sentences: list[str] = []
    for index in range(0, len(parts) - 1, 2):
        if index + 1 < len(parts):
            sentences.append(parts[index] + parts[index + 1])
    if len(parts) % 2 == 1:
        sentences.append(parts[-1])

    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(current) + len(sentence) + 1 <= chunk_size:
            current = current + " " + sentence if current else sentence
        elif current:
            chunks.append(current)
            overlap_text = _overlap_text(current, overlap)
            current = overlap_text + " " + sentence if overlap_text else sentence
        else:
            current = sentence
    if current:
        chunks.append(current)
    return chunks


def chunk_canonical_text(
    text: str,
    *,
    source_path: str,
    chunk_size: int,
    overlap: int,
) -> list[SourceChunk]:
    """Нарезает канонический исходник и возвращает точные code-point offsets."""
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Требуется chunk_size > 0 и 0 <= overlap < chunk_size")
    normalized_path = _validate_source_path(source_path)
    raw_chunks = _legacy_chunk_text(text, chunk_size, overlap)
    normalized_source, source_offsets = _normalized_source_with_offsets(text)
    chunks: list[SourceChunk] = []
    duplicates: dict[str, int] = {}
    search_from = 0

    for position, raw_chunk in enumerate(raw_chunks):
        normalized_chunk = normalize_chunk_text(raw_chunk)
        normalized_start = normalized_source.find(normalized_chunk, search_from)
        if normalized_start < 0:
            raise ChunkingError(
                f"Не удалось сопоставить фрагмент {position} каноническому исходнику"
            )
        normalized_end = normalized_start + len(normalized_chunk)
        if not normalized_chunk or normalized_end - 1 >= len(source_offsets):
            raise ChunkingError(f"Пустой или некорректный фрагмент {position}")
        char_start = source_offsets[normalized_start]
        char_end = source_offsets[normalized_end - 1] + 1
        original_text = text[char_start:char_end]
        if normalize_chunk_text(original_text) != normalized_chunk:
            raise ChunkingError(f"Нарушено отображение offsets фрагмента {position}")

        base_id = base_chunk_id(normalized_path, original_text)
        duplicates[base_id] = duplicates.get(base_id, 0) + 1
        occurrence = duplicates[base_id]
        chunk_id = base_id if occurrence == 1 else f"{base_id}-{occurrence}"
        chunks.append(
            SourceChunk(
                chunk_id=chunk_id,
                position=position,
                source_path=normalized_path,
                char_start=char_start,
                char_end=char_end,
                text=original_text,
                text_sha256=hashlib.sha256(original_text.encode("utf-8")).hexdigest(),
            )
        )
        # Следующий фрагмент может перекрывать текущий, но не начинаться раньше его.
        search_from = normalized_start + 1
    return chunks
