"""Консольное приложение TRAG-ассистента."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from assistant_api.logging_setup import configure_logging
from assistant_api.process_lock import DataDirectoryLocked, ProcessLock
from assistant_api.rag_pipeline import RAGPipeline
from assistant_api.settings import load_settings


def print_banner():
    print(
        """
╔══════════════════════════════════════════════════════════╗
║         TRAG Ассистент АЛ 3У-М6 (ProxyAPI)               ║
╚══════════════════════════════════════════════════════════╝
"""
    )
    print("Команды: /reset /state /trace /config /qa  |  exit для выхода\n")


def print_response(result: dict):
    print(f"\n{'─'*60}")
    print(f"📝 Вопрос: {result['query']}")
    print(f"{'─'*60}")
    if result.get("error_code"):
        print(f"\n💬 {result['answer']}")
        print(f"{'─'*60}\n")
        return
    if result.get("from_cache"):
        print(f"💾 Источник: КЕШ ({result.get('match_type')})")
    elif result.get("qa_decision") == "direct":
        print(f"📘 Источник: Q-A {result.get('qa_id')}")
    elif result.get("qa_decision") == "hybrid":
        print(f"📘 Источник: Q-A {result.get('qa_id')} (hybrid) + ProxyAPI")
    else:
        print(f"🌐 Источник: ProxyAPI ({result.get('model', 'LLM')})")
    print(f"\n💬 Ответ:\n{result['answer']}")
    print(f"{'─'*60}\n")


def print_config(settings):
    print(f"{'переменная':32} {'значение':40} источник")
    for name, val, src in settings.as_table():
        print(f"{name:32} {str(val)[:40]:40} {src}")


def run_console(args, settings) -> int:
    print_banner()
    if not os.getenv("PROXYAPI_API_KEY"):
        print("❌ PROXYAPI_API_KEY не установлен")
        return 1
    pipeline = RAGPipeline(
        settings=settings,
        rebuild_index=args.rebuild_index,
        rebuild_kb=args.rebuild_kb,
    )
    if args.rebuild_index:
        print(f"✅ Индекс {pipeline.index_version} пересобран")
        return 0
    print("✅ Система готова\n")
    last_trace = None

    while True:
        try:
            user_input = input("💭 Ваш вопрос: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n👋")
            break
        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit", "q"}:
            break
        if user_input == "/reset":
            pipeline.memory.reset()
            print("история очищена")
            continue
        if user_input == "/state":
            print(pipeline.memory.state.model_dump())
            if pipeline.memory.last_normalized:
                print(pipeline.memory.last_normalized.model_dump())
            continue
        if user_input.startswith("/trace"):
            parts = user_input.split()
            if len(parts) == 1 or parts[1] == "last":
                print(last_trace or "(нет)")
            else:
                pipeline.settings = pipeline.settings.with_overrides({"TRACE_MODE": parts[1]})
                print("TRACE_MODE", parts[1])
            continue
        if user_input == "/config":
            print_config(pipeline.settings)
            continue
        if user_input.startswith("/qa"):
            parts = user_input.split()
            if len(parts) > 1:
                pipeline.settings = pipeline.settings.with_overrides(
                    {"QA_MODE": parts[1], "QA_LAYER_ENABLED": parts[1] != "off"}
                )
                pipeline.qa.settings = pipeline.settings
                print("QA_MODE", parts[1])
            continue
        if user_input.lower() == "stats":
            print(pipeline.get_stats())
            continue
        if user_input.lower() == "clear":
            pipeline.cache.clear()
            print("кеш очищен")
            continue
        result = pipeline.query(user_input)
        last_trace = result.get("trace")
        print_response(result)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--print-config", action="store_true")
    parser.add_argument("--trace", choices=["off", "summary", "full"])
    parser.add_argument("--rebuild-index", action="store_true")
    parser.add_argument("--rebuild-kb", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    cli = {"TRACE_MODE": args.trace} if args.trace else {}
    settings = load_settings(cli_overrides=cli)
    if args.print_config:
        print_config(settings)
        return 0
    if settings.APP_MODE == "telegram" and not (args.rebuild_index or args.rebuild_kb):
        from assistant_api.telegram_bot import run_bot

        return run_bot(settings)
    mode = "rebuild-index" if args.rebuild_index else "console"
    try:
        with ProcessLock(settings.data_dir(), mode):
            configure_logging(settings)
            return run_console(args, settings)
    except DataDirectoryLocked as exc:
        print(str(exc), file=sys.stderr)
        return 75


if __name__ == "__main__":
    sys.exit(main() or 0)
