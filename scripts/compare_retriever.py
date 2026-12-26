"""Офлайн-сравнение отбора разделов на формулировках qa_base (ТЗ 1.4.24, 0.29, 14 п. 83).

Обращений к моделям нет: embeddings формулировок берутся из коллекции Q-A. Реестр и Chroma
читаются из временных копий, рабочие данные не изменяются. H1, H2 и H3 не используются.
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.assembly import SectionAssembler
from assistant_api.chroma_client import open_chroma
from assistant_api.evaluate_ragas import _matches_expected_section
from assistant_api.index_registry import IndexRegistry
from assistant_api.indexing import (
    compute_index_version,
    index_collection_name,
    index_components,
    kb_source_path,
)
from assistant_api.kb import load_kb_text
from assistant_api.normalization.text_clean import tokenize
from assistant_api.qa_layer.facts import facts_found
from assistant_api.qa_layer.loader import load_qa_base
from assistant_api.qa_layer.store import collection_name
from assistant_api.reference_prompt import ReferencePromptBuilder
from assistant_api.references import extract_references, load_reference_catalog
from assistant_api.retrieval import BM25Index, HybridRetriever, bm25_tokens
from assistant_api.section_chunking import parse_canonical_sections
from assistant_api.settings import PROJECT_ROOT, load_settings

VARIANTS = {
    "Словоформы, 3 раздела (до 1.4.24)": (tokenize, 3),
    "Леммы, 4 раздела (1.4.24)": (bm25_tokens, 4),
}
MIN_SECTIONS = 240
MIN_FACTS = 246
MAX_LOST_SECTIONS = 0
MAX_LOST_FACTS = 1
R01_QUESTION = "Какие виды технического обслуживания предусмотрены для автолифта АЛ 3У-М6?"
R01_SECTION = "4.3.1"


def copy_data(settings, target: Path) -> tuple[Path, Path]:
    """Копии открываются на запись, рабочие файлы — только на чтение."""
    registry = target / "index_registry.sqlite"
    source_db = settings.resolve_path("INDEX_REGISTRY_DB")
    chroma = target / "chroma_db"
    shutil.copytree(settings.chroma_dir(), chroma)
    for source, copy in ((source_db, registry), (settings.chroma_dir() / "chroma.sqlite3", chroma / "chroma.sqlite3")):
        left = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)
        right = sqlite3.connect(copy)
        try:
            left.backup(right)
        finally:
            left.close()
            right.close()
    return registry, chroma


def source_in_context(source: str, documents: list[dict[str, Any]]) -> bool:
    """«Раздел N. Общие положения» — вводная часть раздела N до первого подраздела."""
    if source.startswith("Раздел "):
        number = source.split()[1]
        return any(
            str((doc.get("metadata") or {}).get("section_path") or "").split(" › ")[-1].startswith(number + " ")
            for doc in documents
        )
    return any(_matches_expected_section(document, source) for document in documents)


def load_questions(collection, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {str(record["id"]): record for record in records if record.get("status") == "active"}
    stored = collection.get(include=["documents", "metadatas", "embeddings"])
    rows = [
        {"id": item_id, "question": text, "embedding": embedding, "record": by_id[str(meta["qa_id"])]}
        for item_id, text, meta, embedding in zip(
            stored["ids"], stored["documents"], stored["metadatas"], stored["embeddings"]
        )
        if str(meta["qa_id"]) in by_id
    ]
    return sorted(rows, key=lambda row: row["id"])


def compare(settings, index_version: str | None = None, qa_collection: str | None = None) -> dict[str, Any]:
    kb_text, kb_path, kb_version = load_kb_text(settings)
    qa_collection = qa_collection or collection_name(settings, kb_version)
    records = load_qa_base(settings.resolve_path("QA_BASE_FILE"))["records"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        registry_path, chroma_path = copy_data(settings, Path(temporary))
        registry = IndexRegistry(registry_path)
        if index_version is None:
            index_version = compute_index_version(index_components(settings, kb_version))
        client = open_chroma(chroma_path)
        collection = client.get_collection(index_collection_name(index_version))
        questions = load_questions(client.get_collection(qa_collection), records)
        retriever = HybridRetriever.from_chroma(collection, registry, index_version)
        assembler = SectionAssembler(
            collection, registry, index_version, kb_text,
            section_max_chars=settings.SECTION_MAX_CHARS,
            window_radius=settings.SECTION_WINDOW_RADIUS,
            min_unit_chars=settings.CONTEXT_MIN_UNIT_CHARS,
        )
        catalog = load_reference_catalog(settings.resolve_path("MISSING_DOCS_FILE"))
        sections = parse_canonical_sections(
            kb_text,
            source_path=kb_source_path(kb_path),
            heading_max_chars=settings.HEADING_MAX_CHARS,
            section_context_prefix=settings.SECTION_CONTEXT_PREFIX.strip(),
        )
        references = extract_references(kb_text, sections, catalog=catalog)
        variants = {}
        for name, (token_fn, units) in VARIANTS.items():
            retriever.bm25 = BM25Index(retriever.embedding_texts, token_fn=token_fn)
            rows = {}
            for item in questions:
                ranking = retriever.rank(
                    item["question"], item["embedding"],
                    semantic_k=settings.RETRIEVER_CANDIDATE_K,
                    lexical_k=settings.RETRIEVER_LEXICAL_K,
                    semantic_weight=settings.RETRIEVER_SEMANTIC_WEIGHT,
                    lexical_weight=settings.RETRIEVER_LEXICAL_WEIGHT,
                    context_units_k=units,
                    mmr_lambda=settings.RETRIEVER_MMR_LAMBDA,
                )
                builder = ReferencePromptBuilder(settings, registry, index_version, references, catalog)
                assembled = assembler.assemble_selected(
                    ranking.sections,
                    request_uuid="compare",
                    context_max_chars=settings.CONTEXT_MAX_CHARS,
                    budget_extras=builder.budget_extras,
                )
                added = [result for result in assembled["results"] if result.added]
                documents = [document for result in added for document in result.context_docs]
                record = item["record"]
                rows[item["id"]] = {
                    "question": item["question"],
                    "section": all(source_in_context(str(source), documents) for source in record["source"]),
                    "facts": facts_found(record["facts"], assembled["context"]),
                    "chars": len(assembled["context"]),
                    "budget_chars": sum(result.budget_chars for result in added),
                    "r01_mode": next(
                        (
                            result.context_unit["mode"]
                            for result in added
                            if any(_matches_expected_section(doc, R01_SECTION) for doc in result.context_docs)
                        ),
                        None,
                    ),
                }
            variants[name] = rows
        client._system.stop() if hasattr(client, "_system") else None
    before, after = variants.values()
    r01 = [key for key, row in after.items() if row["question"] == R01_QUESTION]
    result = {
        "index_version": index_version,
        "qa_collection": qa_collection,
        "variants": variants,
        "lost_sections": [key for key in before if before[key]["section"] and not after[key]["section"]],
        "lost_facts": [key for key in before if before[key]["facts"] and not after[key]["facts"]],
        "r01": {name: rows[r01[0]]["r01_mode"] if r01 else None for name, rows in variants.items()},
    }
    result["accepted"] = (
        sum(row["section"] for row in after.values()) >= MIN_SECTIONS
        and sum(row["facts"] for row in after.values()) >= MIN_FACTS
        and len(result["lost_sections"]) <= MAX_LOST_SECTIONS
        and len(result["lost_facts"]) <= MAX_LOST_FACTS
        and result["r01"][list(variants)[1]] is not None
    )
    return result


def report_text(result: dict[str, Any]) -> str:
    lines = [
        "# Офлайн-сравнение отбора разделов (ТЗ 1.4.24, 14 п. 83)",
        "",
        f"Индекс `{result['index_version']}`, формулировки `{result['qa_collection']}`. Обращений к моделям нет.",
        "Вариант выбран по этим же формулировкам, поэтому сравнение не является независимой проверкой.",
        "",
        "| Вариант | Разделы | Факты | Средняя длина | Наибольший расход бюджета | 4.3.1 для r01 |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for name, rows in result["variants"].items():
        values = list(rows.values())
        lines.append(
            f"| {name} | {sum(row['section'] for row in values)}/{len(values)} | "
            f"{sum(row['facts'] for row in values)}/{len(values)} | "
            f"{sum(row['chars'] for row in values) / len(values):.0f} | "
            f"{max(row['budget_chars'] for row in values)} | {result['r01'][name] or 'нет'} |"
        )
    after = list(result["variants"].values())[1]
    lines.extend(
        [
            "",
            f"Критерий: разделы ≥ {MIN_SECTIONS}, факты ≥ {MIN_FACTS}, потерянных разделов ≤ {MAX_LOST_SECTIONS}, "
            f"потерянных фактов ≤ {MAX_LOST_FACTS}, 4.3.1 в контексте r01.",
            f"**Итог: {'пройден' if result['accepted'] else 'не пройден'}**",
            "",
            f"Потеряны разделы: {', '.join(result['lost_sections']) or 'нет'}  ",
            f"Потеряны факты: {', '.join(result['lost_facts']) or 'нет'}",
            "",
            "## Остаются без раздела или фактов",
            "",
        ]
    )
    lines.extend(
        f"- `{key}` {row['question']} — раздел: {'да' if row['section'] else 'нет'}, "
        f"факты: {'да' if row['facts'] else 'нет'}"
        for key, row in after.items()
        if not row["section"] or not row["facts"]
    )
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index-version")
    parser.add_argument("--qa-collection")
    parser.add_argument("--report", type=Path, default=PROJECT_ROOT / "reports" / "retriever_compare_1.4.24.md")
    args = parser.parse_args(argv)
    # Отбор разделов 6.8 есть только у индекса CHUNKER_VERSION=2, независимо от .env.
    settings = load_settings().with_overrides({"CHUNKER_VERSION": "2"})
    result = compare(settings, args.index_version, args.qa_collection)
    args.report.write_text(report_text(result), encoding="utf-8", newline="\n")
    print(f"Критерий {'пройден' if result['accepted'] else 'не пройден'}; отчёт: {args.report}")
    return 0 if result["accepted"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
