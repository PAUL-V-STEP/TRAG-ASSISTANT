"""Fail-closed сборка разделов и context units (ТЗ 6.9, 7.6).

Модуль не знает о генерации ответа и не исправляет индекс. Любая ошибка
целостности запрещает whole/window; в chunk попадают только индивидуально
проверенные части, реально присутствующие в retrieval pool.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Sequence

from assistant_api.indexing import normalize_chunk_text

SECTION_MAX_CHARS = 2000
SECTION_WINDOW_RADIUS = 1
CONTEXT_MAX_CHARS = 6000
CONTEXT_MIN_UNIT_CHARS = 300
CHECK_CODES = ("C1", "C2", "C3", "C4", "C5", "C6")

# Возвращает (дополнительные chars меток в блоке, прирост легенды). Это позволяет
# интеграции 6.10 учесть точный serialized size до выбора whole/window/chunk.
BudgetExtras = Callable[[Mapping[str, Any], str], tuple[int, int]]


@dataclass
class AssemblyResult:
    """Результат одного selected section; при skip ``context_unit is None``."""

    context_unit: dict[str, Any] | None
    text: str = ""
    block: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    context_docs: list[dict[str, Any]] = field(default_factory=list)
    checks: dict[str, bool] = field(default_factory=dict)
    check_failed: str | None = None
    serialized_chars: int = 0
    budget_chars: int = 0
    legend_growth: int = 0

    @property
    def added(self) -> bool:
        return self.context_unit is not None


def _field(part: Mapping[str, Any], name: str, default: Any = None) -> Any:
    if name in part:
        return part[name]
    metadata = part.get("metadata")
    if isinstance(metadata, Mapping) and name in metadata:
        return metadata[name]
    return default


def _chunk_id(part: Mapping[str, Any]) -> str:
    value = part.get("chunk_id", part.get("id"))
    return "" if value is None else str(value)


def _document_text(part: Mapping[str, Any]) -> str:
    value = part.get("text", part.get("document"))
    return "" if value is None else str(value)


def _int(value: Any, default: int = -1) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _section_chars(section: Mapping[str, Any], assembled: str | None = None) -> int:
    if assembled is not None:
        return len(assembled)
    if section.get("chars") is not None:
        return _int(section.get("chars"), 0)
    return max(0, _int(section.get("char_end"), 0) - _int(section.get("char_start"), 0))


def section_path_prefix(section_path: str) -> str:
    """Отдельная строка перед window, не включающим первую часть."""
    return f"Раздел: {section_path}\n"


def join_part_texts(
    parts: Sequence[Mapping[str, Any]],
    source_text: str,
) -> str:
    """Точная склейка 6.9.3: overlap tail, adjacency или исходный whitespace gap."""
    if not parts:
        return ""
    result = _document_text(parts[0])
    previous_end = _int(_field(parts[0], "char_end"))
    for part in parts[1:]:
        start = _int(_field(part, "char_start"))
        end = _int(_field(part, "char_end"))
        text = _document_text(part)
        if start < previous_end:
            overlap = previous_end - start
            if overlap < 0 or overlap > len(text) or end <= previous_end:
                raise ValueError("Части не продвигаются вперёд или имеют неверный overlap")
            result += text[overlap:]
        elif start == previous_end:
            result += text
        else:
            result += source_text[previous_end:start] + text
        previous_end = end
    return result


def chroma_documents(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Приводит ответ ``collection.get`` к part dicts, сохраняя фактический порядок."""
    ids = result.get("ids") or []
    documents = result.get("documents") or []
    metadatas = result.get("metadatas") or []
    return [
        {
            "chunk_id": str(chunk_id),
            "text": documents[index] if index < len(documents) else None,
            "metadata": metadatas[index] if index < len(metadatas) else {},
        }
        for index, chunk_id in enumerate(ids)
    ]


