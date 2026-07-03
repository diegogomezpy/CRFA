"""Export 3D corporate credit surfaces (one HTML per currency).

Each figure stacks the AAA/AA/A/BBB zero-curve surfaces (tenor x as-of date x
yield), so the credit hierarchy and spread evolution are visible in 3D. Tenors
are the fixed 39-point grid across all periods, so no interpolation is needed.
Self-contained Plotly HTML.

Usage: python scripts/export_credit_surface_html.py
"""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import plotly.graph_objects as go  # noqa: E402

from crfa import config  # noqa: E402
from crfa.db import get_connection  # noqa: E402
from crfa.viz.plotting import rib_trace, zrange  # noqa: E402

_OUT = Path(__file__).resolve().parents[2] / "viz_html"
_RATINGS = ["AAA", "AA", "A", "BBB"]
_RIB = "rgba(20,20,30,0.55)"


def _dec_year(iso: str) -> float:
    y, m, d = (int(x) for x in iso.split("-"))
    return y + (date(y, m, d).timetuple().tm_yday - 1) / 365.25


def build_figure(conn, currency: str) -> go.Figure | None:
    rows = conn.execute(
        "SELECT as_of_date, rating, tenor_years, zero_rate_pct FROM corporate_curves "
        "WHERE currency = ? ORDER BY as_of_date, tenor_years", (currency,)
    ).fetchall()
    if not rows:
        return None

    dates = sorted({r[0] for r in rows})
    tenors = sorted({r[2] for r in rows})
    tidx = {t: j for j, t in enumerate(tenors)}
    didx = {d: i for i, d in enumerate(dates)}
    times = [_dec_year(d) for d in dates]

    # Build each rating's z-matrix first (holes stay None), then a shared value
    # range so colour intensity is comparable across the stacked surfaces.
    zmats: list[tuple[str, list]] = []
    for rating in _RATINGS:
        z = [[None] * len(tenors) for _ in dates]
        present = False
        for as_of, rt, tenor, rate in rows:
            if rt == rating:
                z[didx[as_of]][tidx[tenor]] = rate
                present = True
        if present:
            zmats.append((rating, z))

    # Each rating is a standalone Viridis surface scaled to its own value range,
    # so the full colour spectrum reads its gradient (deselect the others in the
    # legend to isolate one). Surface + ribs share a legendgroup so toggling a
    # rating hides both.
    fig = go.Figure()
    for rating, z in zmats:
        smin, smax = zrange([z])
        fig.add_trace(go.Surface(
            x=tenors, y=times, z=z, name=f"{rating}",
            legendgroup=rating, colorscale="Viridis", cmin=smin, cmax=smax,
            showscale=False, opacity=0.9, showlegend=True,
            hovertemplate=f"{rating}<br>Tenor %{{x}}y<br>Year %{{y:.1f}}<br>"
                          f"Yield %{{z:.2f}}%<extra></extra>",
        ))
        # Ribs trace the real observed monthly curves (39-pt grid, holes broken).
        fig.add_trace(rib_trace(tenors, times, z, name=f"{rating} observed",
                                legendgroup=rating, color=_RIB))

    fig.update_layout(
        title=f"{currency} corporate NSS credit surfaces — AAA/AA/A/BBB "
              f"({len(dates)} months, {dates[0][:7]}→{dates[-1][:7]})"
              f"  ·  toggle a rating in the legend to isolate it",
        height=780, legend_title_text="Rating",
        legend=dict(groupclick="togglegroup"),
        scene=dict(
            xaxis=dict(title="Tenor (years)"),
            yaxis=dict(title="As-of date (year)", dtick=2),
            zaxis=dict(title="Zero-coupon yield (%)"),
            camera=dict(eye=dict(x=1.8, y=-1.7, z=0.9)),
            aspectratio=dict(x=1.1, y=1.6, z=0.7),
        ),
        margin=dict(l=0, r=0, t=50, b=0),
    )
    return fig


def main() -> int:
    _OUT.mkdir(parents=True, exist_ok=True)
    with get_connection(config.DB_PATH) as conn:
        for currency in ("PYG", "USD"):
            fig = build_figure(conn, currency)
            if fig is None:
                print(f"skip {currency}: no data")
                continue
            out = _OUT / f"corporate_credit_surface_{currency.lower()}.html"
            fig.write_html(str(out), include_plotlyjs=True, full_html=True)
            print(f"wrote {out.name}  ({out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
