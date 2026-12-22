"""Согласованное открытие и явная пересборка версионированного индекса."""

from __future__ import annotations

import hashlib
import logging
import statistics
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import tiktoken
import yaml
from rapidfuzz import fuzz

from assistant_api.chroma_client import open_chroma
from assistant_api.index_registry import (
    IndexConsistencyError,
    IndexRegistry,
    validate_collection_metadata,
)
from assistant_api.indexing import (
    SourceChunk,
    chunk_canonical_text,
    compute_index_version,
    index_collection_name,
    index_components,
    kb_source_path,
)
from assistant_api.llm_client import LLMError, ProxyAPIClient
from assistant_api.references import extract_references, load_reference_catalog
from assistant_api.section_chunking import (
    DocumentSection,
    chunk_canonical_sections,
    parse_canonical_sections,
)
from assistant_api.settings import Settings
from assistant_api.vector_store import VectorStore

logger = logging.getLogger(__name__)

SECTION_MAX_CHARS = 2000
_SECTION_CHUNK_FIELDS = (
    "section_id",
    "section_no",
    "section_part_no",
    "section_parts_total",
    "section_char_start",
    "section_char_end",
    "section_norm_sha256",
    "section_path",
    "section_kind",
    "embedding_text_sha256",
)


@lru_cache(maxsize=1)
def _report_encoding():
    try:
        return tiktoken.encoding_for_model("text-embedding-3-small")
    except KeyError:
        return tiktoken.get_encoding("cl100k_base")


def _token_count(text: str) -> int:
    return len(_report_encoding().encode(text))


def _md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


