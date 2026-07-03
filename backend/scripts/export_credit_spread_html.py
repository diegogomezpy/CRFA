"""Export credit spread curves — corporate zero minus same-currency sovereign zero.

Two deliverables per currency (self-contained Plotly HTML in viz_html/):

* ``credit_spread_ladder_<cur>.html`` — 2D: latest-period spread (bps) vs tenor,
  one line per rating.
* ``credit_spread_surface_<cur>.html`` — 3D: the spread over time, stacking the
  AAA/AA/A/BBB surfaces (tenor × as-of date × spread).

USD spreads exist only to 3y (the USD sovereign benchmark stops there) and its
CIP-implied sovereign can be negative in low-rate periods — both surfaced in-chart.

Usage: python scripts/export_credit_spread_html.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import plotly.graph_objects as go  # noqa: E402

from crfa import config  # noqa: E402
from crfa.db import get_connection  # noqa: E402
from crfa.viz.credit_spreads import (  # noqa: E402
    RATING_ORDER,
    build_credit_spread_surface,
    build_credit_spreads,
)
from crfa.viz.plotting import rib_trace, zrange  # noqa: E402

_OUT = Path(__file__).resolve().parents[2] / "viz_html"
_COLORS = {"AAA": "#f0b400", "AA": "#2d6cdf", "A": "#e0674f", "BBB": "#7b1fa2"}
_RIB = "rgba(20,20,30,0.55)"


def build_ladder(conn, currency: str) -> go.Figure | None:
    data = build_credit_spreads(conn, currency)
    if not data["ratings"]:
        return None
    fig = go.Figure()
    for rating in RATING_ORDER:
        s = data["ratings"].get(rating)
        if not s:
            continue
        fig.add_trace(go.Scatter(
            x=s["tenor_years"], y=s["spread_bps"], mode="lines+markers",
            name=rating, line=dict(color=_COLORS[rating], width=2),
            connectgaps=False,
            hovertemplate=f"{rating}<br>%{{x}}y<br>%{{y:.0f}} bps<extra></extra>"))
    note = f"  ·  {data['notes']}" if data.get("notes") else ""
    fig.update_layout(
        title=f"{currency} credit spreads — corporate {data['as_of']} vs "
              f"{currency} sovereign {data['sovereign_as_of']}{note}",
        height=620, legend_title_text="Rating",
        xaxis=dict(title="Tenor (years)"),
        yaxis=dict(title="Credit spread (bps)", zeroline=True, zerolinewidth=2),
        margin=dict(l=60, r=20, t=60, b=50))
    return fig


def build_surface(conn, currency: str) -> go.Figure | None:
    series = [(rt, build_credit_spread_surface(conn, currency, rt))
              for rt in RATING_ORDER]
    series = [(rt, s) for rt, s in series if s["dates"]]
    if not series:
        return None
    span = (min(s["dates"][0] for _, s in series)[:7],
            max(s["dates"][-1] for _, s in series)[:7])

    # Each rating is a standalone Viridis surface scaled to its *own* value range,
    # so the full colour spectrum reads its gradient (deselect the others in the
    # legend to isolate one). Surface + ribs share a legendgroup so toggling a
    # rating hides both.
    fig = go.Figure()
    for rating, s in series:
        smin, smax = zrange([s["z"]])
        fig.add_trace(go.Surface(
            x=s["tenor_years"], y=s["time_years"], z=s["z"], name=rating,
            legendgroup=rating, colorscale="Viridis", cmin=smin, cmax=smax,
            showscale=False, opacity=0.9, showlegend=True, connectgaps=False,
            hovertemplate=f"{rating}<br>Tenor %{{x}}y<br>Year %{{y:.1f}}<br>"
                          f"Spread %{{z:.0f}} bps<extra></extra>"))
        fig.add_trace(rib_trace(s["tenor_years"], s["time_years"], s["z"],
                                name=f"{rating} observed", legendgroup=rating,
                                color=_RIB))
    fig.update_layout(
        title=f"{currency} credit spread surfaces — AAA/AA/A/BBB over sovereign "
              f"({span[0]}→{span[1]})  ·  toggle a rating in the legend to isolate it",
        height=780, legend_title_text="Rating",
        legend=dict(groupclick="togglegroup"),
        scene=dict(
            xaxis=dict(title="Tenor (years)"),
            yaxis=dict(title="As-of date (year)", dtick=2),
            zaxis=dict(title="Credit spread (bps)"),
            camera=dict(eye=dict(x=1.8, y=-1.7, z=0.9)),
            aspectratio=dict(x=1.1, y=1.6, z=0.7)),
        margin=dict(l=0, r=0, t=50, b=0))
    return fig


def main() -> int:
    _OUT.mkdir(parents=True, exist_ok=True)
    with get_connection(config.DB_PATH) as conn:
        for currency in ("PYG", "USD"):
            for kind, builder in (("ladder", build_ladder), ("surface", build_surface)):
                fig = builder(conn, currency)
                if fig is None:
                    print(f"skip {currency} {kind}: no data")
                    continue
                out = _OUT / f"credit_spread_{kind}_{currency.lower()}.html"
                fig.write_html(str(out), include_plotlyjs=True, full_html=True)
                print(f"wrote {out.name}  ({out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
