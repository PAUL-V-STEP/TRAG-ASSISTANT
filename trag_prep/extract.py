"""Извлечение абзацев, таблиц и рисунков из .docx стандартными средствами Python."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from trag_prep.errors import PrepError
from trag_prep.io_text import collapse_ws, sha256_file

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_DRAWING_TAGS = {"drawing", "pict", "object"}
_NUMBER_RE = re.compile(r"^\d+(?:[.,]\d+)?$")
_FIGURE_CAPTION = re.compile(r"^(?:рисунок|рис\.?)\s*\d+", re.IGNORECASE)
_TABLE_CAPTION = re.compile(r"^(?:таблица|табл\.?)\s*\d*", re.IGNORECASE)


def paragraph_id(index: int, source_id: str | None = None) -> str:
    if source_id:
        width = max(4, len(str(index)))
        return f"{source_id}-p{index:0{width}d}"
    return f"p{index:03d}"


def is_paragraph_id(value: str) -> bool:
    text = str(value or "")
    if text.startswith("p") and text[1:].isdigit():
        return True
    source, marker, number = text.rpartition("-p")
    return bool(source and marker and number.isdigit())


def extract_docx(
    path: Path,
    *,
    expected_sha256: str | None = None,
    section_style: str = "numbered",
    source_id: str | None = None,
) -> list[dict]:
    return extract_document(
        path,
        expected_sha256=expected_sha256,
        section_style=section_style,
        source_id=source_id,
    )["blocks"]


def extract_document(
    path: Path,
    *,
    expected_sha256: str | None = None,
    section_style: str = "numbered",
    source_id: str | None = None,
    stop_on_numbering: bool = True,
) -> dict:
    _reject_bad_file(path, expected_sha256)
    root, rels, notes = _read_package(path)
    auto_number = _has_numbering(root)
    if stop_on_numbering:
        _assert_numbering(root, section_style)
    body = root.find(f"{_W}body")
    if body is None:
        raise PrepError("В документе нет текста.", str(path), "проверить исходный файл")
    state = _State(source_id=source_id, rels=rels, notes=notes)
    for child in list(body):
        tag = _local(child)
        if tag == "p":
            state.add_paragraph(child)
        elif tag == "tbl":
            state.add_table(child, parent=None)
    if not state.blocks:
        raise PrepError("В документе нет текста.", str(path), "проверить исходный файл")
    _fill_captions(state)
    return {
        "blocks": state.blocks,
        "figures": state.figures,
        "tables": state.tables,
        "skips": state.skips,
        "revisions": state.revisions,
        "auto_number": auto_number,
    }


def _reject_bad_file(path: Path, expected_sha256: str | None) -> None:
    if path.suffix.lower() == ".doc":
        raise PrepError(
            "Файл .doc не принимается.",
            str(path),
            "сохранить документ как .docx и указать новый файл",
        )
    if path.suffix.lower() != ".docx":
        raise PrepError("Нужен файл .docx.", str(path), "указать файл с расширением .docx")
    if not path.is_file():
        raise PrepError("Файл не найден.", str(path), "проверить путь к исходнику")
    digest = sha256_file(path)
    if expected_sha256 and digest != expected_sha256:
        raise PrepError(
            "Хеш исходника не совпадает с записанным.",
            str(path),
            "вернуть исходный файл или обновить хеш в настройках документа",
        )


def _read_package(path: Path) -> tuple[ET.Element, dict[str, str], dict[tuple[str, str], str]]:
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml")
            rels = _relationships(archive)
            notes = _notes(archive)
    except (zipfile.BadZipFile, KeyError) as exc:
        raise PrepError(
            "Файл не читается как документ Word.",
            str(path),
            "сохранить документ заново как .docx",
        ) from exc
    return ET.fromstring(xml), rels, notes


def _relationships(archive: zipfile.ZipFile) -> dict[str, str]:
    try:
        root = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
    except KeyError:
        return {}
    found = {}
    for node in root:
        if _local(node) != "Relationship":
            continue
        rel_id = node.get("Id") or ""
        target = node.get("Target") or ""
        if rel_id and target:
            found[rel_id] = Path(target).name
    return found


def _notes(archive: zipfile.ZipFile) -> dict[tuple[str, str], str]:
    found: dict[tuple[str, str], str] = {}
    for kind, name in (("footnote", "word/footnotes.xml"), ("endnote", "word/endnotes.xml")):
        try:
            root = ET.fromstring(archive.read(name))
        except KeyError:
            continue
        for node in root:
            if _local(node) != kind:
                continue
            note_id = node.get(f"{_W}id") or ""
            if note_id in {"", "-1", "0"}:
                continue
            text = collapse_ws(_plain_text(node))
            if text:
                found[(kind, note_id)] = text
    return found


def _has_numbering(root: ET.Element) -> bool:
    return any(_local(node) == "numPr" for node in root.iter())


def _assert_numbering(root: ET.Element, section_style: str) -> None:
    if section_style == "word_auto_number" or not _has_numbering(root):
        return
    raise PrepError(
        "В документе есть автоматическая нумерация Word.",
        "numPr",
        "выбрать в профиле вид разделов «автонумерация Word» или убрать нумерацию",
    )


class _State:
    def __init__(self, source_id: str | None, rels: dict[str, str], notes: dict[tuple[str, str], str]) -> None:
        self.source_id = source_id
        self.rels = rels
        self.notes = notes
        self.blocks: list[dict] = []
        self.figures: list[dict] = []
        self.tables: list[dict] = []
        self.skips: list[str] = []
        self.revisions = 0
        self._paragraph_index = 0
        self._table_index = 0

    def add_paragraph(self, node: ET.Element) -> dict:
        self._paragraph_index += 1
        paragraph_key = paragraph_id(self._paragraph_index, self.source_id)
        text = self._paragraph_text(node, paragraph_key)
        block = {
            "id": paragraph_key,
            "index": self._paragraph_index,
            "empty": text == "",
            "kind": "paragraph",
            "text": text,
        }
        self.blocks.append(block)
        return block

    def add_table(self, node: ET.Element, parent: str | None) -> dict:
        self._table_index += 1
        number = self._table_index
        table_id = self._table_id(number)
        grid, nested = self._table_grid(node, table_id)
        header_rows = _header_row_indexes_from_xml(node)
        corner = ""
        column_names: list[str] = []
        row_names: list[str] = []
        header_pending = False
        if header_rows and grid:
            corner = grid[header_rows[0]][0] if grid[header_rows[0]] else ""
            width = max(len(row) for row in grid)
            for col in range(1, width):
                parts = [
                    grid[index][col]
                    for index in header_rows
                    if index < len(grid) and col < len(grid[index]) and grid[index][col].strip()
                ]
                column_names.append(" / ".join(parts))
            row_names = _row_names(grid, header_rows[-1] + 1, corner)
        elif grid:
            header_pending = True
        fields = _fields_line(corner, column_names, row_names) if (column_names or corner) and not header_pending else ""
        text_rows = [" | ".join(cell for cell in row if cell) for row in grid]
        text = "\n".join(line for line in [fields, *text_rows] if line)
        record = {
            "number": number,
            "id": table_id,
            "rows": len(grid),
            "cols": max((len(row) for row in grid), default=0),
            "corner": corner,
            "column_names": column_names,
            "row_names": row_names,
            "caption": _table_caption(node),
            "header_pending": header_pending,
            "parent": parent or "",
            "fields_line": fields,
            "place": table_id,
        }
        self.tables.append(record)
        self.blocks.append(
            {
                "id": table_id,
                "index": self._paragraph_index,
                "empty": text == "",
                "kind": "table",
                "text": text,
                "table": record,
            }
        )
        for nested_node, nested_parent in nested:
            self.add_table(nested_node, parent=nested_parent)
        return record

    def _table_grid(self, node: ET.Element, table_id: str) -> tuple[list[list[str]], list[tuple[ET.Element, str]]]:
        rows: list[list[str]] = []
        nested: list[tuple[ET.Element, str]] = []
        for row_index, row in enumerate(_direct(node, "tr"), start=1):
            cells: list[str] = []
            for cell_index, cell in enumerate(_direct(row, "tc"), start=1):
                if _vmerge_continue(cell):
                    span = _grid_span(cell)
                    cells.extend([""] * span)
                    continue
                place = f"{table_id}:{row_index}:{cell_index}"
                text, found = self._cell_content(cell, place)
                cells.append(text)
                nested.extend(found)
                cells.extend([""] * (_grid_span(cell) - 1))
            if cells:
                rows.append(cells)
        return rows, nested

    def _cell_content(self, cell: ET.Element, place: str) -> tuple[str, list[tuple[ET.Element, str]]]:
        parts: list[str] = []
        nested: list[tuple[ET.Element, str]] = []
        for child in list(cell):
            tag = _local(child)
            if tag == "tbl":
                nested.append((child, place))
                parts.append(f"[Таблица {self._table_index + len(nested)}]")
                continue
            if tag == "p":
                text = self._paragraph_text(child, place)
                if text:
                    parts.append(text)
        return collapse_ws(" ".join(parts)), nested

    def _paragraph_text(self, node: ET.Element, place: str) -> str:
        parts: list[str] = []
        footnotes: list[str] = []
        self._walk(node, parts, footnotes, place)
        text = collapse_ws("".join(parts))
        if footnotes:
            lines = [text] if text else []
            lines.extend(footnotes)
            text = "\n".join(lines)
        return text

    def _walk(self, node: ET.Element, parts: list[str], footnotes: list[str], place: str) -> None:
        tag = _local(node)
        if tag in {"ins", "del"}:
            self.revisions += 1
        if tag in {"del", "delText"}:
            return
        if tag == "AlternateContent":
            choice = next((child for child in list(node) if _local(child) == "Choice"), None)
            fallback = next((child for child in list(node) if _local(child) == "Fallback"), None)
            source = choice if choice is not None else fallback
            if source is not None:
                before_parts = len(parts)
                before_figures = len(self.figures)
                self._walk(source, parts, footnotes, place)
                if fallback is not None and source is not fallback:
                    if len(self.figures) > before_figures and not self.figures[-1].get("filename"):
                        self._fill_figure_file(self.figures[-1], fallback)
                    elif len(parts) == before_parts and len(self.figures) == before_figures:
                        self._walk(fallback, parts, footnotes, place)
            return
        if tag in _DRAWING_TAGS:
            self._add_drawing_or_box(node, parts, place)
            return
        if tag == "txbxContent":
            text = collapse_ws(_plain_text(node))
            if text:
                parts.append(text)
            return
        if tag in {"footnoteReference", "endnoteReference"}:
            kind = "footnote" if tag == "footnoteReference" else "endnote"
            note_id = node.get(f"{_W}id") or ""
            label = "Сноска" if kind == "footnote" else "Концевая сноска"
            parts.append(f"[{label} {note_id}]")
            body = self.notes.get((kind, note_id))
            if body:
                footnotes.append(f"{label} {note_id}: {body}")
            else:
                self.skips.append(f"{label} {note_id}: текст не найден")
            return
        if tag == "t" and node.text:
            parts.append(node.text)
        elif tag == "tab":
            parts.append("\t")
        elif tag == "br":
            parts.append("\n")
        for child in list(node):
            self._walk(child, parts, footnotes, place)

    def _add_drawing_or_box(self, node: ET.Element, parts: list[str], place: str) -> None:
        if _has_image(node):
            self._add_figure(node, parts, place)
        text = ""
        for item in node.iter():
            if _local(item) == "txbxContent":
                text = collapse_ws((text + " " + _plain_text(item)).strip())
        if text:
            parts.append(text)
        elif not _has_image(node):
            self.skips.append(f"{place}: надпись без текста")

    def _add_figure(self, node: ET.Element, parts: list[str], place: str) -> None:
        number = len(self.figures) + 1
        parts.append(f"[Рисунок {number}]")
        rel_id = ""
        caption = ""
        for item in node.iter():
            rel_id = item.get(f"{_R}embed") or item.get(f"{_R}id") or item.get(f"{_R}link") or rel_id
            if _local(item) == "docPr" and not caption:
                caption = item.get("descr") or ""
        filename = self.rels.get(rel_id, "")
        self.figures.append(
            {
                "number": number,
                "filename": filename,
                "caption": caption,
                "place": place,
                "table": place if ":" in place else "",
            }
        )
        if not filename:
            self.skips.append(f"Рисунок {number}: имя файла не найдено")

    def _fill_figure_file(self, figure: dict, node: ET.Element) -> None:
        rel_id = ""
        for item in node.iter():
            rel_id = item.get(f"{_R}embed") or item.get(f"{_R}id") or item.get(f"{_R}link") or rel_id
        filename = self.rels.get(rel_id, "")
        if not filename:
            return
        figure["filename"] = filename
        message = f"Рисунок {figure['number']}: имя файла не найдено"
        if message in self.skips:
            self.skips.remove(message)

    def _table_id(self, number: int) -> str:
        if self.source_id:
            width = max(4, len(str(number)))
            return f"{self.source_id}-t{number:0{width}d}"
        return f"t{number:03d}"


def _fill_captions(state: _State) -> None:
    blocks = state.blocks
    for index, block in enumerate(blocks):
        if block.get("kind") == "table":
            record = next((row for row in state.tables if row["id"] == block["id"]), None)
            if record and not record.get("caption"):
                nearby = _nearby_caption(blocks, index, _TABLE_CAPTION)
                if nearby:
                    record["caption"] = nearby
        text = str(block.get("text") or "")
        if "[Рисунок " not in text:
            continue
        nearby = _nearby_caption(blocks, index, _FIGURE_CAPTION)
        if not nearby:
            continue
        for figure in state.figures:
            if figure.get("place") == block.get("id") and not figure.get("caption"):
                figure["caption"] = nearby


def _has_image(node: ET.Element) -> bool:
    for item in node.iter():
        if item.get(f"{_R}embed") or item.get(f"{_R}id") or item.get(f"{_R}link"):
            return True
        if _local(item) in {"blip", "imagedata"}:
            return True
    return False


def _nearby_caption(blocks: list[dict], index: int, pattern: re.Pattern[str]) -> str:
    for offset in (-1, 1):
        position = index + offset
        if position < 0 or position >= len(blocks):
            continue
        text = str(blocks[position].get("text") or "").strip()
        if pattern.match(text):
            return text
    return ""


def _plain_text(node: ET.Element) -> str:
    parts: list[str] = []

    def walk(item: ET.Element) -> None:
        tag = _local(item)
        if tag in {"del", "delText"}:
            return
        if tag in _DRAWING_TAGS or tag == "tbl":
            return
        if tag == "t" and item.text:
            parts.append(item.text)
        for child in list(item):
            walk(child)

    walk(node)
    return "".join(parts)


def _row_names(grid: list[list[str]], start: int, corner: str) -> list[str]:
    if not corner.strip():
        return []
    names = []
    for row in grid[start:]:
        if not row:
            continue
        value = row[0].strip()
        if not value or _NUMBER_RE.match(value):
            return []
        names.append(value)
    return names


def _table_caption(node: ET.Element) -> str:
    for item in node.iter():
        if _local(item) == "tblCaption":
            return item.get(f"{_W}val") or ""
    return ""


def _fields_line(corner: str, columns: list[str], rows: list[str]) -> str:
    parts = []
    if corner:
        parts.append(f"угол: {corner}")
    if columns:
        parts.append("столбцы: " + "; ".join(column for column in columns if column))
    if rows:
        parts.append("строки: " + "; ".join(rows))
    if not parts:
        return ""
    return "Поля таблицы: " + ". ".join(parts)


def _grid_span(cell: ET.Element) -> int:
    for item in cell.iter():
        if _local(item) == "gridSpan":
            try:
                return max(1, int(item.get(f"{_W}val") or "1"))
            except ValueError:
                return 1
    return 1


def _vmerge_continue(cell: ET.Element) -> bool:
    for item in cell.iter():
        if _local(item) != "vMerge":
            continue
        value = item.get(f"{_W}val")
        return value in {None, "", "continue"}
    return False


def _direct(node: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in list(node) if _local(child) == name]


def _local(node: ET.Element) -> str:
    return node.tag.split("}")[-1]


def _header_row_indexes_from_xml(node: ET.Element) -> list[int]:
    indexes = []
    for index, row in enumerate(_direct(node, "tr")):
        for item in row.iter():
            if _local(item) == "tblHeader":
                indexes.append(index)
                break
    return indexes
