"""CLI to run the BCP ingestion pipeline once.

Examples:
    python scripts/run_ingest.py                 # full run, latest snapshots
    python scripts/run_ingest.py --full-history  # first-run backfill
    python scripts/run_ingest.py cda fx_forward  # only these sources
"""

from __future__ import annotations

import argparse

from dataplatform import config
from dataplatform.db import get_connection, init_db
from dataplatform.ingestion.pipeline import ALL_SOURCES, run_ingestion


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the BCP data ingestion pipeline.")
    parser.add_argument(
        "sources", nargs="*",
        help=f"sources to run (default: all). Valid: {', '.join(ALL_SOURCES)}")
    parser.add_argument(
        "--full-history", action="store_true",
        help="pull all available history (first-run backfill)")
    parser.add_argument(
        "--no-headless", action="store_true",
        help="show the browser window (debugging)")
    args = parser.parse_args()

    init_db(config.DB_PATH)
    with get_connection(config.DB_PATH) as conn:
        report = run_ingestion(
            conn,
            sources=args.sources or None,
            headless=not args.no_headless,
            full_history=args.full_history,
        )

    print(f"status: {report['status']}")
    for r in report["results"]:
        detail = f" — {r['detail']}" if r.get("detail") else ""
        print(f"  {r['source']:<18} {r['status']:<8} rows={r['rows_ingested']}{detail}")


if __name__ == "__main__":
    main()
