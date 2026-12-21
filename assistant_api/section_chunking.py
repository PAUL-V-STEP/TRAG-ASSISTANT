"""Нарезка канонического исходника по разделам (ТЗ 6.7, CHUNKER_VERSION=2)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Iterator

from assistant_api.indexing import (
    ChunkingError,
    SourceChunk,
    _normalized_source_with_offsets,
    _overlap_text,
    _split_long_paragraph,
    base_chunk_id,
    normalize_chunk_text,
)

DEFAULT_CHUNK_SIZE = 500
DEFAULT_CHUNK_OVERLAP = 100
DEFAULT_HEADING_MAX_CHARS = 120
DEFAULT_SECTION_CONTEXT_PREFIX = "Контекст:"
PREAMBLE_TITLE = "Преамбула"

_NUMBERED_HEADING_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+\S")
_LIST_ITEM_RE = re.compile(r"^(?:\d+\)|[-•–])\s")


@dataclass(frozen=True)
class DocumentSection:
    section_id: str
    section_no: int
    section_kind: str
    section_path: str
    section_title: str
    char_start: int
    char_end: int
    norm_sha256: str

    @property
    def section_norm_sha256(self) -> str:
        """Имя поля из metadata части и chunk_registry."""
        return self.norm_sha256


@dataclass(frozen=True)
class SectionChunk(SourceChunk):
    section_id: str
    section_no: int
    section_part_no: int
    section_parts_total: int
    section_char_start: int
    section_char_end: int
    section_norm_sha256: str
    section_path: str
    section_kind: str
    embedding_text: str
    embedding_text_sha256: str

    @property
    def metadata(self) -> dict[str, str | int]:
        """Скалярные поля 6.7.8, одинаковые для Chroma и реестра."""
        return {
            "section_id": self.section_id,
            "section_no": self.section_no,
            "section_part_no": self.section_part_no,
            "section_parts_total": self.section_parts_total,
            "section_char_start": self.section_char_start,
            "section_char_end": self.section_char_end,
            "section_norm_sha256": self.section_norm_sha256,
            "section_path": self.section_path,
            "section_kind": self.section_kind,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "text_sha256": self.text_sha256,
            "embedding_text_sha256": self.embedding_text_sha256,
        }


@dataclass(frozen=True)
class _Heading:
    kind: str
    number: str | None


@dataclass(frozen=True)
class _Paragraph:
    start: int
    end: int
    text: str
    heading: _Heading | None


@dataclass(frozen=True)
class _HeadingBlock:
    first: int
    end: int


@dataclass(frozen=True)
class _RawPart:
    char_start: int
    char_end: int
    text: str


def _is_context_line(line: str, context_prefix: str) -> bool:
    return bool(context_prefix) and line.startswith(context_prefix)


def _detect_heading(line: str, heading_max_chars: int, context_prefix: str) -> _Heading | None:
    if len(line) > heading_max_chars or "\n" in line:
        return None
    if _LIST_ITEM_RE.match(line) or _is_context_line(line, context_prefix):
        return None

    numbered = _NUMBERED_HEADING_RE.match(line)
    if numbered and not line.rstrip().endswith((";", ",")):
        return _Heading("H1", numbered.group(1))

    letters = [char for char in line if char.isalpha()]
    if len(letters) >= 3 and all(char.isupper() for char in letters):
        return _Heading("H2", None)

    if line.startswith("#"):
        # Номер в Markdown участвует в иерархии так же, как номер H1.
        markdown_text = line.lstrip("#").lstrip()
        markdown_number = _NUMBERED_HEADING_RE.match(markdown_text)
        number = None
        if markdown_number and not markdown_text.rstrip().endswith((";", ",")):
            number = markdown_number.group(1)
        return _Heading("H3", number)
    return None


def _paragraphs(
    source: str,
    *,
    heading_max_chars: int,
    context_prefix: str,
) -> list[_Paragraph]:
    """Возвращает абзацы без разделителей, с offsets в кодовых точках."""
    result: list[_Paragraph] = []
    paragraph_start: int | None = None
    line_start = 0

    for line in source.splitlines(keepends=True):
        content_end = line_start + len(line.rstrip("\r\n"))
        content = source[line_start:content_end]
        if content.strip():
            if paragraph_start is None:
                paragraph_start = line_start
        elif paragraph_start is not None:
            text = source[paragraph_start:previous_content_end]
            result.append(
                _Paragraph(
                    paragraph_start,
                    previous_content_end,
                    text,
                    _detect_heading(text, heading_max_chars, context_prefix),
                )
            )
            paragraph_start = None
        previous_content_end = content_end
        line_start += len(line)

    if paragraph_start is not None:
        text = source[paragraph_start:previous_content_end]
        result.append(
            _Paragraph(
                paragraph_start,
                previous_content_end,
                text,
                _detect_heading(text, heading_max_chars, context_prefix),
            )
        )
    return result


def _heading_blocks(paragraphs: list[_Paragraph]) -> list[_HeadingBlock]:
    blocks: list[_HeadingBlock] = []
    index = 0
    while index < len(paragraphs):
        if paragraphs[index].heading is None:
            index += 1
            continue
        first = index
        index += 1
        while index < len(paragraphs) and paragraphs[index].heading is not None:
            index += 1
        blocks.append(_HeadingBlock(first, index))
    return blocks


def _context_path(
    paragraphs: list[_Paragraph],
    body_first: int,
    body_end: int,
    context_prefix: str,
) -> str | None:
    """Читает подсказку только до первого содержательного абзаца тела."""
    for paragraph in paragraphs[body_first:body_end]:
        first_line = paragraph.text.splitlines()[0]
        if _is_context_line(first_line, context_prefix):
            return first_line[len(context_prefix) :].strip()
        # Непустой абзац без начальной строки контекста — первый абзац тела.
        return None
    return None


def _trimmed_end(source: str, end: int) -> int:
    while end > 0 and source[end - 1].isspace():
        end -= 1
    return end


def _first_nonspace(source: str, start: int, end: int) -> int:
    while start < end and source[start].isspace():
        start += 1
    return start


def _numbered_path(
    number: str,
    title: str,
    known_paths: dict[str, str],
) -> str:
    components = number.split(".")
    parent_path = ""
    for length in range(len(components) - 1, 0, -1):
        candidate = ".".join(components[:length])
        if candidate in known_paths:
            parent_path = known_paths[candidate]
            break
    return f"{parent_path} › {title}" if parent_path else title


def _new_section(
    source: str,
    *,
    source_path: str,
    section_no: int,
    section_kind: str,
    section_path: str,
    section_title: str,
    char_start: int,
    char_end: int,
    heading_block: str,
    duplicates: dict[str, int],
) -> DocumentSection:
    base_id = base_chunk_id(source_path, heading_block)[:12]
    duplicates[base_id] = duplicates.get(base_id, 0) + 1
    occurrence = duplicates[base_id]
    section_id = base_id if occurrence == 1 else f"{base_id}-{occurrence}"
    normalized = normalize_chunk_text(source[char_start:char_end])
    return DocumentSection(
        section_id=section_id,
        section_no=section_no,
        section_kind=section_kind,
        section_path=section_path,
        section_title=section_title,
        char_start=char_start,
        char_end=char_end,
        norm_sha256=hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
    )


def parse_canonical_sections(
    source: str,
    *,
    source_path: str,
    heading_max_chars: int = DEFAULT_HEADING_MAX_CHARS,
    section_context_prefix: str = DEFAULT_SECTION_CONTEXT_PREFIX,
) -> list[DocumentSection]:
    """Выделяет преамбулу и разделы, проверяя покрытие непробельного текста."""
    if heading_max_chars <= 0:
        raise ValueError("heading_max_chars должен быть положительным")
    # base_chunk_id выполняет ту же проверку source_path, что и базовый chunker.
    base_chunk_id(source_path, "")
    normalized_path = PurePosixPath(source_path.replace("\\", "/")).as_posix()

    paragraphs = _paragraphs(
        source,
        heading_max_chars=heading_max_chars,
        context_prefix=section_context_prefix,
    )
    blocks = _heading_blocks(paragraphs)
    duplicates: dict[str, int] = {}
    sections: list[DocumentSection] = []

    if not blocks:
        if source.strip():
            start = _first_nonspace(source, 0, len(source))
            sections.append(
                _new_section(
                    source,
                    source_path=normalized_path,
                    section_no=0,
                    section_kind="preamble",
                    section_path=PREAMBLE_TITLE,
                    section_title=PREAMBLE_TITLE,
                    char_start=start,
                    char_end=_trimmed_end(source, len(source)),
                    heading_block="",
                    duplicates=duplicates,
                )
            )
        return sections

    first_block = blocks[0]
    first_heading = paragraphs[first_block.first]
    if source[: first_heading.start].strip():
        preamble_end = _trimmed_end(source, first_heading.start)
        preamble_start = _first_nonspace(source, 0, preamble_end)
        sections.append(
            _new_section(
                source,
                source_path=normalized_path,
                section_no=0,
                section_kind="preamble",
                section_path=PREAMBLE_TITLE,
                section_title=PREAMBLE_TITLE,
                char_start=preamble_start,
                char_end=preamble_end,
                heading_block="",
                duplicates=duplicates,
            )
        )

    known_numbered_paths: dict[str, str] = {}
    last_numbered_path = ""

    for block_index, block in enumerate(blocks):
        block_paragraphs = paragraphs[block.first : block.end]
        last_heading = block_paragraphs[-1]
        fallback_path = ""
        for paragraph in block_paragraphs:
            heading = paragraph.heading
            assert heading is not None
            if heading.number is not None:
                fallback_path = _numbered_path(
                    heading.number, paragraph.text, known_numbered_paths
                )
                known_numbered_paths[heading.number] = fallback_path
                last_numbered_path = fallback_path
            else:
                fallback_path = (
                    f"{last_numbered_path} › {paragraph.text}"
                    if last_numbered_path
                    else paragraph.text
                )

        body_end = blocks[block_index + 1].first if block_index + 1 < len(blocks) else len(paragraphs)
        if block.end >= body_end:
            raise ChunkingError(
                f"Раздел с заголовком {last_heading.text!r} не содержит тела"
            )

        # Строки контекста являются служебной частью раздела, но не его телом.
        has_body = any(
            not all(
                _is_context_line(line, section_context_prefix)
                for line in paragraph.text.splitlines()
            )
            for paragraph in paragraphs[block.end:body_end]
        )
        if not has_body:
            raise ChunkingError(
                f"Раздел с заголовком {last_heading.text!r} не содержит тела"
            )

        context_path = _context_path(
            paragraphs,
            block.end,
            body_end,
            section_context_prefix,
        )
        section_end = (
            paragraphs[blocks[block_index + 1].first].start
            if block_index + 1 < len(blocks)
            else len(source)
        )
        sections.append(
            _new_section(
                source,
                source_path=normalized_path,
                section_no=len(sections),
                section_kind="section",
                section_path=context_path if context_path is not None else fallback_path,
                section_title=last_heading.text,
                char_start=paragraphs[block.first].start,
                char_end=_trimmed_end(source, section_end),
                heading_block=source[paragraphs[block.first].start : last_heading.end],
                duplicates=duplicates,
            )
        )

    cursor = 0
    for section in sections:
        if section.char_start < cursor or source[cursor : section.char_start].strip():
            raise ChunkingError("Разделы пересекаются или не покрывают исходный текст")
        cursor = section.char_end
    if source[cursor:].strip():
        raise ChunkingError("Разделы не покрывают весь непробельный исходный текст")
    return sections


def _raw_chunks_without_min_length(
    text: str, chunk_size: int, overlap: int
) -> list[str]:
    """Точные границы legacy chunker, но без отбрасывания частей короче 50."""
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
    return chunks


def _locate_raw_parts(
    source: str,
    section: DocumentSection,
    raw_chunks: list[str],
) -> Iterator[_RawPart]:
    section_text = source[section.char_start : section.char_end]
    normalized_source, source_offsets = _normalized_source_with_offsets(section_text)
    search_from = 0

    for part_index, raw_chunk in enumerate(raw_chunks, 1):
        normalized_chunk = normalize_chunk_text(raw_chunk)
        normalized_start = normalized_source.find(normalized_chunk, search_from)
        if normalized_start < 0:
            raise ChunkingError(
                f"Не удалось сопоставить часть {part_index} раздела {section.section_id}"
            )
        normalized_end = normalized_start + len(normalized_chunk)
        if not normalized_chunk or normalized_end - 1 >= len(source_offsets):
            raise ChunkingError(
                f"Пустая или некорректная часть {part_index} раздела {section.section_id}"
            )
        char_start = section.char_start + source_offsets[normalized_start]
        char_end = section.char_start + source_offsets[normalized_end - 1] + 1
        original_text = source[char_start:char_end]
        if normalize_chunk_text(original_text) != normalized_chunk:
            raise ChunkingError(
                f"Нарушено отображение offsets части {part_index} раздела {section.section_id}"
            )
        yield _RawPart(char_start, char_end, original_text)
        search_from = normalized_start + 1


def _validate_section_parts(
    source: str, section: DocumentSection, parts: list[_RawPart]
) -> None:
    if not parts:
        raise ChunkingError(f"Раздел {section.section_id} не дал ни одной части")
    if parts[0].char_start != section.char_start or parts[-1].char_end != section.char_end:
        raise ChunkingError(f"Части не покрывают границы раздела {section.section_id}")

    assembled = parts[0].text
    previous_end = parts[0].char_end
    for part in parts[1:]:
        if part.char_start < section.char_start or part.char_end > section.char_end:
            raise ChunkingError(f"Часть пересекает границу раздела {section.section_id}")
        if part.char_start < previous_end:
            if part.char_end <= previous_end:
                raise ChunkingError(f"Части раздела {section.section_id} не продвигаются вперёд")
            assembled += part.text[previous_end - part.char_start :]
        else:
            gap = source[previous_end : part.char_start]
            if gap.strip():
                raise ChunkingError(f"Между частями раздела {section.section_id} потерян текст")
            assembled += gap + part.text
        previous_end = part.char_end

    original = source[section.char_start : section.char_end]
    if assembled != original:
        raise ChunkingError(f"Сборка частей не воспроизводит раздел {section.section_id}")
    assembled_hash = hashlib.sha256(
        normalize_chunk_text(assembled).encode("utf-8")
    ).hexdigest()
    if assembled_hash != section.norm_sha256:
        raise ChunkingError(f"Не совпала контрольная сумма раздела {section.section_id}")


def chunk_canonical_sections(
    source: str,
    *,
    source_path: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
    heading_max_chars: int = DEFAULT_HEADING_MAX_CHARS,
    section_context_prefix: str = DEFAULT_SECTION_CONTEXT_PREFIX,
) -> list[SectionChunk]:
    """Нарезает разделы независимо и возвращает части с абсолютными offsets."""
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Требуется chunk_size > 0 и 0 <= overlap < chunk_size")
    sections = parse_canonical_sections(
        source,
        source_path=source_path,
        heading_max_chars=heading_max_chars,
        section_context_prefix=section_context_prefix,
    )
    normalized_path = PurePosixPath(source_path.replace("\\", "/")).as_posix()
    duplicates: dict[str, int] = {}
    result: list[SectionChunk] = []

    for section in sections:
        section_text = source[section.char_start : section.char_end]
        raw_chunks = _raw_chunks_without_min_length(section_text, chunk_size, overlap)
        parts = list(_locate_raw_parts(source, section, raw_chunks))
        _validate_section_parts(source, section, parts)
        parts_total = len(parts)

        for part_no, part in enumerate(parts, 1):
            base_id = base_chunk_id(normalized_path, part.text)
            duplicates[base_id] = duplicates.get(base_id, 0) + 1
            occurrence = duplicates[base_id]
            chunk_id = base_id if occurrence == 1 else f"{base_id}-{occurrence}"
            embedding_text = (
                part.text
                if part_no == 1
                else section.section_path + "\n\n" + part.text
            )
            result.append(
                SectionChunk(
                    chunk_id=chunk_id,
                    position=len(result),
                    source_path=normalized_path,
                    char_start=part.char_start,
                    char_end=part.char_end,
                    text=part.text,
                    text_sha256=hashlib.sha256(part.text.encode("utf-8")).hexdigest(),
                    section_id=section.section_id,
                    section_no=section.section_no,
                    section_part_no=part_no,
                    section_parts_total=parts_total,
                    section_char_start=section.char_start,
                    section_char_end=section.char_end,
                    section_norm_sha256=section.norm_sha256,
                    section_path=section.section_path,
                    section_kind=section.section_kind,
                    embedding_text=embedding_text,
                    embedding_text_sha256=hashlib.sha256(
                        embedding_text.encode("utf-8")
                    ).hexdigest(),
                )
            )
    return result


# Короткое имя для интеграции; алгоритм всегда принимает канонический исходник 6.1.
chunk_sections = chunk_canonical_sections

__all__ = [
    "ChunkingError",
    "DocumentSection",
    "SectionChunk",
    "chunk_canonical_sections",
    "chunk_sections",
    "parse_canonical_sections",
]
