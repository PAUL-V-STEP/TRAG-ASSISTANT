"""Команды утилиты подготовки текста."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from trag_prep.clean import clean_elements
from trag_prep.errors import PrepError
from trag_prep.catalogs import write_catalogs
from trag_prep.extract import extract_document
from trag_prep.parts import write_plan
from trag_prep.sources import source_id_for_extract
from trag_prep.inspect_doc import inspect_document
from trag_prep.io_text import write_json
from trag_prep.journal import Journal
from trag_prep.parse import parse_paragraphs
from trag_prep.build import build_document, trial_chunks
from trag_prep.profiles import PROJECT_ROOT, load_document, load_profile, load_project_env, merged_rules


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="trag_prep")
    sub = parser.add_subparsers(dest="command", required=True)

    new_cmd = sub.add_parser("new", help="осмотр документа")
    new_cmd.add_argument("source")
    new_cmd.add_argument("--profile", required=True)

    prepare_cmd = sub.add_parser("prepare", help="извлечение, разбор и очистка")
    prepare_cmd.add_argument("document_dir")

    build_cmd = sub.add_parser("build", help="предварительная сборка, нарезка и проверки")
    build_cmd.add_argument("document_dir")

    chunks_cmd = sub.add_parser("chunks", help="пробный расчёт нарезки")
    chunks_cmd.add_argument("document_dir")
    chunks_cmd.add_argument("--size", type=int)
    chunks_cmd.add_argument("--overlap", type=int)

    ui_cmd = sub.add_parser("ui", help="открыть формы")
    ui_cmd.add_argument("--port", type=int, default=8770)

    review_cmd = sub.add_parser("review", help="таблица решений")
    review_cmd.add_argument("document_dir")

    propose_cmd = sub.add_parser("propose", help="предложения P1–P4")
    propose_cmd.add_argument("document_dir")
    propose_cmd.add_argument("--allow-paid", action="store_true")
    propose_cmd.add_argument("--limit", type=float)

    args = parser.parse_args(argv)
    load_project_env()
    try:
        if args.command == "new":
            return _cmd_new(Path(args.source), args.profile)
        if args.command == "prepare":
            return _cmd_prepare(Path(args.document_dir))
        if args.command == "build":
            return _cmd_build(Path(args.document_dir))
        if args.command == "chunks":
            return _cmd_chunks(Path(args.document_dir), args.size, args.overlap)
        if args.command == "ui":
            from trag_prep.web.server import serve
            serve(args.port)
            return 0
        if args.command == "review":
            return _cmd_review(Path(args.document_dir))
        if args.command == "propose":
            return _cmd_propose(Path(args.document_dir), args.allow_paid, args.limit)
    except PrepError as exc:
        sys.stdout.write(f"{exc.happened}\nГде: {exc.where}\nЧто сделать: {exc.action}\n")
        return 1
    return 1


def _cmd_new(source: Path, profile: str) -> int:
    report = inspect_document(source, profile)
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return 0


def _cmd_prepare(document_dir: Path) -> int:
    if not document_dir.is_absolute():
        document_dir = (Path.cwd() / document_dir).resolve()
    document = load_document(document_dir)
    profile = load_profile(str(document["profile"]))
    source = Path(document["source"])
    if not source.is_absolute():
        source = PROJECT_ROOT / source
    journal = Journal(document_dir / "out" / "log.jsonl", str(document.get("id", document_dir.name)))
    extracted = extract_document(
        source,
        expected_sha256=document.get("sha256"),
        section_style=str(document.get("section_style") or profile.get("section_style")),
        source_id=source_id_for_extract(document),
    )
    paragraphs = extracted["blocks"]
    write_catalogs(document_dir, extracted, str(document.get("source_id") or "s01"))
    journal.add("extract", "message", str(source.name), "абзацы извлечены", "перейти к разбору")
    parsed = parse_paragraphs(paragraphs, document)
    for row in parsed:
        if row.get("unrecognized"):
            journal.add(
                "parse",
                "warning",
                row["id"],
                "текст без параграфа",
                "решить вопрос на экране «Решения»",
            )
        if not row.get("sequence_ok", True):
            journal.add(
                "parse",
                "warning",
                row["id"],
                "нарушена последовательность номеров",
                "проверить номер пункта",
            )
    rules = merged_rules(document_dir, str(document["profile"]))
    cleaned = clean_elements(
        parsed,
        rules,
        critical_words=list(profile.get("critical_words") or []),
        protected=list(document.get("protected") or []),
    )
    write_plan(document_dir, cleaned, str(document.get("source_id") or "s01"))
    out = document_dir / "out"
    write_json(out / "extract.json", paragraphs)
    write_json(out / "parsed.json", parsed)
    write_json(out / "cleaned.json", cleaned)
    journal.add("clean", "message", document_dir.name, "очистка выполнена", "проверить отчёт")
    journal.save()
    changed = sum(1 for row in cleaned if row["changes"])
    sys.stdout.write(
        f"абзацев {len(paragraphs)}, элементов {len(cleaned)}, изменено правилами {changed}\n"
    )
    return 0


def _resolve_dir(document_dir: Path) -> Path:
    if not document_dir.is_absolute():
        return (Path.cwd() / document_dir).resolve()
    return document_dir


def _cmd_build(document_dir: Path) -> int:
    result = build_document(_resolve_dir(document_dir), preview_only=False)
    sys.stdout.write(
        "предварительная сборка: "
        f"чанков {result['chunks']}, ссылок {result['links']}, "
        f"открытых вопросов {result['open_questions']}, final: false\n"
    )
    return 0


def _cmd_propose(document_dir: Path, allow_paid: bool, limit: float | None) -> int:
    from trag_prep.propose import propose_document

    result = propose_document(_resolve_dir(document_dir), allow_paid=allow_paid, limit_rub=limit)
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return 0


def _cmd_review(document_dir: Path) -> int:
    from trag_prep.questions import load_decisions

    rows = load_decisions(_resolve_dir(document_dir))
    for row in rows:
        sys.stdout.write(f"{row.get('id')}\t{row.get('type')}\t{row.get('target')}\t{row.get('status')}\n")
    sys.stdout.write(f"всего {len(rows)}\n")
    return 0


def _cmd_chunks(document_dir: Path, size: int | None, overlap: int | None) -> int:
    result = trial_chunks(_resolve_dir(document_dir), size, overlap)
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
