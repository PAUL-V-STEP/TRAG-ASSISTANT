"""qa_tool CLI."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from assistant_api.logging_setup import configure_logging
from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
from assistant_api.kb import load_kb_text
from assistant_api.qa_layer.loader import load_qa_base
from assistant_api.qa_layer.testing import run_tests
from assistant_api.qa_layer.validator import validate_qa
from assistant_api.settings import PROJECT_ROOT, get_settings, load_settings, setting_names

logger = logging.getLogger(__name__)


def _output(*args, **kwargs):
    logger.info("%s", " ".join(str(arg) for arg in args))


def _boot():
    load_dotenv(PROJECT_ROOT / ".env")
    return get_settings(reload=True)


def _pending_read_error(settings) -> bool:
    from assistant_api.qa_layer.commands import _pending_operations

    pending = _pending_operations(settings)
    if pending:
        _output(f"ERR незавершённая операция {pending[0].get('op_id')}; выполните review recover")
        return True
    return False


def cmd_config(settings):
    for name, val, src in settings.as_table(
        [n for n in setting_names() if n.startswith("QA_") or n.startswith("BATCH_")]
    ):
        _output(f"{name:32} {val!s:40} {src}")


def cmd_validate(settings, strict=False, ids=None):
    if _pending_read_error(settings):
        return 1
    text, path, _ = load_kb_text(settings)
    selected = set(ids or [])
    errors, warns, report = validate_qa(settings, text, path.name, strict=strict, ids=selected or None)
    for e in errors:
        _output(e)
    for w in warns:
        _output(w)
    _output(f"ошибок: {len(errors)}, предупреждений: {len(warns)}")
    reports_dir = settings.resolve_path("QA_REPORTS_DIR")
    reports_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    payload = {
        **report,
        "strict": bool(strict or settings.QA_VALIDATE_STRICT),
        "ids": sorted(selected),
        "errors": errors,
        "warnings": warns,
        "errors_count": len(errors),
        "warnings_count": len(warns),
    }
    (reports_dir / f"validation_{stamp}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    states = report.get("verified_states") or {}
    md = [
        "# Валидация qa_base.yaml",
        "",
        f"- Записей: {report.get('records', 0)}",
        f"- Ошибок: {len(errors)}",
        f"- Предупреждений: {len(warns)}",
        f"- kb_version: `{report.get('kb_version')}`",
        f"- SHA-256: `{report.get('qa_base_sha256')}`",
        f"- Strict: `{payload['strict']}`",
        "",
        "## Ошибки",
        *(errors or ["Нет"]),
        "",
        "## Предупреждения",
        *(warns or ["Нет"]),
        "",
        "## Состояние записей",
        *(f"- `{rid}`: {state}" for rid, state in sorted(states.items())),
        "",
    ]
    (reports_dir / f"validation_{stamp}.md").write_text("\n".join(md), encoding="utf-8")
    return 1 if errors else 0


def _pipeline_parts(settings):
    from assistant_api.accounting import SpendAccounting
    from assistant_api.index_manager import IndexManager
    from assistant_api.index_registry import IndexRegistry
    from assistant_api.llm_client import ProxyAPIClient
    from assistant_api.request_log import RequestLog

    _, _, kbv = load_kb_text(settings)
    request_log = RequestLog(settings) if settings.REQUEST_LOG_ENABLED else None
    registry = IndexRegistry(settings.resolve_path("INDEX_REGISTRY_DB"))
    if request_log:
        request_log.recover(registry)
    accounting = SpendAccounting(settings, request_log, registry)
    client = ProxyAPIClient(settings, accounting=accounting)
    client.request_log = request_log
    vs = IndexManager(settings, client, registry=registry).open_ready(kbv)
    return vs, kbv, client


def cmd_build(settings, rebuild=False, dry_run=False):
    code = cmd_validate(settings)
    if code:
        return code
    text, path, kbv = load_kb_text(settings)
    data = load_qa_base(settings.resolve_path("QA_BASE_FILE"))
    vs, kbv, _ = _pipeline_parts(settings)
    from assistant_api.qa_layer.store import QAStore

    store = QAStore(settings, vs, kbv)
    if dry_run:
        _output("dry-run: validate ok, records", len(data.get("records") or []))
        return 0
    stats = store.build(data.get("records") or [], rebuild=rebuild)
    if stats["added"] == stats["updated"] == stats["deleted"] == 0:
        _output("изменений нет")
    else:
        _output(stats)
    from assistant_api.qa_layer.items import items_enabled

    if items_enabled(settings):
        items = store.build_items(data.get("records") or [], rebuild=rebuild)
        _output(
            f"строки по пунктам ({settings.QA_ITEM_ROWS}, {settings.QA_ITEM_TEXT}): записей {items['records']}, "
            f"строк {items['rows']}, добавлено {items['added']}, обновлено {items['updated']}, удалено {items['deleted']}"
        )
    manifest_path = settings.resolve_path("QA_MANIFEST_FILE")
    if manifest_path and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        abbreviations = manifest.get("abbreviations") or []
        _output("аббревиатуры:", ", ".join(abbreviations) if abbreviations else "нет")
    from assistant_api.qa_layer.overlap import build_overlap_report

    report = build_overlap_report(settings, store)
    _output(f"перекрытия: необработанных {len(report['unreviewed'])}, см. {report['path']}")
    if report["unreviewed"]:
        _output(f"ВНИМАНИЕ: перекрытия формулировок без решения: {len(report['unreviewed'])}, см. {report['path']}")
    return 0


def cmd_overlap(settings, band_max=None, ids=None, strict=False):
    from assistant_api.qa_layer.overlap import build_overlap_report, working_band_max

    diagnostic = bool(ids) or (band_max is not None and float(band_max) != working_band_max(settings))
    if diagnostic:
        lock = ProcessLock(settings.data_dir(), "overlap-diag", "trag.qa.lock")
        try:
            lock.acquire()
        except DataDirectoryLocked:
            _output("ERR выполняется build")
            return 2
        lock.release()
    from assistant_api.chroma_client import open_chroma

    _, _, kbv = load_kb_text(settings)
    from assistant_api.qa_layer.store import QAStore

    class _ChromaOnly:
        def __init__(self, client):
            self.client = client

    store = QAStore(settings, _ChromaOnly(open_chroma(settings.chroma_dir())), kbv)
    try:
        report = build_overlap_report(
            settings,
            store,
            band_max=band_max,
            ids=set(ids) if ids else None,
        )
    except (RuntimeError, ValueError) as exc:
        _output(f"ERR {exc}")
        return 2
    for form in report["forms"]:
        if "O-05" in form["codes"]:
            _output(f"INFO O-05 {form['vid']} d_own={form['d_own']:.3f}")
    for item in report["pairs"]:
        for row in item["rows"]:
            for code in row["codes"]:
                gap = "" if row.get("gap") is None else f" gap={row['gap']:.3f}"
                level = "INFO" if code in {"O-04", "O-05"} else "WARN"
                _output(f"{level} {code} {row['vid']} ↔ {row['foreign_vid']} d={row['d_foreign']:.3f}{gap} ({item['class']})")
    _output(f"формулировок: {report['form_count']}, необработанных: {len(report['unreviewed'])}")
    if strict and report["unreviewed"]:
        return 1
    return 0


def _test_summary_comment(ok: int, n: int, skipped: int = 0) -> str:
    fail = n - ok
    if n == 0:
        return f"все пропущены ({skipped})" if skipped else "нет тестов"
    if fail == 0:
        return f"все {ok} прошли"
    if ok == 0:
        return f"все {n} не прошли"
    if fail == 1:
        return f"почти всё ок ({ok} прошли, {fail} нет)"
    return f"{ok} прошли, {fail} нет"


def cmd_test(settings, ignore_verified=False, types=None, as_json=False):
    from assistant_api.qa_layer.runtime import QARuntime

    captured = io.StringIO()
    with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
        vs, kbv, client = _pipeline_parts(settings)
        rt = QARuntime(
            settings.with_overrides({"QA_LAYER_ENABLED": True, "QA_MODE": settings.QA_TOOL_MODE}),
            vs,
            kbv,
        )
        results = run_tests(settings, rt, llm_client=client, types=types, ignore_verified=ignore_verified)
    time.sleep(0.4)
    sys.stdout.flush()
    sys.stderr.flush()

    order = ("match", "contrast", "no_match", "dialog")
    by = {}
    for r in results:
        by.setdefault(r.get("type"), []).append(r)
    summary = {}
    stats_lines = []
    fail_lines = []
    for typ in [*order, *[t for t in by if t not in order]]:
        items = by.get(typ) or []
        if not items:
            continue
        real = [x for x in items if x.get("status") != "skipped"]
        ok = sum(1 for x in real if x.get("pass"))
        skipped = len(items) - len(real)
        summary[typ] = {"n": len(real), "ok": ok, "skipped": skipped}
        line = f"{typ}: {ok}/{len(real)}"
        note = _test_summary_comment(ok, len(real), skipped)
        if skipped:
            note += f", пропущено {skipped}"
        stats_lines.append(f"{line:<22} ← {note}")
        for x in items:
            if x.get("pass") is False:
                fail_lines.append(f" FAIL {x.get('id')} got {x.get('got_id')} {x.get('reason')}")
    _output("\n".join(stats_lines), flush=True)
    if fail_lines:
        _output("\n" + "\n".join(fail_lines), flush=True)
    if as_json:
        _output(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, default=str)[:8000])
    reports = settings.resolve_path("QA_REPORTS_DIR")
    reports.mkdir(parents=True, exist_ok=True)
    out = reports / f"test_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
    match = summary.get("match") or {"n": 1, "ok": 0}
    rate = match["ok"] / match["n"] if match["n"] else 1
    real_match = [row for row in results if row.get("type") == "match" and row.get("status") != "skipped"]
    direct_count = sum(row.get("decision") == "direct" for row in real_match)
    direct_rate = direct_count / len(real_match) if real_match else 1
    contrast_errors = sum(
        row.get("pass") is False for row in results if row.get("type") == "contrast"
    )
    no_match_errors = sum(
        row.get("pass") is False for row in results if row.get("type") == "no_match"
    )
    _output(
        f"direct: {direct_count}/{len(real_match)} ({direct_rate:.1%}); "
        f"contrast errors: {contrast_errors}; no_match errors: {no_match_errors}"
    )
    if (
        rate < settings.QA_TEST_FAIL_UNDER_MATCH
        or direct_rate < settings.QA_TEST_MIN_DIRECT_SHARE
        or contrast_errors > settings.QA_TEST_MAX_CONTRAST_ERRORS
        or no_match_errors > settings.QA_TEST_MAX_NOMATCH_ERRORS
    ):
        return 1
    return 0


def cmd_ask(settings, question, generate=False):
    from assistant_api.context import RequestContext
    from assistant_api.normalization.history import DialogMemory
    from assistant_api.normalization.pipeline import normalize_query
    from assistant_api.qa_layer.runtime import QARuntime
    from assistant_api.qa_layer.responder import format_direct

    vs, kbv, client = _pipeline_parts(settings)
    rt = QARuntime(settings.with_overrides({"QA_LAYER_ENABLED": True}), vs, kbv)
    mem = DialogMemory(settings)
    ctx = RequestContext(request_no=1, session_id="qa_tool:ask", source="batch")
    if client.request_log:
        client.request_log.create_request(ctx, question)
        client._accounting.preflight(question, request_uuid=ctx.request_uuid, origin=ctx.origin)
    nq = normalize_query(question, mem, None, kbv, settings, request_uuid=ctx.request_uuid)
    dec = rt.lookup(
        nq,
        ignore_verified=settings.QA_TOOL_IGNORE_VERIFIED,
        request_uuid=ctx.request_uuid,
        llm_client=client,
    )
    _output("standalone:", nq.standalone)
    _output("canonical:", nq.canonical)
    _output("decision:", dec.decision, dec.qa_id, dec.reason)
    for c in dec.candidates:
        _output(" cand", c)
    ref_notices = []
    if dec.decision == "direct":
        from assistant_api.external_docs import qa_record_notices

        ref_notices = qa_record_notices(dec.record, settings)
        _output(format_direct(dec, ref_notices=ref_notices))
    if client.request_log:
        client.request_log.finalize(
            ctx,
            {
                "status": "ok",
                "answer": "",
                "answer_source": "none",
                "normalized": nq,
                "qa_candidates": dec.candidates,
                "ref_notices": [notice.as_dict() for notice in ref_notices],
            },
        )
    return 0


def cmd_list(settings, **filt):
    data = load_qa_base(settings.resolve_path("QA_BASE_FILE"))
    for r in data.get("records") or []:
        if filt.get("intent") and r.get("intent") != filt["intent"]:
            continue
        q = (r.get("question") or "")[:60]
        _output(f"{r['id']:6} {r.get('intent'):16} {str(r.get('node')):16} {q}")
    return 0


def cmd_show(settings, qid):
    data = load_qa_base(settings.resolve_path("QA_BASE_FILE"))
    for r in data.get("records") or []:
        if r["id"] == qid:
            _output(json.dumps(r, ensure_ascii=False, indent=2))
            return 0
    _output("не найдено", qid)
    return 1


def cmd_clear(settings, yes=False, stale_only=False):
    vs, kbv, _ = _pipeline_parts(settings)
    prefix = settings.QA_COLLECTION_PREFIX
    names = [c.name for c in vs.client.list_collections() if c.name.startswith(prefix)]
    if stale_only:
        current = f"{prefix}{kbv}"
        names = [n for n in names if n != current and not n.startswith(f"{current}__")]
    _output("будет удалено:", names)
    if not yes and settings.QA_TOOL_CONFIRM:
        ans = input("да/yes: ").strip().lower()
        if ans not in ("да", "yes"):
            return 1
    for n in names:
        if not n.startswith(prefix):
            continue
        vs.client.delete_collection(n)
    mpath = settings.resolve_path("QA_MANIFEST_FILE")
    if mpath and mpath.exists() and not stale_only:
        mpath.unlink()
    _output("готово")
    return 0


def cmd_stats(settings):
    vs, kbv, _ = _pipeline_parts(settings)
    mpath = settings.resolve_path("QA_MANIFEST_FILE")
    man = json.loads(mpath.read_text(encoding="utf-8")) if mpath.exists() else {}
    _output("kb_version", kbv, "manifest", man.get("kb_version"), "устарела" if man.get("kb_version") != kbv else "актуальна")
    _output("vectors", man.get("vectors"), "records", man.get("records"))
    return 0


def cmd_calibrate(settings, write=False):
    _output("calibrate: используйте сетку QA_CALIBRATE_* (упрощённый прогон test)")
    return cmd_test(settings, ignore_verified=True)


def cmd_export(settings, fmt="md", out=None):
    data = load_qa_base(settings.resolve_path("QA_BASE_FILE"))
    lines = ["id\tquestion\tanswer\tfacts"]
    for r in data.get("records") or []:
        lines.append(f"{r['id']}\t{r['question']}\t{r['answer']}\t{r.get('facts')}")
    text = "\n".join(lines)
    if out:
        Path(out).write_text(text, encoding="utf-8")
    else:
        _output(text[:4000])
    return 0


def cmd_manual(settings):
    _output("qa_tool manual: введите вопрос (пустая строка — выход)")
    while True:
        q = input("> ").strip()
        if not q or q == "/quit":
            break
        cmd_ask(settings, q)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="qa_tool")
    p.add_argument("--base")
    p.add_argument("--tests")
    p.add_argument("--json", action="store_true")
    p.add_argument("--quiet", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("config")
    val = sub.add_parser("validate")
    val.add_argument("--strict", action="store_true")
    val.add_argument("--ids")
    b = sub.add_parser("build")
    b.add_argument("--rebuild", action="store_true")
    b.add_argument("--dry-run", action="store_true")
    t = sub.add_parser("test")
    t.add_argument("--no-build", action="store_true")
    t.add_argument("--ignore-verified", action="store_true")
    t.add_argument("--type")
    t.add_argument("--mode")
    a = sub.add_parser("ask")
    a.add_argument("question")
    a.add_argument("--generate", action="store_true")
    sub.add_parser("list")
    sh = sub.add_parser("show")
    sh.add_argument("id")
    cl = sub.add_parser("clear")
    cl.add_argument("--yes", action="store_true")
    cl.add_argument("--stale-only", action="store_true")
    sub.add_parser("stats")
    cal = sub.add_parser("calibrate")
    cal.add_argument("--write", action="store_true")
    ex = sub.add_parser("export")
    ex.add_argument("--format", default="md")
    ex.add_argument("--out")
    sub.add_parser("manual")
    overlap = sub.add_parser("overlap")
    overlap.add_argument("--band-max", type=float)
    overlap.add_argument("--ids")
    overlap.add_argument("--strict", action="store_true")
    v = sub.add_parser("verify")
    v.add_argument("id", nargs="?")
    v.add_argument("--by")
    v.add_argument("--from", dest="review_from")
    v.add_argument("--ids")
    v.add_argument("--adopt", action="store_true")
    v.add_argument("--note", default="")
    for name, reason in (("disable", "note"), ("invalidate", "reason"), ("unverify", "reason")):
        command = sub.add_parser(name)
        command.add_argument("id")
        command.add_argument("--by", required=True)
        command.add_argument("--reason", required=(name != "disable"))
        command.add_argument("--note", required=(name != "unverify"))
    review = sub.add_parser("review")
    review_sub = review.add_subparsers(dest="review_cmd", required=True)
    review_export = review_sub.add_parser("export")
    review_export.add_argument("--ids")
    review_export.add_argument("--batch", type=int)
    review_export.add_argument("--unverified-only", action="store_true")
    review_export.add_argument("--similarity", action="store_true")
    review_sub.add_parser("status")
    review_sub.add_parser("recover")
    similarity = review_sub.add_parser("similarity")
    similarity.add_argument("similarity_key", nargs="?")
    similarity.add_argument("--from", dest="similarity_from")
    similarity.add_argument("--decision", choices=("false_positive", "fix"))
    similarity.add_argument("--by")
    similarity.add_argument("--note", default="")
    direct = review_sub.add_parser("direct")
    direct.add_argument("--since")
    direct.add_argument("--from", dest="direct_from")
    direct.add_argument("--by", default="")
    overlap_review = review_sub.add_parser("overlap")
    overlap_review.add_argument("overlap_key")
    overlap_review.add_argument("--decision", choices=("accepted", "fix"), required=True)
    overlap_review.add_argument("--by", required=True)
    overlap_review.add_argument("--note", required=True)
    args = p.parse_args(argv)

    cli = {}
    if args.base:
        cli["QA_BASE_FILE"] = args.base
    if args.tests:
        cli["QA_TESTS_FILE"] = args.tests
    settings = load_settings(cli_overrides=cli)

    write_commands = {"build", "test", "ask", "clear", "stats", "calibrate", "manual", "verify", "disable", "invalidate", "unverify"}
    from assistant_api.qa_layer.overlap import working_band_max

    overlap_writes = args.cmd == "overlap" and not args.ids and (
        args.band_max is None or float(args.band_max) == working_band_max(settings)
    )
    is_write = (args.cmd in write_commands and not (args.cmd == "test" and args.no_build)) or overlap_writes or (args.cmd == "review" and args.review_cmd in {"similarity", "recover", "overlap"}) or (args.cmd == "review" and args.review_cmd == "direct" and args.direct_from)
    is_qa_read = args.cmd == "validate" or (args.cmd == "test" and args.no_build) or (args.cmd == "review" and args.review_cmd in {"export", "status"}) or (args.cmd == "review" and args.review_cmd == "direct" and not args.direct_from)
    if is_write:
        try:
            with ProcessLock(settings.data_dir(), args.cmd):
                with ProcessLock(settings.data_dir(), args.cmd, "trag.qa.lock"):
                    configure_logging(settings)
                    return _dispatch(args, settings)
        except DataDirectoryLocked as exc:
            _output(str(exc), file=sys.stderr)
            return 75
    if is_qa_read:
        try:
            with ProcessLock(settings.data_dir(), args.cmd, "trag.qa.lock"):
                configure_logging(settings)
                return _dispatch(args, settings)
        except DataDirectoryLocked as exc:
            _output(str(exc), file=sys.stderr)
            return 75
    configure_logging(settings)
    return _dispatch(args, settings)


def _dispatch(args, settings):
    if args.cmd == "config":
        return cmd_config(settings)
    if args.cmd == "validate":
        return cmd_validate(settings, strict=args.strict, ids=args.ids.split(",") if args.ids else None)
    if args.cmd == "build":
        return cmd_build(settings, rebuild=args.rebuild, dry_run=args.dry_run)
    if args.cmd == "overlap":
        return cmd_overlap(settings, band_max=args.band_max, ids=args.ids.split(",") if args.ids else None, strict=args.strict)
    if args.cmd == "test":
        types = args.type.split(",") if args.type else None
        st = settings
        if args.mode:
            st = settings.with_overrides({"QA_TOOL_MODE": args.mode})
        return cmd_test(
            st,
            ignore_verified=args.ignore_verified or st.QA_TOOL_IGNORE_VERIFIED,
            types=types,
            as_json=args.json,
        )
    if args.cmd == "ask":
        return cmd_ask(settings, args.question, generate=args.generate)
    if args.cmd == "list":
        return cmd_list(settings)
    if args.cmd == "show":
        return cmd_show(settings, args.id)
    if args.cmd == "clear":
        return cmd_clear(settings, yes=args.yes, stale_only=args.stale_only)
    if args.cmd == "stats":
        return cmd_stats(settings)
    if args.cmd == "calibrate":
        return cmd_calibrate(settings, write=args.write)
    if args.cmd == "export":
        return cmd_export(settings, fmt=args.format, out=args.out)
    if args.cmd == "manual":
        return cmd_manual(settings)
    if args.cmd == "verify":
        from assistant_api.qa_layer import commands
        if args.review_from:
            commands.verify_from(
                settings,
                Path(args.review_from),
                ids=set(args.ids.split(",")) if args.ids else None,
                by=args.by,
            )
            return 0
        if args.adopt and args.id and args.by:
            commands.adopt_record(settings, args.id, args.by, args.note)
            return 0
        _output("verify требует --from <review.md> или <id> --adopt --by <имя>")
        return 1
    if args.cmd == "disable":
        from assistant_api.qa_layer.commands import disable_record
        disable_record(settings, args.id, args.by, args.note)
        return 0
    if args.cmd == "invalidate":
        from assistant_api.qa_layer.commands import invalidate_record
        invalidate_record(settings, args.id, args.by, args.reason, args.note)
        return 0
    if args.cmd == "unverify":
        from assistant_api.qa_layer.commands import unverify_record
        unverify_record(settings, args.id, args.by, args.reason)
        return 0
    if args.cmd == "review":
        from assistant_api.qa_layer import commands
        if args.review_cmd in {"status", "export"} and _pending_read_error(settings):
            return 1
        if args.review_cmd == "status":
            _output(commands.review_status(settings))
            return 0
        if args.review_cmd == "recover":
            commands.review_recover(settings)
            return 0
        if args.review_cmd == "export":
            if args.similarity:
                _output(commands.similarity_export(settings))
            else:
                _output(
                    commands.review_export(
                        settings,
                        ids=args.ids.split(",") if args.ids else None,
                        batch=args.batch,
                        unverified_only=args.unverified_only,
                    )
                )
            return 0
        if args.review_cmd == "similarity":
            if args.similarity_from:
                return commands.review_similarity_from(settings, Path(args.similarity_from), args.by)
            if not all((args.similarity_key, args.decision, args.by)):
                return 1
            commands.review_similarity(
                settings,
                args.similarity_key,
                args.decision,
                args.by,
                args.note,
            )
            return 0
        if args.review_cmd == "overlap":
            from assistant_api.qa_layer.overlap import review_overlap

            try:
                from assistant_api.qa_layer.overlap import report_freshness

                manifest_path = settings.resolve_path("QA_MANIFEST_FILE")
                manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
                fresh, _reason = report_freshness(settings, manifest)
                if fresh:
                    report = json.loads(Path(manifest["overlap_report"]["path"]).with_suffix(".json").read_text(encoding="utf-8"))
                    pair = next((item for item in report["pairs"] if item["overlap_key"] == args.overlap_key), None)
                    if pair:
                        for row in pair["rows"]:
                            if any(code in row["codes"] for code in ("O-01", "O-02", "O-03")):
                                _output(f"{row['vid']} ↔ {row['foreign_vid']} {','.join(row['codes'])}")
                review_overlap(settings, args.overlap_key, args.decision, args.by, args.note)
            except ValueError as exc:
                _output(f"ERR {exc}")
                return 1
            return 0
        if args.review_cmd == "direct":
            from assistant_api.qa_layer.direct_review import apply_direct_packet, export_direct_packet

            if args.direct_from:
                text = Path(args.direct_from).read_text(encoding="utf-8")
                count = apply_direct_packet(settings, text, args.by or "")
                _output(f"direct_reviewed: {count}")
                return 0
            _output(export_direct_packet(settings, args.since or "1970-01-01"))
            return 0
    return 1


if __name__ == "__main__":
    sys.exit(main() or 0)
