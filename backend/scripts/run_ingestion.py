"""Run the full ingestion pipeline (build_order.md Step 7).

Orchestrates Steps 2-6 in dependency order (PYG zero → FX forward →
USD sovereign derivation → corporate NSS → CDA). Idempotent: re-running skips
snapshots already ingested and creates no duplicates.

Usage:
    python scripts/run_ingestion.py                       # monthly run, all sources, latest only
    python scripts/run_ingestion.py --full-history        # first-run historical backfill
    python scripts/run_ingestion.py --sources cda corporate_pyg corporate_usd
    python scripts/run_ingestion.py --headed
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crfa import config  # noqa: E402
from crfa.db import get_connection, init_db  # noqa: E402
from crfa.ingestion.pipeline import ALL_SOURCES, run_ingestion  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the CRFA ingestion pipeline")
    ap.add_argument("--sources", nargs="+", choices=list(ALL_SOURCES),
                    help="subset of sources to run (default: all, in order)")
    ap.add_argument("--full-history", action="store_true",
                    help="pull all available history (first-run backfill)")
    ap.add_argument("--headed", action="store_true",
                    help="run scrapers with a visible browser")
    args = ap.parse_args()

    init_db(config.DB_PATH)
    with get_connection(config.DB_PATH) as conn:
        report = run_ingestion(conn, sources=args.sources,
                               headless=not args.headed,
                               full_history=args.full_history)

    print("\n=== Pipeline report ===")
    print(f"  overall: {report['status']}")
    for r in report["results"]:
        extra = f"  as_of={r['as_of_date']}" if r.get("as_of_date") else ""
        err = f"  ({r['error']})" if r.get("error") else ""
        print(f"  {r['source']:20s} {r['status']:8s} rows={r['rows_ingested']}{extra}{err}")

    return 0 if report["status"] == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
