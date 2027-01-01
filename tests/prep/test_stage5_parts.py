"""План частей и карточка конфликта варианта. Данные вымышленные."""

from __future__ import annotations

from pathlib import Path

from trag_prep.glossary import save_entries
from trag_prep.parts import plan_parts
from trag_prep.questions import ensure_questions


def test_short_document_is_one_part() -> None:
    cleaned = [
        {"id": "p001", "kind": "heading", "text": "1. Раздел"},
        {"id": "p002", "kind": "item", "text": "1.1. Короткий пункт."},
    ]
    parts = plan_parts(cleaned, prompt="P1", limit=6000)
    assert len(parts) == 1
    assert parts[0]["from_id"] == "p001"
    assert parts[0]["to_id"] == "p002"


def test_item_and_list_stay_in_one_part() -> None:
    cleaned = [
        {"id": "p001", "kind": "item", "text": "1.1. " + ("пункт " * 20)},
        {"id": "p002", "kind": "list_item", "text": "- строка списка"},
        {"id": "p003", "kind": "item", "text": "1.2. Следующий пункт."},
    ]
    parts = plan_parts(cleaned, prompt="P1", limit=80)
    first = parts[0]["ids"]
    assert "p001" in first
    assert "p002" in first
    assert "p003" not in first


def test_shared_variant_creates_decision(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    doc.mkdir()
    (doc / "document.yaml").write_text("id: sample\nprofile: general\nglossary: {}\n", encoding="utf-8")
    save_entries(
        doc,
        [
            {"canonical": "щит управления", "variants": ["пульт"], "replace_in_text": True, "status": "approved"},
            {"canonical": "шкаф пуска", "variants": ["пульт"], "replace_in_text": True, "status": "approved"},
        ],
    )
    rows = ensure_questions(doc, [], [])
    conflict = [row for row in rows if row.get("type") == "synonym_conflict"]
    assert len(conflict) == 1
    assert "пульт" in conflict[0]["question"]
