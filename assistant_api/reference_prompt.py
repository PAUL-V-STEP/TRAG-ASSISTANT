"""Связь fail-closed сборки с метками внешних документов в prompt."""

from __future__ import annotations

from copy import deepcopy

from assistant_api.assembly import AssemblyResult, section_path_prefix
from assistant_api.references import (
    REF_MARKER_PROMPT_RULE,
    ReferenceMarkerState,
    format_reference_legend,
    insert_reference_markers,
    process_model_answer,
)


class ReferencePromptBuilder:
    def __init__(self, settings, registry, index_version: str, references, catalog) -> None:
        self.settings = settings
        self.index_version = index_version
        self.references = list(references)
        self.catalog = catalog
        self.state = ReferenceMarkerState(index_version)
        self.by_section: dict[str, list] = {}
        for reference in self.references:
            self.by_section.setdefault(reference.section_id, []).append(reference)
        self.rows_by_section: dict[str, list[dict]] = {}
        for row in registry.chunks(index_version):
            self.rows_by_section.setdefault(str(row["section_id"]), []).append(row)
        for rows in self.rows_by_section.values():
            rows.sort(key=lambda row: int(row["section_part_no"]))

    def budget_extras(self, unit, text: str) -> tuple[int, int]:
        """Моделирует метки на копии состояния, не меняя нумерацию при window growth."""
        section_id = str(unit["section_id"])
        rows = [
            row for row in self.rows_by_section.get(section_id, [])
            if int(unit["part_from"]) <= int(row["section_part_no"]) <= int(unit["part_to"])
        ]
        temporary = deepcopy(self.state)
        prefix = len(section_path_prefix(rows[0]["section_path"])) if unit["part_from"] > 1 and rows else 0
        try:
            marked = insert_reference_markers(
                text,
                rows,
                self.by_section.get(section_id, []),
                catalog=self.catalog,
                state=temporary,
                index_version=self.index_version,
                prefix_length=prefix,
            )
        except (ValueError, KeyError):
            # Повреждённый chunk с непоследовательными частями оценивается консервативно.
            markers = sum(
                1 for ref in self.by_section.get(section_id, [])
                if rows and ref.char_start >= rows[0]["char_start"] and ref.char_end <= rows[-1]["char_end"]
            )
            return markers * 6, 0
        marker_chars = sum(len(f"[Д{marker.n}]") for marker in marked.markers)
        old_legend = format_reference_legend(self.state.entries)
        new_legend = format_reference_legend(temporary.entries)
        return marker_chars, max(0, len(new_legend) - len(old_legend))

    @staticmethod
    def _flat_parts(result: AssemblyResult) -> list[dict]:
        return [{**document, **(document.get("metadata") or {})} for document in result.context_docs]

    def finalize(self, result: AssemblyResult) -> AssemblyResult:
        if not result.added:
            return result
        unit = result.context_unit
        section_id = unit["section_id"]
        references = self.by_section.get(section_id, [])
        if not references:
            return result
        parts = self._flat_parts(result)
        if unit["mode"] == "chunk":
            marked_text = result.text
            # Непоследовательные chunk-части размечаются независимо, без склейки overlap.
            for part, document in zip(parts, result.context_docs):
                marked_part = insert_reference_markers(
                    document["text"],
                    [part],
                    references,
                    catalog=self.catalog,
                    state=self.state,
                    index_version=self.index_version,
                )
                marked_text = marked_text.replace(document["text"], marked_part.text, 1)
        else:
            prefix = len(section_path_prefix(parts[0]["section_path"])) if unit["part_from"] > 1 else 0
            marked_text = insert_reference_markers(
                result.text,
                parts,
                references,
                catalog=self.catalog,
                state=self.state,
                index_version=self.index_version,
                prefix_length=prefix,
            ).text
        if marked_text != result.text:
            if not result.block.endswith(result.text):
                raise ValueError("Не удалось сопоставить текст context unit при разметке")
            result.block = result.block[: -len(result.text)] + marked_text if result.text else result.block
            result.text = marked_text
            result.serialized_chars = len(result.block)
        return result

    def context(self, results: list[AssemblyResult]) -> str:
        blocks = [result.block for result in results if result.added]
        legend = format_reference_legend(self.state.entries)
        if legend:
            blocks.append(legend + "\n\n" + REF_MARKER_PROMPT_RULE)
        return "\n\n".join(blocks)

    def process_answer(self, answer: str):
        return process_model_answer(
            answer,
            self.state,
            max_notices=self.settings.REF_NOTICE_MAX,
            fallback_ratio=self.settings.REF_NOTICE_FALLBACK_RATIO,
            notice_template=self.settings.REF_NOTICE_TEMPLATE,
        )
