"""Извлечение абзацев из .docx стандартными средствами Python."""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from trag_prep.errors import PrepError
from trag_prep.io_text import collapse_ws, sha256_file

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_STOP_TAGS = {
    "tbl": "таблица",
    "drawing": "рисунок",
    "pict": "рисунок",
    "object": "вложенный объект",
    "footnoteReference": "сноска",
    "endnoteReference": "сноска",
    "txbxContent": "надпись",
    "ins": "исправление",
    "del": "исправление",
}


def extract_docx(
    path: Path,
    *,
    expected_sha256: str | None = None,
    section_style: str = "numbered",
) -> list[dict]:
    if path.suffix.lower() == ".doc":
        raise PrepError(
            "Файл .doc не принимается.",
            str(path),
            "сохранить документ как .docx и указать новый файл",
        )
    if path.suffix.lower() != ".docx":
        raise PrepError(
            "Нужен файл .docx.",
            str(path),
            "указать файл с расширением .docx",
        )
    if not path.is_file():
        raise PrepError("Файл не найден.", str(path), "проверить путь к исходнику")
    digest = sha256_file(path)
    if expected_sha256 and digest != expected_sha256:
        raise PrepError(
            "Хеш исходника не совпадает с записанным.",
            str(path),
            "вернуть исходный файл или обновить хеш в настройках документа",
        )
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise PrepError(
            "Файл не читается как документ Word.",
            str(path),
            "сохранить документ заново как .docx",
        ) from exc

    root = ET.fromstring(xml)
    _assert_supported(root, section_style)
    body = root.find(f"{_W}body")
    if body is None:
        raise PrepError("В документе нет текста.", str(path), "проверить исходный файл")

    paragraphs: list[dict] = []
    for index, node in enumerate(body.findall(f"{_W}p"), start=1):
        raw = _paragraph_text(node)
        text = collapse_ws(raw)
        paragraphs.append(
            {
                "id": f"p{index:03d}",
                "index": index,
                "empty": text == "",
                "text": text,
            }
        )
    return paragraphs


def _paragraph_text(node: ET.Element) -> str:
    parts: list[str] = []
    for child in node.iter():
        tag = child.tag.split("}")[-1]
        if tag == "t" and child.text:
            parts.append(child.text)
        elif tag == "tab":
            parts.append("\t")
        elif tag == "br":
            parts.append("\n")
    return "".join(parts)


def _assert_supported(root: ET.Element, section_style: str) -> None:
    for node in root.iter():
        tag = node.tag.split("}")[-1]
        if tag in _STOP_TAGS:
            raise PrepError(
                f"В документе есть {_STOP_TAGS[tag]}.",
                tag,
                "убрать это место или исключить его утверждённым решением",
            )
        if tag == "numPr" and section_style != "word_auto_number":
            raise PrepError(
                "В документе есть автоматическая нумерация Word.",
                "numPr",
                "выбрать в профиле вид разделов «автонумерация Word» или убрать нумерацию",
            )
