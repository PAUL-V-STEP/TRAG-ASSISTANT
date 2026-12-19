"""Отчёт retrieval по журналу и стабильным chunk_id, без сетевых вызовов."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.settings import load_settings


def rows(conn, sql, params=()):
    conn.row_factory = sqlite3.Row
    return [dict(row) for row in conn.execute(sql, params)]


def build_report(request_db: Path, registry_db: Path, index_version: str | None, compare_with: str | None, low_similarity: float) -> dict:
    with sqlite3.connect(request_db) as conn:
        first = rows(
            conn,
            """
            SELECT r.request_uuid, r.status, c.similarity
            FROM requests r JOIN retrieved_chunks c ON c.request_log_id=r.id AND c.rank=1
            ORDER BY r.ts_utc
            """,
        )
        frequent = rows(
            conn,
            """
            SELECT chunk_id, COUNT(*) AS hits, AVG(similarity) AS avg_similarity
            FROM retrieved_chunks GROUP BY chunk_id ORDER BY hits DESC, chunk_id LIMIT 100
            """,
        )
        low = [row for row in first if row["similarity"] is not None and row["similarity"] < low_similarity]
        low_no_context = sum(row["status"] == "no_context" for row in low)
    report = {
        "requests_with_retrieval": len(first),
        "avg_first_similarity": (
            sum(row["similarity"] for row in first if row["similarity"] is not None)
            / max(1, sum(row["similarity"] is not None for row in first))
        ),
        "low_similarity_threshold": low_similarity,
        "low_similarity_count": len(low),
        "low_similarity_no_context_count": low_no_context,
        "low_similarity_no_context_share": low_no_context / len(low) if low else None,
        "frequent_chunks": frequent,
    }
    if index_version:
        with sqlite3.connect(registry_db) as conn:
            registered = rows(conn, "SELECT chunk_id FROM chunk_registry WHERE index_version=?", (index_version,))
        found_ids = {row["chunk_id"] for row in frequent}
        report["never_found_chunks"] = sorted(row["chunk_id"] for row in registered if row["chunk_id"] not in found_ids)
        if compare_with:
            with sqlite3.connect(registry_db) as conn:
                other = {row[0] for row in conn.execute("SELECT chunk_id FROM chunk_registry WHERE index_version=?", (compare_with,))}
            current = {row["chunk_id"] for row in registered}
            report["comparison"] = {
                "left": index_version,
                "right": compare_with,
                "common": len(current & other),
                "only_left": sorted(current - other),
                "only_right": sorted(other - current),
            }
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request-db")
    parser.add_argument("--registry-db")
    parser.add_argument("--index-version")
    parser.add_argument("--compare-with")
    parser.add_argument("--low-similarity", type=float, default=0.5)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    settings = load_settings()
    report = build_report(
        Path(args.request_db) if args.request_db else settings.resolve_path("REQUEST_LOG_DB"),
        Path(args.registry_db) if args.registry_db else settings.resolve_path("INDEX_REGISTRY_DB"),
        args.index_version,
        args.compare_with,
        args.low_similarity,
    )
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        output = Path(args.out)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
