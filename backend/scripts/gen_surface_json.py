"""Generate the yield-surface JSON the frontend loads.

Writes to frontend/public/ so the Vite dev server can fetch it directly. When
the API (Step 13) exists, the same crfa.viz.surface.build_surface() will back a
GET endpoint and the frontend will fetch that instead of this static file.

Usage:
    python scripts/gen_surface_json.py [curve]     # default: sovereign_pyg
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crfa import config  # noqa: E402
from crfa.db import get_connection  # noqa: E402
from crfa.viz.surface import CURVE_CONFIGS, build_surface  # noqa: E402

_OUT_DIR = Path(__file__).resolve().parents[2] / "frontend" / "public"


def main() -> int:
    # No arg -> generate every curve; otherwise the named one(s).
    curves = sys.argv[1:] or list(CURVE_CONFIGS)
    for curve in curves:
        if curve not in CURVE_CONFIGS:
            print(f"unknown curve {curve!r}; known: {sorted(CURVE_CONFIGS)}", file=sys.stderr)
            return 2

    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    with get_connection(config.DB_PATH) as conn:
        for curve in curves:
            payload = build_surface(conn, curve)
            out = _OUT_DIR / f"surface_{curve}.json"
            out.write_text(json.dumps(payload), encoding="utf-8")
            print(f"wrote {out.name}  ({len(payload['dates'])} dates x "
                  f"{len(payload['tenor_years'])} tenors, "
                  f"{out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
