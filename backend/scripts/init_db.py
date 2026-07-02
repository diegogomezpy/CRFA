"""Create the CRFA SQLite database and all tables.

Usage:
    python scripts/init_db.py [path/to/crfa.db]

Idempotent — safe to run against an existing database.
"""

import sys
from pathlib import Path

# Allow running as a plain script: put the backend dir (parent of crfa/) on path.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crfa.db import DEFAULT_DB_PATH, TABLES, get_connection, init_db  # noqa: E402


def main() -> int:
    db_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DB_PATH
    created = init_db(db_path)

    with get_connection(created) as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        ).fetchall()
    present = {r["name"] for r in rows}

    print(f"Database ready at: {created}")
    for table in TABLES:
        mark = "ok" if table in present else "MISSING"
        print(f"  [{mark}] {table}")

    missing = set(TABLES) - present
    if missing:
        print(f"ERROR: missing tables: {sorted(missing)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
