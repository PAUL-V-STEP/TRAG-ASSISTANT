"""Нарезка подготовленного текста двумя способами."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from trag_prep.errors import PrepError

_SENTENCE_RE = re.compile(r".+?(?:[.!?…](?:\s+|$)|$)", re.S)


def validate_chunking(settings: dict[str, Any]) -> None:
    size = int(settings["size"])
    overlap = int(settings["overlap"])
    if not 200 <= size <= 2000:
        raise PrepError("Размер чанка вне допустимого.", str(size), "указать размер от 200 до 2000")
    if overlap < 0 or overlap > size // 2:
        raise PrepError(
            "Перекрытие больше половины размера.",
            str(overlap),
            f"указать не более {size // 2}",
        )
    if settings.get("mode") not in {"sections", "continuous"}:
        raise PrepError("Неизвестный способ нарезки.", str(settings.get("mode")), "выбрать sections или continuous")
    if settings.get("mode") == "sections" and overlap != 0:
        raise PrepError(
            "В нарезке по разделам перекрытие равно 0.",
            str(overlap),
            "указать 0 или выбрать сплошной текст",
        )
    if settings.get("split_at") not in {"paragraph", "sentence", "word"}:
        raise PrepError("Неизвестная граница нарезки.", str(settings.get("split_at")), "выбрать paragraph, sentence или word")
    if settings.get("overlap_start") not in {"sentence", "word"}:
        raise PrepError("Неизвестное начало повтора.", str(settings.get("overlap_start")), "выбрать sentence или word")


def chunk_kb(kb_text: str, sections: list[dict[str, Any]], settings: dict[str, Any]) -> list[dict[str, Any]]:
    validate_chunking(settings)
    mode = settings["mode"]
    chunks: list[dict[str, Any]] = []
    if mode == "sections":
        for section in sections:
            text = _section_text(section)
            start = kb_text.find(text)
            pieces = _section_pieces(section, settings) if _has_table(section) else _split_text(
                text, settings, hard_limit=settings["split_at"] == "word"
            )
            for index, piece in enumerate(pieces, start=1):
                chunks.append(
                    _chunk_row(
                        piece,
                        position=len(chunks),
                        section_numbers=[section["number"]] if section["number"] else [],
                        part=index,
                        parts=len(pieces),
                        base=start if start >= 0 else 0,
                        source_ids=_ids_for_piece(section, piece),
                    )
                )
    else:
        pieces = _split_continuous(kb_text.strip(), settings)
        for piece in pieces:
            numbers = _sections_in_piece(piece, sections, kb_text)
            chunks.append(
                _chunk_row(
                    piece,
                    position=len(chunks),
                    section_numbers=numbers,
                    part=1,
                    parts=1,
                    base=0,
                    source_ids=_ids_for_continuous(piece, sections),
                )
            )
    _add_neighbours(chunks)
    return chunks


def covers_text(text: str, chunks: list[dict[str, Any]]) -> bool:
    """Проверяет, что тела чанков без повтора покрывают текст без дыр."""
    if not text:
        return True
    covered = [False] * len(text)
    cursor = 0
    for chunk in chunks:
        body = chunk["text"][len(chunk.get("overlap") or ""):]
        start = text.find(body, cursor)
        if start < 0:
            start = text.find(body)
        if start < 0:
            cursor = _cover_lines(text, body, covered, cursor)
            continue
        for index in range(start, min(len(text), start + len(body))):
            covered[index] = True
        cursor = max(cursor, start + len(body))
    return all(flag or text[index].isspace() for index, flag in enumerate(covered))


def chunk_warnings(chunks: list[dict[str, Any]], settings: dict[str, Any]) -> list[dict[str, str]]:
    warnings: list[dict[str, str]] = []
    short = int(settings.get("warn_short") or 0)
    for chunk in chunks:
        if short and len(chunk["text"]) < short:
            warnings.append({"position": str(chunk["position"]), "reason": "короткий чанк"})
        if len(chunk["text"]) > int(settings["size"]):
            warnings.append({"position": str(chunk["position"]), "reason": "длиннее размера"})
        if settings.get("warn_word_break") and chunk.get("word_break"):
            warnings.append({"position": str(chunk["position"]), "reason": "повтор начат с середины слова"})
        if len(chunk.get("sections") or []) > 1:
            warnings.append({"position": str(chunk["position"]), "reason": "несколько разделов"})
    return warnings


def _cover_lines(text: str, body: str, covered: list[bool], cursor: int) -> int:
    for line in body.splitlines():
        if not line.strip():
            continue
        start_at = 0 if line.startswith("Поля таблицы:") else cursor
        found = text.find(line, start_at)
        if found < 0:
            continue
        for index in range(found, min(len(text), found + len(line))):
            covered[index] = True
        if not line.startswith("Поля таблицы:"):
            cursor = max(cursor, found + len(line))
    return cursor


def _split_continuous(text: str, settings: dict[str, Any]) -> list[dict[str, Any]]:
    pieces: list[dict[str, Any]] = []
    plain: list[str] = []

    def flush() -> None:
        if not plain:
            return
        pieces.extend(_split_text("\n\n".join(plain), settings, hard_limit=settings["split_at"] == "word"))
        plain.clear()

    for block in text.split("\n\n"):
        item = block.strip()
        if not item:
            continue
        if item.startswith("Поля таблицы:") or ("\n" in item and " | " in item):
            flush()
            for part in split_table_text(item, int(settings["size"])):
                pieces.append({"text": part, "word_break": False, "overlap": "", "start": 0, "end": len(part)})
            continue
        plain.append(item)
    flush()
    return pieces


def split_table_text(text: str, size: int) -> list[str]:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return []
    fields = lines[0] if lines[0].startswith("Поля таблицы:") else ""
    rows = lines[1:] if fields else lines
    header = [rows[0]] if fields and rows else []
    data = rows[1:] if header else rows
    if not data:
        return ["\n".join(line for line in [fields, *header] if line)]
    chunks: list[list[str]] = []
    current: list[str] = []

    def render(data_rows: list[str], *, with_header: bool) -> str:
        parts = [fields] if fields else []
        if with_header:
            parts.extend(header)
        parts.extend(data_rows)
        return "\n".join(part for part in parts if part)

    for row in data:
        if current and len(render(current + [row], with_header=not chunks)) > size:
            chunks.append(current)
            current = [row]
            continue
        current.append(row)
    if current:
        chunks.append(current)
    return [render(rows_part, with_header=index == 0) for index, rows_part in enumerate(chunks)]


def _has_table(section: dict[str, Any]) -> bool:
    return any(item.get("kind") == "table" or str(item.get("text") or "").startswith("Поля таблицы:") for item in section.get("blocks") or [])


def _section_pieces(section: dict[str, Any], settings: dict[str, Any]) -> list[dict[str, Any]]:
    size = int(settings["size"])
    pieces: list[dict[str, Any]] = []
    plain: list[str] = []
    if section.get("heading"):
        plain.append(section["heading"])
    if section.get("context"):
        plain.append(section["context"])

    def flush() -> None:
        if not plain:
            return
        text = "\n\n".join(plain)
        pieces.extend(_split_text(text, settings, hard_limit=settings["split_at"] == "word"))
        plain.clear()

    for item in section.get("blocks") or []:
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        if item.get("kind") == "table" or text.startswith("Поля таблицы:"):
            flush()
            for part in split_table_text(text, size):
                pieces.append({"text": part, "word_break": False, "overlap": "", "start": 0, "end": len(part)})
            continue
        plain.append(text)
    flush()
    return pieces


def _section_text(section: dict[str, Any]) -> str:
    block = [section["heading"]]
    if section.get("context"):
        block.append(section["context"])
    for item in section["blocks"]:
        text = item["text"].strip()
        if text:
            block.append(text)
    return "\n\n".join(block)


def _split_text(text: str, settings: dict[str, Any], *, hard_limit: bool) -> list[dict[str, Any]]:
    if not text:
        return []
    units = _unit_spans(text, "word" if hard_limit else settings["split_at"])
    size = int(settings["size"])
    overlap = int(settings["overlap"])
    pieces: list[dict[str, Any]] = []
    cursor = 0
    while cursor < len(units):
        start = units[cursor][0]
        end = units[cursor][1]
        cursor += 1
        while cursor < len(units) and units[cursor][1] - start <= size:
            end = units[cursor][1]
            cursor += 1
        if hard_limit and end - start > size:
            end = start + size
            while cursor < len(units) and units[cursor][0] < end:
                if units[cursor][1] <= end:
                    cursor += 1
                else:
                    break
        body = text[start:end]
        prefix = ""
        word_break = False
        if pieces and overlap:
            prefix, word_break = _overlap_prefix(text[pieces[-1]["start"]:pieces[-1]["end"]], overlap, settings["overlap_start"])
        pieces.append(
            {
                "text": prefix + body,
                "word_break": word_break,
                "overlap": prefix,
                "start": start,
                "end": end,
            }
        )
    return pieces


def _unit_spans(text: str, split_at: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    if split_at == "word":
        for match in re.finditer(r"\S+\s*", text):
            spans.append((match.start(), match.end()))
    elif split_at == "paragraph":
        start = 0
        for match in re.finditer(r"\n\n", text):
            spans.append((start, match.end()))
            start = match.end()
        if start < len(text):
            spans.append((start, len(text)))
    else:
        for match in _SENTENCE_RE.finditer(text):
            if match.group(0):
                spans.append((match.start(), match.end()))
    if not spans:
        spans.append((0, len(text)))
    if spans[-1][1] < len(text):
        spans.append((spans[-1][1], len(text)))
    return spans


def _units(text: str, split_at: str) -> list[str]:
    if split_at == "word":
        return re.findall(r"\S+\s*", text)
    if split_at == "paragraph":
        parts = re.split(r"(\n\n)", text)
        units: list[str] = []
        buf = ""
        for part in parts:
            buf += part
            if part == "\n\n":
                units.append(buf)
                buf = ""
        if buf:
            units.append(buf)
        return units or [text]
    found = [match.group(0) for match in _SENTENCE_RE.finditer(text) if match.group(0)]
    return found or [text]


def _overlap_prefix(previous: str, overlap: int, start: str) -> tuple[str, bool]:
    if overlap <= 0 or not previous:
        return "", False
    begin = max(0, len(previous) - overlap)
    word_break = begin > 0 and not previous[begin - 1].isspace() and not previous[begin].isspace()
    if start == "word":
        while begin > 0 and not previous[begin - 1].isspace():
            begin -= 1
        word_break = False
    elif start == "sentence":
        cut = max(previous.rfind(". ", 0, begin + 1), previous.rfind(".\n", 0, begin + 1))
        if cut >= 0:
            begin = cut + 1
            while begin < len(previous) and previous[begin].isspace():
                begin += 1
        word_break = begin > 0 and not previous[begin - 1].isspace() and not previous[begin].isspace()
    prefix = previous[begin:]
    if prefix and not prefix.endswith((" ", "\n")) and not previous.endswith(prefix):
        prefix += " "
    return prefix, word_break


def _chunk_row(
    piece: dict[str, Any],
    *,
    position: int,
    section_numbers: list[str],
    part: int,
    parts: int,
    base: int,
    source_ids: list[str],
) -> dict[str, Any]:
    text = piece["text"]
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return {
        "chunk_id": digest[:16],
        "position": position,
        "text": text,
        "char_start": base,
        "char_end": base + len(text),
        "sha256": digest,
        "sections": section_numbers,
        "part": part,
        "parts": parts,
        "source_ids": source_ids,
        "overlap": piece.get("overlap") or "",
        "word_break": bool(piece.get("word_break")),
    }


def _ids_for_piece(section: dict[str, Any], piece: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    body = piece["text"]
    if section.get("heading") and section["heading"] in body:
        ids.extend(section.get("source_ids") or [])
    if section.get("context") and section["context"] in body:
        ids.append("context")
    for item in section["blocks"]:
        if item["text"] and item["text"] in body:
            ids.extend(item["source_ids"])
    # overlap may hide the only source; keep section ids rather than an empty link
    if not ids:
        ids.extend(section.get("source_ids") or ["heading"])
    return list(dict.fromkeys(ids))


def _ids_for_continuous(piece: dict[str, Any], sections: list[dict[str, Any]]) -> list[str]:
    ids: list[str] = []
    for section in sections:
        ids.extend(_ids_for_piece(section, piece))
    return list(dict.fromkeys(ids)) or ["heading"]


def _sections_in_piece(piece: dict[str, Any], sections: list[dict[str, Any]], kb_text: str) -> list[str]:
    body = piece["text"][len(piece.get("overlap") or ""):]
    start = kb_text.find(body) if body else -1
    if start < 0:
        return _sections_by_text(piece, sections)
    end = start + len(body)
    prefix = piece.get("overlap") or ""
    if prefix and start >= len(prefix) and kb_text[start - len(prefix):start] == prefix:
        start -= len(prefix)
    found: list[str] = []
    cursor = 0
    for section in sections:
        number = section.get("number")
        text = _section_text(section)
        if not number or not text:
            continue
        place = kb_text.find(text, cursor)
        if place < 0:
            place = kb_text.find(text)
        if place < 0:
            continue
        cursor = place + len(text)
        if place < end and place + len(text) > start:
            found.append(number)
    return found


def _sections_by_text(piece: dict[str, Any], sections: list[dict[str, Any]]) -> list[str]:
    found: list[str] = []
    text = piece["text"]
    for section in sections:
        marker = section.get("heading") or ""
        if marker and marker in text and section.get("number"):
            found.append(section["number"])
    return found


def _add_neighbours(chunks: list[dict[str, Any]]) -> None:
    for index, chunk in enumerate(chunks):
        chunk["prev"] = chunks[index - 1]["chunk_id"] if index else None
        chunk["next"] = chunks[index + 1]["chunk_id"] if index + 1 < len(chunks) else None


def metadata_for(chunk: dict[str, Any], chunks: list[dict[str, Any]], settings: dict[str, Any], document: dict[str, Any]) -> dict[str, Any]:
    meta = {
        "chunk_id": chunk["chunk_id"],
        "position": chunk["position"],
        "char_start": chunk["char_start"],
        "char_end": chunk["char_end"],
        "sha256": chunk["sha256"],
        "section": (chunk.get("sections") or [""])[0],
        "sections": json.dumps(chunk.get("sections") or [], ensure_ascii=False),
        "part": chunk.get("part"),
        "parts": chunk.get("parts"),
    }
    groups = settings.get("metadata") or {}
    if not groups.get("enabled", True):
        return meta
    if groups.get("neighbours", True):
        meta["prev_chunk_id"] = chunk.get("prev")
        meta["next_chunk_id"] = chunk.get("next")
    if groups.get("section_chunks", True):
        same = [row["chunk_id"] for row in chunks if row.get("sections") == chunk.get("sections")]
        meta["section_chunk_ids"] = json.dumps(same, ensure_ascii=False)
    if groups.get("paragraph_chunks", True):
        meta["source_ids"] = json.dumps(chunk.get("source_ids") or [], ensure_ascii=False)
    if groups.get("document", True):
        meta["document_id"] = document.get("id")
        meta["designation"] = document.get("designation")
        meta["profile"] = document.get("profile")
    return meta
