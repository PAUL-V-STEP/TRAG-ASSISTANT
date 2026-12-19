"""Полная выгрузка журнала TRAG в CSV без лимита команды /logs."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.request_log import RequestLog
from assistant_api.settings import load_settings


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--user-id")
    parser.add_argument("--source")
    parser.add_argument("--status")
    parser.add_argument("--date-from")
    parser.add_argument("--date-to")
    parser.add_argument("--index-version")
    args = parser.parse_args(argv)
    settings = load_settings()
    log = RequestLog(settings)
    output = log.export_to_csv(
        Path(args.out),
        user_id=args.user_id,
        source=args.source,
        status=args.status,
        date_from=args.date_from,
        date_to=args.date_to,
        index_version=args.index_version,
        limit=None,
    )
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
