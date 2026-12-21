"""Ссылки на документы и разделы (ТЗ 6.10), без обращений к модели и сети."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from rapidfuzz import fuzz

from assistant_api.section_chunking import DocumentSection

REF_NOTICE_MAX = 2
REF_NOTICE_FALLBACK_RATIO = 80
REF_NOTICE_TEMPLATE = (
    "Примечание. Дополнительная информация может содержаться "
    "в документе «{title}», которого нет в моей базе знаний."
)
UNMAPPED_NOTICE_TEMPLATE = (
    "Руководство ссылается: «{ref_text}». Этого документа нет в моей базе "
    "знаний; дополнительная информация может содержаться в нём."
)
REF_MARKER_PROMPT_RULE = (
    "Если в ответе использована информация из предложения с меткой [Дn], "
    "поставь эту метку в конце соответствующего предложения ответа. "
    "Не пересказывай и не додумывай содержание документов Дn: их текста у тебя нет"
)

_ABSENCE_RE = re.compile(
    r"(?:документ\s+)?отсутствует\s+в\s+базе\s+знаний", re.IGNORECASE
)
_ABSENCE_PAREN_RE = re.compile(
    r"\(\s*[^()]*?(?:документ\s+)?отсутствует\s+в\s+базе\s+знаний[^()]*\)",
    re.IGNORECASE,
)
_EXTERNAL_INTRO_RE = re.compile(
    r"(?<!\w)(?:согласно|в\s+соответствии\s+с|по|см\.?)\s+",
    re.IGNORECASE,
)
_DOCUMENT_START_RE = re.compile(
    r"(?:руководств\w*|инструкци\w*|описани\w*|паспорт\w*|формуляр\w*|"
    r"ГОСТ\b|ОСТ\b|ТУ\b)",
    re.IGNORECASE,
)
_NUMBERED_HEADING_RE = re.compile(r"^(?:#+\s*)?(\d+(?:\.\d+)*)\.?(?:\s|$)")
_NUMBER = r"\d+(?:\.\d+)*"
_REFERENCE_RE = re.compile(
    r"(?<!\w)(?P<label>(?:см\.\s*)?(?:"
    r"пп?\.|пункт(?:ы|у|а)?|разд\.|раздел\w*|табл\.|таблиц\w*|"
    r"прил\.|приложени\w*|рис\.)|см\.)"
    r"\s*(?P<number>" + _NUMBER + r"(?:\s*[–—-]\s*" + _NUMBER + r")?)",
    re.IGNORECASE,
)
_MARKER_RE = re.compile(r"\[Д(\d+)\]")
_STOP_WORDS = {
    "согласно",
    "соответствии",
    "см",
    "по",
    "для",
    "и",
    "в",
    "на",
    "к",
    "с",
}
_HYPHENS = "-‐‑‒–—−"
_DRAFT_VALUES = {"", "draft", "draft-ai"}


@dataclass(frozen=True)
class CatalogDocument:
    doc_id: str
    title: str
    status: str = "missing"
    aliases: tuple[str, ...] = ()
    verified_by: str | None = None
    target_section_id: str | None = None
    target_source_path: str | None = None
    target_heading: str | None = None

    @property
    def usable_for_notice(self) -> bool:
        return (
            self.status == "missing"
            and bool(self.title)
            and self.verified_by is not None
            and str(self.verified_by) not in _DRAFT_VALUES
        )


@dataclass(frozen=True)
class CatalogOverride:
    ref_key: str
    doc_id: str
    section_path_contains: str | None = None
    section_id: str | None = None
    section_id_contains: str | None = None

    def matches(self, *, section_path: str, section_id: str) -> bool:
        if self.section_path_contains is not None and self.section_path_contains not in section_path:
            return False
        if self.section_id is not None and self.section_id != section_id:
            return False
        if self.section_id_contains is not None and self.section_id_contains not in section_id:
            return False
        return True


@dataclass(frozen=True)
class CatalogMatch:
    doc_id: str
    map_source: str
    document: CatalogDocument


@dataclass
class ReferenceCatalog:
    """Детерминированный каталог; нечёткое сравнение здесь не используется."""

    abbreviations: dict[str, str] = field(default_factory=dict)
    transliteration: dict[str, str] = field(default_factory=dict)
    documents: tuple[CatalogDocument, ...] = ()
    overrides: tuple[CatalogOverride, ...] = ()
    _by_id: dict[str, CatalogDocument] = field(init=False, repr=False)
    _key_index: dict[str, tuple[tuple[str, str], ...]] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._by_id = {document.doc_id: document for document in self.documents}
        candidates: dict[str, list[tuple[str, str]]] = {}
        for document in self.documents:
            for map_source, titles in (("title", (document.title,)), ("alias", document.aliases)):
                for title in titles:
                    key = make_ref_key(title, catalog=self)
                    if not key:
                        continue
                    entries = candidates.setdefault(key, [])
                    if (document.doc_id, map_source) not in entries:
                        entries.append((document.doc_id, map_source))
        self._key_index = {key: tuple(value) for key, value in candidates.items()}

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any] | None) -> "ReferenceCatalog":
        data = data or {}
        documents = tuple(
            CatalogDocument(
                doc_id=str(row["doc_id"]),
                title=str(row.get("title") or ""),
                status=str(row.get("status") or "missing"),
                aliases=tuple(str(value) for value in (row.get("aliases") or [])),
                verified_by=(None if row.get("verified_by") is None else str(row["verified_by"])),
                target_section_id=row.get("target_section_id"),
                target_source_path=row.get("target_source_path"),
                target_heading=row.get("target_heading"),
            )
            for row in (data.get("documents") or [])
            if isinstance(row, Mapping) and row.get("doc_id")
        )
        abbreviations = {
            str(key): str(value) for key, value in (data.get("abbreviations") or {}).items()
        }
        transliteration = {
            str(key): str(value) for key, value in (data.get("transliteration") or {}).items()
        }
        overrides = tuple(
            CatalogOverride(
                ref_key=_make_ref_key(
                    str(row.get("ref_key") or ""), abbreviations, transliteration
                ),
                doc_id=str(row["doc_id"]),
                section_path_contains=row.get("section_path_contains"),
                section_id=row.get("section_id"),
                section_id_contains=row.get("section_id_contains"),
            )
            for row in (data.get("overrides") or [])
            if isinstance(row, Mapping) and row.get("doc_id") and row.get("ref_key")
        )
        return cls(abbreviations, transliteration, documents, overrides)

    def get(self, doc_id: str | None) -> CatalogDocument | None:
        return self._by_id.get(doc_id) if doc_id else None

    def match(
        self,
        ref_key: str,
        *,
        section_path: str = "",
        section_id: str = "",
    ) -> CatalogMatch | None:
        """Сначала title/alias, затем override; неоднозначность остаётся несопоставленной."""
        exact = self._key_index.get(ref_key, ())
        by_document: dict[str, str] = {}
        for doc_id, map_source in exact:
            if doc_id not in by_document or map_source == "title":
                by_document[doc_id] = map_source
        if len(by_document) == 1:
            doc_id, map_source = next(iter(by_document.items()))
            return CatalogMatch(doc_id, map_source, self._by_id[doc_id])

        override_ids: list[str] = []
        for override in self.overrides:
            if (
                override.ref_key == ref_key
                and override.doc_id in self._by_id
                and override.matches(section_path=section_path, section_id=section_id)
                and override.doc_id not in override_ids
            ):
                override_ids.append(override.doc_id)
        if len(override_ids) == 1:
            doc_id = override_ids[0]
            return CatalogMatch(doc_id, "override", self._by_id[doc_id])
        return None


def load_reference_catalog(path: str | Path | None = None) -> ReferenceCatalog:
    """Загружает missing_docs.yaml; отсутствующий необязательный файл равен пустому каталогу."""
    if path is None:
        return ReferenceCatalog()
    catalog_path = Path(path)
    if not catalog_path.exists():
        return ReferenceCatalog()
    data = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, Mapping):
        raise ValueError("missing_docs.yaml должен содержать YAML-объект")
    return ReferenceCatalog.from_mapping(data)


def _as_catalog(catalog: ReferenceCatalog | Mapping[str, Any] | None) -> ReferenceCatalog:
    if isinstance(catalog, ReferenceCatalog):
        return catalog
    if isinstance(catalog, Mapping) or catalog is None:
        return ReferenceCatalog.from_mapping(catalog)
    raise TypeError("catalog должен быть ReferenceCatalog, mapping или None")


def _normalize_words(text: str) -> str:
    text = text.lower().replace("ё", "е")
    # Уточнение после ';' вроде 'приложение 3 отсутствует...' не входит в название.
    text = re.sub(
        r";\s*[^();]*?(?:документ\s+)?отсутствует\s+в\s+базе\s+знаний[^();]*",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = _ABSENCE_PAREN_RE.sub(" ", text)
    text = _ABSENCE_RE.sub(" ", text)
    result: list[str] = []
    for index, char in enumerate(text):
        if char in _HYPHENS:
            result.append(" ")
        elif char.isalnum() or char.isspace() or char == "_":
            result.append(char)
        elif (
            char == "."
            and index > 0
            and index + 1 < len(text)
            and text[index - 1].isdigit()
            and text[index + 1].isdigit()
        ):
            result.append(char)
        # Кавычки, скобки и остальная пунктуация удаляются без добавления пробела.
    return " ".join("".join(result).split())


def _replace_phrases(text: str, replacements: Mapping[str, str]) -> str:
    normalized = [(_normalize_words(str(key)), _normalize_words(str(value)), order) for order, (key, value) in enumerate(replacements.items())]
    normalized = [row for row in normalized if row[0]]
    # Python сохраняет порядок mapping: стабильная сортировка задаёт порядок каталога.
    normalized.sort(key=lambda row: -len(row[0].split()))
    for key, value, _ in normalized:
        text = re.sub(r"(?<!\w)" + re.escape(key) + r"(?!\w)", value, text)
    return " ".join(text.split())


def _make_ref_key(
    text: str,
    abbreviations: Mapping[str, str],
    transliteration: Mapping[str, str],
) -> str:
    normalized = _normalize_words(text)
    normalized = _replace_phrases(normalized, abbreviations)
    words = [
        word
        for word in normalized.split()
        if word not in _STOP_WORDS and not word.startswith("документ")
    ]
    normalized = " ".join(words)
    normalized = _replace_phrases(normalized, transliteration)
    result: list[str] = []
    for word in normalized.split():
        if any(char.isdigit() for char in word):
            result.append(word)
        else:
            letters = sum(char.isalpha() for char in word)
            result.append(word[:5] if letters > 5 else word)
    return " ".join(result)


def make_ref_key(
    text: str,
    *,
    catalog: ReferenceCatalog | Mapping[str, Any] | None = None,
    abbreviations: Mapping[str, str] | None = None,
) -> str:
    """Вычисляет ключ по 6.10.5 пп. 1–4, сохраняя порядок слов."""
    if abbreviations is not None:
        return _make_ref_key(text, abbreviations, {})
    resolved = _as_catalog(catalog)
    return _make_ref_key(text, resolved.abbreviations, resolved.transliteration)


@dataclass(frozen=True)
class ExtractedReference:
    ref_no: int
    section_id: str
    kind: str
    char_start: int
    char_end: int
    ref_text: str
    ref_key: str
    doc_id: str | None = None
    map_source: str = "none"
    target_section_id: str | None = None

    def notice_identity(self, index_version: str) -> str:
        if self.doc_id:
            return f"doc:{self.doc_id}"
        return f"ref:{index_version}:{self.ref_no}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "ref_no": self.ref_no,
            "section_id": self.section_id,
            "kind": self.kind,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "ref_text": self.ref_text,
            "ref_key": self.ref_key,
            "doc_id": self.doc_id,
            "map_source": self.map_source,
            "target_section_id": self.target_section_id,
        }


def _body_start(source: str, section: DocumentSection) -> int:
    if section.section_kind == "preamble":
        return section.char_start
    section_text = source[section.char_start : section.char_end]
    heading = section_text.find(section.section_title)
    if heading < 0:
        return section.char_start
    cursor = section.char_start + heading + len(section.section_title)
    while cursor < section.char_end:
        line_end = source.find("\n", cursor, section.char_end)
        if line_end < 0:
            line_end = section.char_end
        line = source[cursor:line_end].strip()
        next_cursor = min(line_end + 1, section.char_end)
        if line and not line.startswith("Контекст:"):
            return cursor
        cursor = next_cursor
    return section.char_end


def _external_candidates(source: str, start: int, end: int) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    for intro in _EXTERNAL_INTRO_RE.finditer(source, start, end):
        title_start = intro.end()
        quote = re.match(r"[«\"“„']", source[title_start:title_start + 1])
        if quote:
            closing = re.search(r"[»\"“”']", source[title_start + 1 : end])
            if not closing or closing.start() == 0:
                continue
            title_end = title_start + 1 + closing.end()
        else:
            document = _DOCUMENT_START_RE.match(source, title_start, end)
            if not document:
                continue
            title_end = document.end()

        cursor = title_end
        while cursor < end:
            char = source[cursor]
            if char in "\r\n;.?!,":
                break
            if char == "(":
                annotation = _ABSENCE_PAREN_RE.match(source, cursor, end)
                if annotation:
                    cursor = annotation.end()
                break
            cursor += 1
        candidate_end = cursor
        while candidate_end > intro.start() and source[candidate_end - 1].isspace():
            candidate_end -= 1
        if candidate_end > title_end:
            result.append((intro.start(), candidate_end))
        else:
            result.append((intro.start(), title_end))
    return result


def _is_navigational(source: str, section_start: int, ref_start: int) -> bool:
    line_start = source.rfind("\n", section_start, ref_start) + 1
    prefix = source[line_start:ref_start]
    return "где встречается:" in prefix.lower()


def _number_target(label: str) -> bool:
    normalized = label.lower().replace(" ", "")
    if normalized.startswith("см."):
        normalized = normalized[3:]
    return normalized in {"", "п.", "пп.", "разд."} or normalized.startswith(
        ("пункт", "раздел")
    )


def _numeric_candidate(
    source: str,
    match: re.Match[str],
    *,
    body_start: int,
    section_end: int,
) -> tuple[int, int, bool]:
    start, end = match.span()
    line_end = source.find("\n", end, section_end)
    if line_end < 0:
        line_end = section_end
    sentence_end_candidates = [
        position
        for char in ".?!"
        if (position := source.find(char, end, line_end)) >= 0
    ]
    phrase_end = min(sentence_end_candidates, default=line_end)
    absence = _ABSENCE_RE.search(source, end, phrase_end)
    if not absence:
        return start, end, False

    end = absence.end()
    if end < section_end and source[end] == ")":
        end += 1
    before = start - 1
    while before >= body_start and source[before].isspace():
        before -= 1
    if before >= body_start and source[before] == "(":
        start = before
    return start, end, True


def extract_references(
    source: str,
    sections: Iterable[DocumentSection],
    *,
    catalog: ReferenceCatalog | Mapping[str, Any] | None = None,
) -> list[ExtractedReference]:
    """Извлекает ссылки с абсолютными offsets канонического исходника."""
    resolved_catalog = _as_catalog(catalog)
    ordered_sections = sorted(
        sections, key=lambda item: (item.char_start, item.section_no, item.section_id)
    )
    numbered: dict[str, str] = {}
    for section in ordered_sections:
        heading = _NUMBERED_HEADING_RE.match(section.section_title)
        if heading:
            numbered.setdefault(heading.group(1), section.section_id)

    found: list[tuple[int, int, DocumentSection, str, str | None]] = []
    for section in ordered_sections:
        if not (0 <= section.char_start <= section.char_end <= len(source)):
            raise ValueError(f"Некорректные offsets раздела {section.section_id}")
        body_start = _body_start(source, section)
        external_ranges = _external_candidates(source, body_start, section.char_end)
        for start, end in external_ranges:
            found.append((start, end, section, "external", None))

        for match in _REFERENCE_RE.finditer(source, body_start, section.char_end):
            if any(start <= match.start() < end for start, end in external_ranges):
                continue
            start, end, is_external = _numeric_candidate(
                source,
                match,
                body_start=body_start,
                section_end=section.char_end,
            )
            number = match.group("number")
            first_number = re.split(r"\s*[–—-]\s*", number, maxsplit=1)[0]
            target = numbered.get(first_number)
            if _is_navigational(source, body_start, match.start()):
                kind = "nav"
                target = None
            elif is_external:
                kind = "external"
                target = None
            elif target and _number_target(match.group("label")):
                kind = "internal"
            else:
                kind = "unresolved"
                target = None
            found.append((start, end, section, kind, target))
            if kind == "external":
                # Не извлекать повторно номер из пояснения '... отсутствует в базе знаний'.
                external_ranges.append((start, end))

    # Устраняет возможные перекрытия двух regex без объединения разных ссылок.
    unique: dict[tuple[int, int, str, str], tuple[int, int, DocumentSection, str, str | None]] = {}
    for item in found:
        unique[(item[0], item[1], item[2].section_id, item[3])] = item
    ordered = sorted(
        unique.values(),
        key=lambda item: (item[2].char_start, item[0], item[1], item[3]),
    )
    result: list[ExtractedReference] = []
    for ref_no, (start, end, section, kind, target) in enumerate(ordered, 1):
        ref_text = source[start:end]
        ref_key = make_ref_key(ref_text, catalog=resolved_catalog)
        doc_id = None
        map_source = "none"
        if kind in {"external", "unresolved"}:
            match = resolved_catalog.match(
                ref_key,
                section_path=section.section_path,
                section_id=section.section_id,
            )
            if match:
                doc_id = match.doc_id
                map_source = match.map_source
                if match.document.status == "in_kb":
                    target = match.document.target_section_id
        result.append(
            ExtractedReference(
                ref_no=ref_no,
                section_id=section.section_id,
                kind=kind,
                char_start=start,
                char_end=end,
                ref_text=ref_text,
                ref_key=ref_key,
                doc_id=doc_id,
                map_source=map_source,
                target_section_id=target,
            )
        )
    return result


@dataclass(frozen=True)
class PromptReference:
    n: int
    notice_identity: str
    doc_id: str | None
    title: str | None
    ref_text: str
    fallback_texts: tuple[str, ...] = ()

    @property
    def display_title(self) -> str:
        return self.title or self.ref_text

    @property
    def all_ref_texts(self) -> tuple[str, ...]:
        return (self.ref_text,) + tuple(
            text for text in self.fallback_texts if text != self.ref_text
        )


@dataclass
class ReferenceMarkerState:
    """Нумерация и легенда одного запроса; передаётся между фрагментами."""

    index_version: str = ""
    entries: list[PromptReference] = field(default_factory=list)

    def register(
        self,
        ref: ExtractedReference,
        *,
        catalog: ReferenceCatalog,
    ) -> PromptReference | None:
        if ref.kind not in {"external", "unresolved"}:
            return None
        document = catalog.get(ref.doc_id)
        if ref.doc_id and (document is None or not document.usable_for_notice):
            # В частности, in_kb, draft и неизвестный doc_id не дают уведомлений.
            return None
        identity = ref.notice_identity(self.index_version)
        for existing in self.entries:
            if existing.notice_identity == identity:
                if ref.ref_text not in existing.all_ref_texts:
                    updated = PromptReference(
                        n=existing.n,
                        notice_identity=existing.notice_identity,
                        doc_id=existing.doc_id,
                        title=existing.title,
                        ref_text=existing.ref_text,
                        fallback_texts=existing.all_ref_texts[1:] + (ref.ref_text,),
                    )
                    self.entries[self.entries.index(existing)] = updated
                    return updated
                return existing
        entry = PromptReference(
            n=len(self.entries) + 1,
            notice_identity=identity,
            doc_id=ref.doc_id,
            title=document.title if document else None,
            ref_text=ref.ref_text,
        )
        self.entries.append(entry)
        return entry


@dataclass(frozen=True)
class InsertedMarker:
    ref_no: int
    n: int
    position: int
    notice_identity: str


@dataclass(frozen=True)
class MarkedFragment:
    text: str
    state: ReferenceMarkerState
    markers: tuple[InsertedMarker, ...]


def _value(item: Any, name: str) -> Any:
    if isinstance(item, Mapping):
        return item[name]
    return getattr(item, name)


def _part_offsets(part: Any) -> tuple[int, int]:
    if isinstance(part, Sequence) and not isinstance(part, (str, bytes)) and len(part) == 2:
        return int(part[0]), int(part[1])
    return int(_value(part, "char_start")), int(_value(part, "char_end"))


def insert_reference_markers(
    assembled_text: str,
    parts: Iterable[Any],
    references: Iterable[ExtractedReference],
    *,
    catalog: ReferenceCatalog | Mapping[str, Any] | None = None,
    state: ReferenceMarkerState | None = None,
    index_version: str = "",
    prefix_length: int = 0,
) -> MarkedFragment:
    """Вставляет [Дn] по правилу первой части, содержащей char_end - 1."""
    part_offsets = [_part_offsets(part) for part in parts]
    if not part_offsets:
        return MarkedFragment(assembled_text, state or ReferenceMarkerState(index_version), ())
    if prefix_length < 0 or prefix_length > len(assembled_text):
        raise ValueError("prefix_length должен находиться в пределах assembled_text")
    if any(start >= end for start, end in part_offsets):
        raise ValueError("Каждая часть должна иметь char_start < char_end")
    if any(
        part_offsets[index][0] < part_offsets[index - 1][0]
        or part_offsets[index][1] <= part_offsets[index - 1][1]
        for index in range(1, len(part_offsets))
    ):
        raise ValueError("Части должны быть упорядочены и продвигаться вперёд")

    assembled_starts = [prefix_length]
    for index in range(1, len(part_offsets)):
        previous_start = part_offsets[index - 1][0]
        assembled_starts.append(
            assembled_starts[-1] + part_offsets[index][0] - previous_start
        )
    fragment_start = part_offsets[0][0]
    fragment_end = part_offsets[-1][1]
    resolved_catalog = _as_catalog(catalog)
    marker_state = state or ReferenceMarkerState(index_version)

    placements: list[tuple[int, int, InsertedMarker, str]] = []
    ordered_refs = sorted(
        references,
        key=lambda ref: (ref.char_start, ref.char_end, ref.ref_no),
    )
    for order, ref in enumerate(ordered_refs):
        if ref.char_start < fragment_start or ref.char_end > fragment_end or ref.char_start >= ref.char_end:
            continue
        last_char = ref.char_end - 1
        part_index = next(
            (
                index
                for index, (start, end) in enumerate(part_offsets)
                if start <= last_char < end
            ),
            None,
        )
        if part_index is None:
            continue
        entry = marker_state.register(ref, catalog=resolved_catalog)
        if entry is None:
            continue
        part_start = part_offsets[part_index][0]
        position = assembled_starts[part_index] + ref.char_end - part_start
        if not (0 <= position <= len(assembled_text)):
            raise ValueError("Offsets частей не соответствуют длине assembled_text")
        marker = InsertedMarker(ref.ref_no, entry.n, position, entry.notice_identity)
        placements.append((position, order, marker, f"[Д{entry.n}]"))

    marked = assembled_text
    for position, _, _, marker_text in sorted(
        placements, key=lambda item: (item[0], item[1]), reverse=True
    ):
        marked = marked[:position] + marker_text + marked[position:]
    return MarkedFragment(
        marked,
        marker_state,
        tuple(item[2] for item in sorted(placements, key=lambda item: item[0])),
    )


def format_reference_legend(entries: Iterable[PromptReference]) -> str:
    ordered = sorted(entries, key=lambda entry: entry.n)
    if not ordered:
        return ""
    return "Внешние документы:\n" + "\n".join(
        f"Д{entry.n} — {entry.display_title}: документа нет в базе знаний."
        for entry in ordered
    )


@dataclass(frozen=True)
class ReferenceNotice:
    notice_identity: str
    doc_id: str | None
    n: int
    source: str
    title: str | None
    ref_text: str
    similarity: float | None = None
    template: str = field(default=REF_NOTICE_TEMPLATE, repr=False, compare=False)

    @property
    def text(self) -> str:
        if self.doc_id and self.title:
            return self.template.format(title=self.title)
        return UNMAPPED_NOTICE_TEMPLATE.format(ref_text=self.ref_text)

    def as_dict(self) -> dict[str, Any]:
        return {
            "notice_identity": self.notice_identity,
            "doc_id": self.doc_id,
            "n": self.n,
            "source": self.source,
        }


@dataclass(frozen=True)
class AnswerReferenceResult:
    answer: str
    notices: tuple[ReferenceNotice, ...]
    invalid_markers: tuple[int, ...]

    @property
    def ref_notices(self) -> list[dict[str, Any]]:
        return [notice.as_dict() for notice in self.notices]

    @property
    def ref_marker_invalid(self) -> list[int]:
        return list(self.invalid_markers)

    @property
    def notices_text(self) -> str:
        return "\n\n".join(notice.text for notice in self.notices)

    @property
    def formatted_answer(self) -> str:
        if not self.notices:
            return self.answer
        return self.answer + ("\n\n" if self.answer else "") + self.notices_text


def process_model_answer(
    answer: str,
    entries: ReferenceMarkerState | Iterable[PromptReference],
    *,
    max_notices: int = REF_NOTICE_MAX,
    fallback_ratio: float = REF_NOTICE_FALLBACK_RATIO,
    notice_template: str = REF_NOTICE_TEMPLATE,
) -> AnswerReferenceResult:
    """Удаляет метки, строит ordered/deduped notices и применяет partial_ratio fallback."""
    if max_notices < 0:
        raise ValueError("max_notices не может быть отрицательным")
    if not 0 <= fallback_ratio <= 100:
        raise ValueError("fallback_ratio должен быть от 0 до 100")
    legend = list(entries.entries if isinstance(entries, ReferenceMarkerState) else entries)
    by_number = {entry.n: entry for entry in legend}
    matches = list(_MARKER_RE.finditer(answer))
    clean_answer = _MARKER_RE.sub("", answer)
    invalid = [int(match.group(1)) for match in matches if int(match.group(1)) not in by_number]

    notices: list[ReferenceNotice] = []
    seen_identities: set[str] = set()

    def add(entry: PromptReference, source: str, similarity: float | None = None) -> None:
        if len(notices) >= max_notices or entry.notice_identity in seen_identities:
            return
        seen_identities.add(entry.notice_identity)
        notices.append(
            ReferenceNotice(
                notice_identity=entry.notice_identity,
                doc_id=entry.doc_id,
                n=entry.n,
                source=source,
                title=entry.title,
                ref_text=entry.ref_text,
                similarity=similarity,
                template=notice_template,
            )
        )

    for match in matches:
        entry = by_number.get(int(match.group(1)))
        if entry is not None:
            add(entry, "marker")

    if len(notices) < max_notices:
        for entry in sorted(legend, key=lambda item: item.n):
            if entry.notice_identity in seen_identities:
                continue
            scores = [float(fuzz.partial_ratio(clean_answer, text)) for text in entry.all_ref_texts]
            best = max(scores, default=0.0)
            if scores and best >= fallback_ratio:
                add(entry, "fallback", best)
            if len(notices) >= max_notices:
                break

    return AnswerReferenceResult(clean_answer, tuple(notices), tuple(invalid))


__all__ = [
    "AnswerReferenceResult",
    "CatalogDocument",
    "CatalogMatch",
    "CatalogOverride",
    "ExtractedReference",
    "InsertedMarker",
    "MarkedFragment",
    "PromptReference",
    "REF_MARKER_PROMPT_RULE",
    "REF_NOTICE_FALLBACK_RATIO",
    "REF_NOTICE_MAX",
    "REF_NOTICE_TEMPLATE",
    "ReferenceCatalog",
    "ReferenceMarkerState",
    "ReferenceNotice",
    "extract_references",
    "format_reference_legend",
    "insert_reference_markers",
    "load_reference_catalog",
    "make_ref_key",
    "process_model_answer",
]
