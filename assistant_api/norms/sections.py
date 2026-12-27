"""Разделы редакции. Идентификатор включает редакцию."""

from __future__ import annotations

import re
from dataclasses import dataclass

from assistant_api.norms.text import CONTEXT_PREFIX, sha256_text, working_text

_NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+\S")


@dataclass(frozen=True)
class Section:
    section_id: str
    revision_id: str
    title: str
    path: str
    start: int
    end: int
    text_sha256: str


def _heading_title(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or stripped.startswith(CONTEXT_PREFIX) or stripped.endswith((";", ",")):
        return None
    if _NUMBERED.match(stripped) and len(stripped) <= 120:
        return stripped
    letters = [char for char in stripped if char.isalpha()]
    if len(letters) >= 3 and all(char.isupper() for char in letters):
        return stripped
    return None


def split_sections(revision_id: str, source: str) -> list[Section]:
    text = working_text(source)
    lines = text.split("\n")
    offsets: list[int] = []
    cursor = 0
    for line in lines:
        offsets.append(cursor)
        cursor += len(line) + 1

    heads: list[tuple[int, str, str]] = []
    pending_path = ""
    for index, line in enumerate(lines):
        if line.startswith(CONTEXT_PREFIX):
            pending_path = line[len(CONTEXT_PREFIX) :].strip()
            continue
        title = _heading_title(line)
        if title:
            heads.append((offsets[index], title, pending_path or title))

    if not heads:
        body = text
        return [
            Section(
                section_id=f"{revision_id}:document",
                revision_id=revision_id,
                title="document",
                path="document",
                start=0,
                end=len(body),
                text_sha256=sha256_text(body),
            )
        ]

    sections: list[Section] = []
    for number, (start, title, path) in enumerate(heads):
        end = heads[number + 1][0] if number + 1 < len(heads) else len(text)
        chunk = text[start:end]
        sections.append(
            Section(
                section_id=f"{revision_id}:{number + 1}",
                revision_id=revision_id,
                title=title,
                path=path,
                start=start,
                end=end,
                text_sha256=sha256_text(chunk),
            )
        )
    return sections
