"""Загрузка руководства в реестр норм. Модель не вызывается."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from assistant_api.norms.store import NormsStore
from assistant_api.settings import PROJECT_ROOT


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Реестр норм")
    parser.add_argument("command", choices=("load", "ui"))
    parser.add_argument("--db", default=str(PROJECT_ROOT / "data" / "norms.db"))
    parser.add_argument("--test-copy", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--file",
        default=str(PROJECT_ROOT / "ТО автолифта АЛ 3У-М6 — версия для RAG V3.txt"),
    )
    args = parser.parse_args(argv)
    if args.command == "ui":
        from assistant_api.norms.testcopy import TEST_DB, prepare_test_copy
        from assistant_api.norms.ui import serve

        db_path = prepare_test_copy() if args.test_copy else Path(args.db)
        if args.test_copy:
            db_path = TEST_DB
        server = serve(db_path, "127.0.0.1", args.port)
        sys.stdout.write(f"http://127.0.0.1:{args.port}/\n")
        server.serve_forever()
        return 0
    source = Path(args.file)
    store = NormsStore(Path(args.db))
    try:
        result = store.load_revision(
            product_id="al-3u-m6",
            product_name="АЛ 3У-М6",
            document_id="al-3u-m6-to",
            code="ТО-АЛ-3У-М6",
            title="ТО автолифта АЛ 3У-М6",
            doc_type="руководство",
            revision_id="al-3u-m6-to-v3",
            label="V3",
            source_name=source.name,
            text=source.read_text(encoding="utf-8"),
        )
    finally:
        store.close()
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