def _sorted_documents(documents: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        (dict(document) for document in documents),
        key=lambda part: (
            _int(_field(part, "section_part_no")),
            _chunk_id(part),
        ),
    )


def _offsets_match_section(part: Mapping[str, Any], section: Mapping[str, Any]) -> bool:
    return (
        str(_field(part, "section_id", "")) == str(section.get("section_id", ""))
        and _int(_field(part, "section_parts_total")) == _int(section.get("parts_total"))
        and _int(_field(part, "section_char_start")) == _int(section.get("char_start"))
        and _int(_field(part, "section_char_end")) == _int(section.get("char_end"))
    )


def _offsets_match_registry(part: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    fields = (
        "section_part_no",
        "section_parts_total",
        "char_start",
        "char_end",
        "section_char_start",
        "section_char_end",
    )
    return (
        str(_field(part, "section_id", "")) == str(row.get("section_id", ""))
        and all(_int(_field(part, name)) == _int(row.get(name)) for name in fields)
    )


def _safe_join(
    ordered: Sequence[Mapping[str, Any]], source_text: str
) -> str | None:
    try:
        for part in ordered:
            start = _int(_field(part, "char_start"))
            end = _int(_field(part, "char_end"))
            text = _document_text(part)
            if (
                start < 0
                or end < start
                or end > len(source_text)
                or len(text) != end - start
            ):
                return None
        return join_part_texts(ordered, source_text)
    except (TypeError, ValueError):
        return None


def _validate_parts(
    section: Mapping[str, Any],
    registry_rows: Sequence[Mapping[str, Any]],
    documents: Sequence[Mapping[str, Any]],
    source_text: str,
) -> tuple[dict[str, bool], str | None, list[dict[str, Any]]]:
    expected = _int(section.get("parts_total"), 0)
    ordered = _sorted_documents(documents)
    numbers = [_int(_field(part, "section_part_no")) for part in ordered]
    ids = [_chunk_id(part) for part in ordered]
    by_id = {str(row.get("chunk_id")): row for row in registry_rows}

    checks: dict[str, bool] = {}
    checks["C1"] = (
        expected > 0
        and len(ordered) == expected
        and len(set(ids)) == expected
        and "" not in ids
    )
    checks["C2"] = numbers == list(range(1, expected + 1))
    checks["C3"] = (
        len(ordered) == expected
        and all(_offsets_match_section(part, section) for part in ordered)
    )

    c4 = len(ordered) == expected and expected > 0
    if c4:
        first = ordered[0]
        last = ordered[-1]
        c4 = (
            _int(_field(first, "char_start")) == _int(section.get("char_start"))
            and _int(_field(last, "char_end")) == _int(section.get("char_end"))
        )
        previous_end = _int(_field(first, "char_end"))
        for part in ordered[1:]:
            start = _int(_field(part, "char_start"))
            end = _int(_field(part, "char_end"))
            if start < previous_end:
                adjacent_ok = end > previous_end
            elif start == previous_end:
                adjacent_ok = True
            else:
                gap = source_text[previous_end:start]
                adjacent_ok = 0 <= previous_end <= start <= len(source_text) and not gap.strip()
            c4 = c4 and adjacent_ok
            previous_end = end
    checks["C4"] = bool(c4)

    assembled = _safe_join(ordered, source_text) if checks["C2"] else None
    expected_hash = section.get("norm_sha256", section.get("section_norm_sha256"))
    checks["C5"] = bool(
        assembled is not None
        and expected_hash
        and hashlib.sha256(normalize_chunk_text(assembled).encode("utf-8")).hexdigest()
        == str(expected_hash)
    )
    checks["C6"] = bool(
        len(ordered) == expected
        and expected > 0
        and all(
            _chunk_id(part) in by_id
            and hashlib.sha256(_document_text(part).encode("utf-8")).hexdigest()
            == str(by_id[_chunk_id(part)].get("text_sha256"))
            for part in ordered
        )
    )
    return checks, assembled, ordered


def _context_unit(
    *,
    unit_rank: int,
    section: Mapping[str, Any],
    mode: str,
    part_from: int,
    part_to: int,
    section_score: float,
    check_failed: str | None,
    chars: int,
    via_ref: bool,
    ref_from: str | None,
) -> dict[str, Any]:
    # Поля точно соответствуют INSERT context_units в request_log.py (7.6).
    return {
        "unit_rank": unit_rank,
        "section_id": str(section["section_id"]),
        "mode": mode,
        "part_from": part_from,
        "part_to": part_to,
        "parts_total": _int(section.get("parts_total"), 0),
        "chars": chars,
        "section_score": float(section_score),
        "partial": mode != "whole",
        "check_failed": check_failed,
        "via_ref": bool(via_ref),
        "ref_from": ref_from,
    }


def serialize_context_unit(unit: Mapping[str, Any], text: str, section_path: str) -> str:
    """Базовая сериализация 6.11 без внешних меток и легенды."""
    completeness = "полностью" if unit["mode"] == "whole" else "частично"
    header = (
        f"[Фрагмент {unit['unit_rank']}] Раздел: {section_path} — "
        f"{completeness} (части {unit['part_from']}–{unit['part_to']} "
        f"из {unit['parts_total']})"
    )
    return header + "\n" + text


def _zero_extras(unit: Mapping[str, Any], text: str) -> tuple[int, int]:
    return 0, 0


def _measured_block(
    unit: dict[str, Any],
    text: str,
    section_path: str,
    budget_extras: BudgetExtras,
) -> tuple[str, int, int, int]:
    block = serialize_context_unit(unit, text, section_path)
    marker_chars, legend_growth = budget_extras(unit, text)
    marker_chars = _int(marker_chars, 0)
    legend_growth = _int(legend_growth, 0)
    if marker_chars < 0 or legend_growth < 0:
        raise ValueError("budget_extras не могут быть отрицательными")
    separator_chars = 2 if int(unit["unit_rank"]) > 1 else 0
    consumed = separator_chars + len(block) + marker_chars + legend_growth
    return block, consumed, marker_chars, legend_growth


def _event(
    name: str,
    request_uuid: str,
    section: Mapping[str, Any],
    **fields: Any,
) -> dict[str, Any]:
    return {
        "event": name,
        "request_uuid": request_uuid,
        "section_id": str(section.get("section_id", "")),
        **fields,
    }


def _skip(
    section: Mapping[str, Any],
    request_uuid: str,
    *,
    reason: str,
    section_chars: int,
    best_part_chars: int,
    budget_left: int,
    via_ref: bool,
    ref_from: str | None,
    events: list[dict[str, Any]],
    checks: dict[str, bool],
    check_failed: str | None,
    part_no: int | None = None,
) -> AssemblyResult:
    fields: dict[str, Any] = {
        "reason": reason,
        "section_chars": section_chars,
        "best_part_chars": best_part_chars,
        "budget_left": budget_left,
        "via_ref": bool(via_ref),
        "ref_from": ref_from,
    }
    if part_no is not None:
        fields["section_part_no"] = part_no
    events.append(
        _event("context_unit_skipped", request_uuid, section, **fields)
    )
    return AssemblyResult(
        context_unit=None,
        events=events,
        checks=checks,
        check_failed=check_failed,
    )


def _context_docs(
    included: Sequence[Mapping[str, Any]],
    pool_by_id: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for part in included:
        chunk_id = _chunk_id(part)
        pool_part = pool_by_id.get(chunk_id)
        in_pool = pool_part is not None
        result.append(
            {
                "chunk_id": chunk_id,
                "distance": pool_part.get("distance") if in_pool else None,
                "similarity": pool_part.get("similarity") if in_pool else None,
                "used_in_prompt": True,
                "section_id": str(_field(part, "section_id", "")),
                "section_part_no": _int(_field(part, "section_part_no")),
                "in_pool": in_pool,
                "rank": pool_part.get("pool_rank") if in_pool else None,
                "text": _document_text(part),
                "metadata": dict(part.get("metadata") or {}),
            }
        )
    return result


def assemble_section(
    section: Mapping[str, Any],
    chunk_registry: Iterable[Mapping[str, Any]],
    documents: Iterable[Mapping[str, Any]],
    pool_parts: Iterable[Mapping[str, Any]],
    source_text: str,
    *,
    best_part_no: int,
    section_score: float = 0.0,
    request_uuid: str = "",
    unit_rank: int = 1,
    budget_left: int = CONTEXT_MAX_CHARS,
    section_max_chars: int = SECTION_MAX_CHARS,
    window_radius: int = SECTION_WINDOW_RADIUS,
    min_unit_chars: int = CONTEXT_MIN_UNIT_CHARS,
    via_ref: bool = False,
    ref_from: str | None = None,
    budget_extras: BudgetExtras = _zero_extras,
) -> AssemblyResult:
    """Проверяет и добавляет один раздел без обрезки текста.

    ``budget_left`` — остаток до блока. В него входят заголовок 6.11,
    separator перед непервым блоком, отдельная строка ``Раздел:``, а также
    chars меток/легенды, возвращаемые ``budget_extras(unit, text)``.
    """
    if unit_rank < 1:
        raise ValueError("unit_rank должен быть положительным")
    if section_max_chars < 1 or window_radius < 0 or min_unit_chars < 0:
        raise ValueError("Некорректные параметры бюджета/окна")
    budget_left = max(0, int(budget_left))
    rows = [dict(row) for row in chunk_registry]
    docs = [dict(document) for document in documents]
    section_id = str(section.get("section_id", ""))
    section_path = str(section.get("section_path", "") or "")
    pool = [
        dict(part)
        for part in pool_parts
        if str(_field(part, "section_id", "")) == section_id
    ]
    pool_by_id = {_chunk_id(part): part for part in pool}
    checks, assembled, ordered = _validate_parts(section, rows, docs, source_text)
    check_failed = next((code for code in CHECK_CODES if not checks[code]), None)
    events: list[dict[str, Any]] = []
    expected = _int(section.get("parts_total"), 0)
    if check_failed is not None:
        events.append(
            _event(
                "section_incomplete",
                request_uuid,
                section,
                code=check_failed,
                check_failed=check_failed,
                expected_parts=expected,
                actual_parts=len(docs),
            )
        )

    full_section_chars = _section_chars(section, assembled)
    if budget_left < min_unit_chars:
        return _skip(
            section,
            request_uuid,
            reason="budget",
            section_chars=full_section_chars,
            best_part_chars=0,
            budget_left=budget_left,
            via_ref=via_ref,
            ref_from=ref_from,
            events=events,
            checks=checks,
            check_failed=check_failed,
        )

    if check_failed is None:
        assert assembled is not None
        whole_text = assembled
        whole_unit = _context_unit(
            unit_rank=unit_rank,
            section=section,
            mode="whole",
            part_from=1,
            part_to=expected,
            section_score=section_score,
            check_failed=None,
            chars=len(whole_text),
            via_ref=via_ref,
            ref_from=ref_from,
        )
        block, consumed, _, legend = _measured_block(
            whole_unit, whole_text, section_path, budget_extras
        )
        if len(assembled) <= section_max_chars and consumed <= budget_left:
            return AssemblyResult(
                context_unit=whole_unit,
                text=whole_text,
                block=block,
                events=events,
                context_docs=_context_docs(ordered, pool_by_id),
                checks=checks,
                serialized_chars=len(block),
                budget_chars=consumed,
                legend_growth=legend,
            )

        by_part_no = {
            _int(_field(part, "section_part_no")): part for part in ordered
        }
        best = by_part_no.get(int(best_part_no))
        if best is None:
            return _skip(
                section,
                request_uuid,
                reason="integrity",
                section_chars=len(assembled),
                best_part_chars=0,
                budget_left=budget_left,
                via_ref=via_ref,
                ref_from=ref_from,
                events=events,
                checks=checks,
                check_failed="best_part_no",
            )

        def window_payload(left: int, right: int) -> str:
            body = join_part_texts(ordered[left - 1 : right], source_text)
            return body if left == 1 else section_path_prefix(section_path) + body

        def measured_window(left: int, right: int):
            text = window_payload(left, right)
            unit = _context_unit(
                unit_rank=unit_rank,
                section=section,
                mode="window",
                part_from=left,
                part_to=right,
                section_score=section_score,
                check_failed=None,
                chars=len(text),
                via_ref=via_ref,
                ref_from=ref_from,
            )
            block, consumed, _, legend = _measured_block(
                unit, text, section_path, budget_extras
            )
            return text, unit, block, consumed, legend

        best_no = int(best_part_no)
        best_text = window_payload(best_no, best_no)
        best_unit, best_block, best_consumed, best_legend = measured_window(
            best_no, best_no
        )[1:]
        payload_limit = min(section_max_chars, budget_left)
        if len(best_text) > payload_limit or best_consumed > budget_left:
            return _skip(
                section,
                request_uuid,
                reason="budget",
                section_chars=len(assembled),
                best_part_chars=len(_document_text(best)),
                budget_left=budget_left,
                via_ref=via_ref,
                ref_from=ref_from,
                events=events,
                checks=checks,
                check_failed=check_failed,
            )

        left = right = best_no

        def fits(candidate_left: int, candidate_right: int) -> bool:
            text, unit, _, consumed, _ = measured_window(candidate_left, candidate_right)
            return len(text) <= payload_limit and consumed <= budget_left

        # Сначала радиус в обе стороны одним непрерывным диапазоном.
        if window_radius:
            radius_left = max(1, best_no - window_radius)
            radius_right = min(expected, best_no + window_radius)
            if fits(radius_left, radius_right):
                left, right = radius_left, radius_right

        # Затем вперёд и назад. После успешного роста назад до части 1 prefix
        # исчезает, поэтому ранее отклонённый рост вперёд проверяется повторно.
        while left > 1 or right < expected:
            changed = False
            if right < expected and fits(left, right + 1):
                right += 1
                changed = True
            if left > 1 and fits(left - 1, right):
                left -= 1
                changed = True
            if not changed:
                break

        text, unit, block, consumed, legend = measured_window(left, right)
        limit_reason = "section_max" if len(assembled) > section_max_chars else "budget"
        events.append(
            _event(
                "section_windowed",
                request_uuid,
                section,
                via_ref=bool(via_ref),
                section_chars=len(assembled),
                window_chars=len(text),
                part_from=left,
                part_to=right,
                parts_total=expected,
                limit_reason=limit_reason,
                budget_left=budget_left,
            )
        )
        included = ordered[left - 1 : right]
        return AssemblyResult(
            context_unit=unit,
            text=text,
            block=block,
            events=events,
            context_docs=_context_docs(included, pool_by_id),
            checks=checks,
            serialized_chars=len(block),
            budget_chars=consumed,
            legend_growth=legend,
        )

    # Fail-closed chunk fallback: документ и metadata сверяются с конкретной
    # registry row, а не доверяются retrieval pool или Chroma сами по себе.
    rows_by_id = {str(row.get("chunk_id")): row for row in rows}
    docs_by_id: dict[str, list[Mapping[str, Any]]] = {}
    for document in docs:
        docs_by_id.setdefault(_chunk_id(document), []).append(document)
    eligible: list[tuple[Mapping[str, Any], Mapping[str, Any]]] = []
    for chunk_id, pool_part in pool_by_id.items():
        row = rows_by_id.get(chunk_id)
        matching_docs = docs_by_id.get(chunk_id, [])
        if row is None or len(matching_docs) != 1:
            continue
        document = matching_docs[0]
        digest = hashlib.sha256(_document_text(document).encode("utf-8")).hexdigest()
        if (
            digest == str(row.get("text_sha256"))
            and str(row.get("section_id", "")) == section_id
            and _offsets_match_registry(document, row)
        ):
            eligible.append((row, document))
    eligible.sort(key=lambda item: _int(item[0].get("section_part_no")))

    if not eligible:
        return _skip(
            section,
            request_uuid,
            reason="integrity",
            section_chars=full_section_chars,
            best_part_chars=0,
            budget_left=budget_left,
            via_ref=via_ref,
            ref_from=ref_from,
            events=events,
            checks=checks,
            check_failed=check_failed,
        )

    included: list[Mapping[str, Any]] = []
    for row, document in eligible:
        proposed = included + [document]
        part_numbers = [_int(_field(part, "section_part_no")) for part in proposed]
        # Независимые части не склеиваются через source gap и не восстанавливают
        # отсутствующий текст. Разделитель лишь разделяет их внутри одного блока.
        text = "\n\n".join(_document_text(part) for part in proposed)
        unit = _context_unit(
            unit_rank=unit_rank,
            section=section,
            mode="chunk",
            part_from=min(part_numbers),
            part_to=max(part_numbers),
            section_score=section_score,
            check_failed=check_failed,
            chars=len(text),
            via_ref=via_ref,
            ref_from=ref_from,
        )
        _, consumed, _, _ = _measured_block(
            unit, text, section_path, budget_extras
        )
        if consumed <= budget_left:
            included = proposed
            continue
        part_no = _int(row.get("section_part_no"))
        events.append(
            _event(
                "context_unit_skipped",
                request_uuid,
                section,
                reason="budget",
                section_chars=full_section_chars,
                best_part_chars=len(_document_text(document)),
                budget_left=budget_left,
                via_ref=bool(via_ref),
                ref_from=ref_from,
                section_part_no=part_no,
            )
        )

    if not included:
        return AssemblyResult(
            context_unit=None,
            events=events,
            checks=checks,
            check_failed=check_failed,
        )

    numbers = [_int(_field(part, "section_part_no")) for part in included]
    text = "\n\n".join(_document_text(part) for part in included)
    unit = _context_unit(
        unit_rank=unit_rank,
        section=section,
        mode="chunk",
        part_from=min(numbers),
        part_to=max(numbers),
        section_score=section_score,
        check_failed=check_failed,
        chars=len(text),
        via_ref=via_ref,
        ref_from=ref_from,
    )
    block, consumed, _, legend = _measured_block(
        unit, text, section_path, budget_extras
    )
    # Повторная проверка обязательна: digits в part_from/part_to и separators
    # уже учтены выше, но инвариант бюджета должен оставаться явным.
    if consumed > budget_left:
        raise AssertionError("Внутренняя ошибка: chunk unit превысил бюджет")
    return AssemblyResult(
        context_unit=unit,
        text=text,
        block=block,
        events=events,
        context_docs=_context_docs(included, pool_by_id),
        checks=checks,
        check_failed=check_failed,
        serialized_chars=len(block),
        budget_chars=consumed,
        legend_growth=legend,
    )


class SectionAssembler:
    """Адаптер IndexRegistry + Chroma для чистой ``assemble_section``."""

    def __init__(
        self,
        collection: Any,
        registry: Any,
        index_version: str,
        source_text: str,
        *,
        section_max_chars: int = SECTION_MAX_CHARS,
        window_radius: int = SECTION_WINDOW_RADIUS,
        min_unit_chars: int = CONTEXT_MIN_UNIT_CHARS,
    ) -> None:
        self.collection = collection
        self.source_text = source_text
        self.section_max_chars = section_max_chars
        self.window_radius = window_radius
        self.min_unit_chars = min_unit_chars
        self.sections = {
            str(row["section_id"]): row for row in registry.sections(index_version)
        }
        self.chunk_rows: dict[str, list[dict[str, Any]]] = {}
        for row in registry.chunks(index_version):
            self.chunk_rows.setdefault(str(row.get("section_id")), []).append(row)
        for rows in self.chunk_rows.values():
            rows.sort(key=lambda row: _int(row.get("section_part_no")))

    def assemble(
        self,
        candidate: Mapping[str, Any],
        *,
        request_uuid: str,
        unit_rank: int = 1,
        budget_left: int = CONTEXT_MAX_CHARS,
        pool_parts: Iterable[Mapping[str, Any]] | None = None,
        via_ref: bool = False,
        ref_from: str | None = None,
        budget_extras: BudgetExtras = _zero_extras,
    ) -> AssemblyResult:
        section_id = str(candidate["section_id"])
        section = self.sections[section_id]
        rows = self.chunk_rows.get(section_id, [])
        ids = [str(row["chunk_id"]) for row in rows]
        # Выборка по ids, а не similarity query: низкорелевантные части обязательны.
        fetched = self.collection.get(ids=ids, include=["documents", "metadatas"])
        return assemble_section(
            section,
            rows,
            chroma_documents(fetched),
            pool_parts if pool_parts is not None else candidate.get("pool_parts", []),
            self.source_text,
            best_part_no=_int(candidate.get("best_part_no"), 1),
            section_score=float(candidate.get("section_score", 0.0)),
            request_uuid=request_uuid,
            unit_rank=unit_rank,
            budget_left=budget_left,
            section_max_chars=self.section_max_chars,
            window_radius=self.window_radius,
            min_unit_chars=self.min_unit_chars,
            via_ref=via_ref,
            ref_from=ref_from,
            budget_extras=budget_extras,
        )

    def assemble_selected(
        self,
        candidates: Iterable[Mapping[str, Any]],
        *,
        request_uuid: str,
        context_max_chars: int = CONTEXT_MAX_CHARS,
        budget_extras: BudgetExtras = _zero_extras,
    ) -> dict[str, Any]:
        """Добавляет MMR-кандидатов по порядку; skip одного не отменяет остальные."""
        remaining = int(context_max_chars)
        results: list[AssemblyResult] = []
        for candidate in candidates:
            result = self.assemble(
                candidate,
                request_uuid=request_uuid,
                unit_rank=sum(item.added for item in results) + 1,
                budget_left=remaining,
                budget_extras=budget_extras,
            )
            results.append(result)
            if result.added:
                remaining -= result.budget_chars
            if remaining < self.min_unit_chars:
                break
        return {
            "context": "\n\n".join(result.block for result in results if result.added),
            "context_units": [
                result.context_unit for result in results if result.context_unit is not None
            ],
            "context_docs": [
                document for result in results for document in result.context_docs
            ],
            "events": [event for result in results for event in result.events],
            "results": results,
            "budget_left": remaining,
            # В context_chars попадает serialized prompt context без внешней легенды;
            # marker chars входят в budget_chars, но вставляет их интеграция 6.10.
            "context_chars": sum(
                result.serialized_chars + (2 if index else 0)
                for index, result in enumerate(item for item in results if item.added)
            ),
        }


__all__ = [
    "AssemblyResult",
    "CHECK_CODES",
    "CONTEXT_MAX_CHARS",
    "CONTEXT_MIN_UNIT_CHARS",
    "SECTION_MAX_CHARS",
    "SECTION_WINDOW_RADIUS",
    "SectionAssembler",
    "assemble_section",
    "chroma_documents",
    "join_part_texts",
    "section_path_prefix",
    "serialize_context_unit",
]
