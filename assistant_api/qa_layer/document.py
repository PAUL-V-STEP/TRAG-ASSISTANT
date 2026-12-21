"""Опорные части руководства для Q-A validation и review hashes."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass

from assistant_api.qa_layer.loader import fact_norm


_HEADING_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+\S")
_GENERAL_RE = re.compile(r"^Раздел\s+(\d+)\.\s+Общие положения$")
_GLOSSARY_PREFIX = "Глоссарий: "


@dataclass(frozen=True)
class NumberedHeading:
    number: str
    start: int
    line_end: int

    @property
    def level(self) -> int:
        return self.number.count(".") + 1


@dataclass
class DocumentParts:
    text: str
    headings: list[NumberedHeading]
    parts: dict[str, str]
    validation_text: dict[str, str]
    glossary_definitions: dict[str, str]
    glossary_nondefinitions: dict[str, str]

    @classmethod
    def parse(cls, source: str) -> "DocumentParts":
        text = canonical_source(source)
        headings = _numbered_headings(text)
        parts: dict[str, str] = {}
        validation_text: dict[str, str] = {}
        for i, heading in enumerate(headings):
            end = len(text)
            for following in headings[i + 1 :]:
                if following.level <= heading.level:
                    end = following.start
                    break
            parts[heading.number] = text[heading.start:end]
            validation_text[heading.number] = parts[heading.number]

        for i, heading in enumerate(headings):
            if heading.level != 1:
                continue
            body_start = heading.line_end
            body_end = len(text)
            for following in headings[i + 1 :]:
                body_end = following.start
                break
            body = text[body_start:body_end]
            general_key = f"Раздел {heading.number}. Общие положения"
            general = body.strip()
            if general:
                parts[general_key] = general
                validation_text[general_key] = general

        definitions: dict[str, str] = {}
        nondefinitions: dict[str, str] = {}
        for line in text.splitlines():
            if not line.startswith("[глоссарий]"):
                continue
            entry = line.strip()
            body = entry[len("[глоссарий]") :].strip()
            if "—" in body:
                term, rest = body.split("—", 1)
            elif " - " in body:
                term, rest = body.split(" - ", 1)
            else:
                continue
            term = term.strip()
            key = _GLOSSARY_PREFIX + term
            parts[key] = entry
            definition = rest.split("Синонимы и варианты запроса:", 1)[0].strip()
            remainder = rest.split("Синонимы и варианты запроса:", 1)
            nondefinition = remainder[1] if len(remainder) > 1 else ""
            definitions[key] = definition
            nondefinitions[key] = nondefinition.strip()
            validation_text[key] = definition
        return cls(
            text=text,
            headings=headings,
            parts=parts,
            validation_text=validation_text or dict(parts),
            glossary_definitions=definitions,
            glossary_nondefinitions=nondefinitions,
        )

    def exists(self, source: str) -> bool:
        return source in self.parts

    def text_for(self, source: str) -> str:
        return self.validation_text.get(source, "")

    def hash_for(self, source: str) -> str | None:
        text = self.parts.get(source)
        if text is None:
            return None
        normalized = normalize_chunk_text(text)
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    def find_fact(self, value: str, source: list[str] | None = None) -> str | None:
        """Возвращает часть, где найден факт, в нормативном порядке подсказок."""
        needle = fact_norm(value)
        if not needle:
            return None
        if source:
            for key in source:
                if needle in fact_norm(self.text_for(key)):
                    return key
        for heading in self.headings:
            if needle in fact_norm(self.parts.get(heading.number, "")):
                return heading.number
        for key in sorted(self.parts):
            if key.startswith("Раздел ") and needle in fact_norm(self.parts[key]):
                return key
        for key in self.glossary_definitions:
            if needle in fact_norm(self.glossary_definitions[key]):
                return key
        for key, text in self.glossary_nondefinitions.items():
            if needle in fact_norm(text):
                return key + " (только синонимы/места встречаются)"
        return None


def canonical_source(source: str) -> str:
    normalized = source.replace("\r\n", "\n").replace("\r", "\n")
    return unicodedata.normalize("NFC", normalized)


def normalize_chunk_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def _numbered_headings(text: str) -> list[NumberedHeading]:
    result = []
    offset = 0
    for line in text.splitlines(keepends=True):
        content = line.rstrip("\n")
        if len(content) <= 120 and not content.endswith((";", ",")):
            match = _HEADING_RE.match(content)
            if match:
                result.append(NumberedHeading(match.group(1), offset, offset + len(content)))
        offset += len(line)
    return result


def source_hashes(sources: list[str], document: DocumentParts, *, existing_only=False) -> dict[str, str]:
    result = {}
    for source in sources:
        value = document.hash_for(source)
        if value is not None:
            result[source] = value
        elif not existing_only:
            result[source] = ""
    return result