class IndexManager:
    def __init__(
        self,
        settings: Settings,
        llm_client: ProxyAPIClient,
        *,
        registry: IndexRegistry | None = None,
        chroma_client: Any | None = None,
    ) -> None:
        self.settings = settings
        self.llm_client = llm_client
        self.registry = registry or IndexRegistry(settings.resolve_path("INDEX_REGISTRY_DB"))
        self._chroma = chroma_client
        self.last_report_path: Path | None = None
        self.startup_warnings: list[str] = []

    @property
    def chroma(self):
        if self._chroma is None:
            self._chroma = open_chroma(self.settings.chroma_dir())
        return self._chroma

    def expected(self, kb_version: str) -> tuple[dict[str, Any], str]:
        components = index_components(self.settings, kb_version)
        return components, compute_index_version(components)

    def open_ready(self, kb_version: str) -> VectorStore:
        components, index_version = self.expected(kb_version)
        record = self.registry.require_ready(components)
        name = index_collection_name(index_version)
        try:
            collection = self.chroma.get_collection(name=name)
        except Exception as exc:
            raise IndexConsistencyError(
                f"Коллекция {name} отсутствует или ChromaDB повреждена. "
                "Сохранённая ChromaDB без согласованного реестра не используется. "
                "Выполните --rebuild-index."
            ) from exc
        validate_collection_metadata(collection.metadata, components, record)
        current_missing_sha = self._missing_docs_sha256()
        if current_missing_sha != record.get("missing_docs_sha256"):
            self.startup_warnings.append(
                f"Каталог missing_docs.yaml изменился после построения индекса {index_version}; требуется пересборка."
            )
            logger.warning(
                "SHA-256 missing_docs.yaml отличается от сохранённого при построении %s; требуется явная пересборка",
                index_version,
            )
        if collection.count() != record["chunks_count"]:
            raise IndexConsistencyError(
                f"Коллекция {name} содержит {collection.count()} фрагментов, "
                f"реестр — {record['chunks_count']}. Требуется --rebuild-index."
            )
        if record["chunker_version"] == "2":
            self.registry.validate_section_counts(index_version)
            self._validate_chroma_sections(collection, index_version)
        return VectorStore(
            collection_name=name,
            persist_directory=str(self.settings.chroma_dir()),
            kb_version=kb_version,
            index_version=index_version,
            llm_client=self.llm_client,
            client=self.chroma,
            collection=collection,
        )

    def _validate_chroma_sections(self, collection: Any, index_version: str) -> None:
        for section in self.registry.sections(index_version):
            try:
                result = collection.get(
                    where={"section_id": section["section_id"]},
                    include=[],
                )
            except Exception as exc:
                raise IndexConsistencyError(
                    f"Не удалось проверить полноту раздела {section['section_id']} "
                    "в ChromaDB. Требуется --rebuild-index."
                ) from exc
            actual = len((result or {}).get("ids") or [])
            if actual != section["parts_total"]:
                raise IndexConsistencyError(
                    f"Раздел {section['section_id']} содержит в ChromaDB {actual} "
                    f"частей вместо {section['parts_total']}. Требуется --rebuild-index."
                )

    def rebuild(self, kb_text: str, kb_path: Path, kb_version: str) -> VectorStore:
        """Полностью пересоздаёт только вычисленную версию текущей конфигурации."""
        components, index_version = self.expected(kb_version)
        name = index_collection_name(index_version)
        missing_docs_sha256 = self._missing_docs_sha256()

        # Удаление разрешено только этой явной командой и только выбранной версии.
        try:
            existing = self.chroma.get_collection(name=name)
        except Exception:
            existing = None
        if existing is not None:
            self.chroma.delete_collection(name=name)
        self.registry.delete_version(index_version)
        self.registry.start_build(
            components,
            missing_docs_sha256=missing_docs_sha256,
        )
        record = self.registry.get_version(index_version)
        assert record is not None

        try:
            chunks, sections = self._chunk_source(kb_text, kb_path)
            if not chunks:
                raise IndexConsistencyError("База знаний не дала ни одного фрагмента")
            collection = self.chroma.create_collection(
                name=name,
                metadata={
                    **components,
                    "built_utc": record["built_utc"],
                    "hnsw:space": "cosine",
                },
            )
            references = []
            if sections:
                catalog = load_reference_catalog(self.settings.resolve_path("MISSING_DOCS_FILE"))
                references = extract_references(kb_text, sections, catalog=catalog)
                section_ids = {section.section_id for section in sections}
                for reference_index, reference in enumerate(references):
                    document = catalog.get(reference.doc_id)
                    if reference.kind != "external" or not document or document.status != "in_kb":
                        continue
                    target_id = document.target_section_id
                    if document.target_heading:
                        matches = [
                            section.section_id for section in sections
                            if section.section_title == document.target_heading
                        ]
                        target_id = matches[0] if len(matches) == 1 else None
                    if target_id and target_id in section_ids:
                        references[reference_index] = replace(
                            reference,
                            kind="internal",
                            target_section_id=target_id,
                        )
                    elif target_id or document.target_heading or self.settings.REFS_REQUIRE_MAPPED:
                        raise IndexConsistencyError(
                            f"Цель in_kb для {document.doc_id} не разрешена; версия остаётся building"
                        )
                unmapped = [ref.ref_no for ref in references if ref.kind == "external" and not ref.doc_id]
                if self.settings.REFS_REQUIRE_MAPPED and unmapped:
                    raise IndexConsistencyError(
                        f"Внешние ссылки не сопоставлены каталогу: {unmapped}; версия остаётся building"
                    )
            self.registry.save_chunks(
                index_version,
                chunks,
                sections=sections,
                references=references,
            )

            embeddings: list[list[float]] = []
            expected_dimensions = self.settings.EMBEDDING_DIMENSIONS
            embedding_texts = [
                getattr(chunk, "embedding_text", chunk.text) for chunk in chunks
            ]
            for batch in self.llm_client.embedding_batches(embedding_texts):
                try:
                    result = self.llm_client.embed(
                        batch,
                        kind="embed_index",
                        origin="index",
                        index_version=index_version,
                    )
                except LLMError as exc:
                    self._record_attempts(index_version, exc.attempts)
                    raise
                self._record_attempts(index_version, result.attempts)
                vectors = [list(item.embedding) for item in result.response.data]
                if not vectors or any(
                    len(vector) != expected_dimensions for vector in vectors
                ):
                    actual = len(vectors[0]) if vectors else 0
                    raise IndexConsistencyError(
                        "Фактическая размерность embeddings "
                        f"{actual} не совпадает с EMBEDDING_DIMENSIONS={expected_dimensions}; "
                        f"версия {index_version} остаётся building"
                    )
                embeddings.extend(vectors)

            if len(embeddings) != len(chunks):
                raise IndexConsistencyError("Число embeddings не совпадает с числом фрагментов")
            collection.add(
                ids=[chunk.chunk_id for chunk in chunks],
                documents=[chunk.text for chunk in chunks],
                embeddings=embeddings,
                metadatas=[self._chroma_metadata(chunk) for chunk in chunks],
            )
            if collection.count() != len(chunks):
                raise IndexConsistencyError("ChromaDB сохранила не все фрагменты")
            self.last_report_path = self._write_report(index_version, chunks, sections, references)
            self._write_missing_docs_draft(kb_version, references)
            self.registry.mark_ready(index_version, len(chunks))
        except Exception:
            # Статус failed намеренно отсутствует: building никогда не используется.
            logger.exception("Построение индекса %s не завершено; статус building", index_version)
            raise

        logger.info("Индекс %s построен: %s фрагментов", index_version, len(chunks))
        return VectorStore(
            collection_name=name,
            persist_directory=str(self.settings.chroma_dir()),
            kb_version=kb_version,
            index_version=index_version,
            llm_client=self.llm_client,
            client=self.chroma,
            collection=collection,
        )

    def _chunk_source(
        self, kb_text: str, kb_path: Path
    ) -> tuple[list[SourceChunk], list[DocumentSection]]:
        source_path = kb_source_path(kb_path)
        if self.settings.CHUNKER_VERSION == "2":
            sections = parse_canonical_sections(
                kb_text,
                source_path=source_path,
                heading_max_chars=self.settings.HEADING_MAX_CHARS,
                section_context_prefix=self.settings.SECTION_CONTEXT_PREFIX.strip(),
            )
            chunks = chunk_canonical_sections(
                kb_text,
                source_path=source_path,
                chunk_size=self.settings.CHUNK_SIZE,
                overlap=self.settings.CHUNK_OVERLAP,
                heading_max_chars=self.settings.HEADING_MAX_CHARS,
                section_context_prefix=self.settings.SECTION_CONTEXT_PREFIX.strip(),
            )
            return chunks, sections
        if self.settings.CHUNKER_VERSION == "1":
            return (
                chunk_canonical_text(
                    kb_text,
                    source_path=source_path,
                    chunk_size=self.settings.CHUNK_SIZE,
                    overlap=self.settings.CHUNK_OVERLAP,
                ),
                [],
            )
        raise IndexConsistencyError(
            f"Неподдерживаемый CHUNKER_VERSION={self.settings.CHUNKER_VERSION!r}"
        )

    @staticmethod
    def _chroma_metadata(chunk: SourceChunk) -> dict[str, Any]:
        metadata: dict[str, Any] = {
            "position": chunk.position,
            "source_path": chunk.source_path,
            "char_start": chunk.char_start,
            "char_end": chunk.char_end,
            "text_sha256": chunk.text_sha256,
        }
        for field in _SECTION_CHUNK_FIELDS:
            value = getattr(chunk, field, None)
            if value is not None:
                metadata[field] = value
        return metadata

    def _write_report(
        self,
        index_version: str,
        chunks: list[SourceChunk],
        sections: list[DocumentSection],
        references=(),
    ) -> Path:
        lines = [
            f"# Индекс {index_version}",
            "",
            "## Разделы",
            "",
            "| section_no | section_id | section_path | chars | parts_total | режим |",
            "|---:|---|---|---:|---:|---|",
        ]
        parts_by_section = {
            section.section_id: sum(
                1 for chunk in chunks if getattr(chunk, "section_id", None) == section.section_id
            )
            for section in sections
        }
        lengths: list[int] = []
        for section in sections:
            chars = section.char_end - section.char_start
            lengths.append(chars)
            parts_total = parts_by_section[section.section_id]
            mode = "целиком" if chars <= self.settings.SECTION_MAX_CHARS else "окном"
            lines.append(
                "| "
                + " | ".join(
                    (
                        str(section.section_no),
                        _md_cell(section.section_id),
                        _md_cell(section.section_path),
                        str(chars),
                        str(parts_total),
                        mode,
                    )
                )
                + " |"
            )

        lines.extend(
            (
                "",
                "## Части",
                "",
                "| position | chunk_id | section_part_no/parts_total | chars | tokens |",
                "|---:|---|---|---:|---:|",
            )
        )
        for chunk in chunks:
            part_no = getattr(chunk, "section_part_no", None)
            parts_total = getattr(chunk, "section_parts_total", None)
            part_label = f"{part_no}/{parts_total}" if part_no is not None else "—"
            lines.append(
                f"| {chunk.position} | {chunk.chunk_id} | {part_label} | "
                f"{len(chunk.text)} | {_token_count(chunk.text)} |"
            )

        lines.extend(("", "## Ссылки", "", "| ref_no | kind | section_id | doc_id | map_source |", "|---:|---|---|---|---|"))
        for reference in references:
            lines.append(
                f"| {reference.ref_no} | {reference.kind} | {_md_cell(reference.section_id)} | "
                f"{_md_cell(reference.doc_id or '—')} | {reference.map_source} |"
            )
        unmapped = sum(1 for ref in references if ref.kind in {"external", "unresolved"} and not ref.doc_id)
        lines.extend(("", f"- Несопоставленных внешних/неразрешённых ссылок: {unmapped}"))

        lines.extend(
            (
                "",
                "## Итоги",
                "",
                f"- Разделов: {len(sections)}",
                f"- Частей: {len(chunks)}",
                f"- Минимальная длина раздела: {min(lengths) if lengths else 0}",
                f"- Медианная длина раздела: {statistics.median(lengths) if lengths else 0}",
                f"- Максимальная длина раздела: {max(lengths) if lengths else 0}",
                "",
            )
        )
        path = self.settings.data_dir() / "reports" / f"index_{index_version}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8")
        return path

    def _write_missing_docs_draft(self, kb_version: str, references) -> Path:
        groups: dict[str, list[dict[str, Any]]] = {}
        for reference in references:
            groups.setdefault(reference.ref_key, []).append(reference.as_dict())
        keys = sorted(groups)
        suggestions = []
        for index, first in enumerate(keys):
            for second in keys[index + 1 :]:
                score = fuzz.token_set_ratio(first, second)
                if score >= self.settings.REF_FUZZY_SUGGEST_RATIO:
                    suggestions.append({"first": first, "second": second, "score": score})
        payload = {
            "version": 1,
            "kb_version": kb_version,
            "groups": [{"ref_key": key, "references": groups[key]} for key in keys],
            "merge_suggestions": suggestions,
        }
        path = self.settings.data_dir() / "reports" / f"missing_docs_draft_{kb_version}.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return path

    def _missing_docs_sha256(self) -> str | None:
        path = self.settings.resolve_path("MISSING_DOCS_FILE")
        if path is None or not path.exists():
            return None
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def _record_attempts(self, index_version: str, attempts) -> None:
        if getattr(self.llm_client, "_accounting", None) is not None:
            return
        for attempt in attempts:
            self.registry.record_call(index_version, attempt)
