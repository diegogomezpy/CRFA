import { useEffect, useMemo, useState } from "react";
import Plotly from "plotly.js-dist-min";
import createPlotlyComponent from "react-plotly.js/factory";

const Plot = createPlotlyComponent(Plotly);

/** Payload produced by backend crfa.viz.surface.build_surface(). */
interface SurfaceData {
  curve: string;
  label: string;
  z_label: string;
  tenor_years: number[];
  dates: string[];
  time_years: number[];
  z: (number | null)[][]; // rows = dates, cols = tenors; null = no data (hole)
  z_min: number | null;
  z_max: number | null;
  color_min: number | null;
  color_max: number | null;
  flagged?: { date: string; reason: string }[];
}

interface Props {
  /** File served from frontend/public. Later: swap for an /api/curves/surface call. */
  src?: string;
}

export default function YieldSurface3D({
  src = "/surface_sovereign_pyg.json",
}: Props) {
  const [data, setData] = useState<SurfaceData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch(src)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((d: SurfaceData) => !cancelled && setData(d))
      .catch((e) => !cancelled && setError(String(e)));
    return () => {
      cancelled = true;
    };
  }, [src]);

  const zLabel = data?.z_label ?? "Value";

  const traces = useMemo(() => {
    if (!data) return [];

    // Interpolated surface: Plotly draws linear quads between adjacent date rows.
    const surface = {
      type: "surface",
      name: "Interpolated surface",
      x: data.tenor_years,
      y: data.time_years,
      z: data.z,
      colorscale: "Viridis",
      cmin: data.color_min ?? data.z_min ?? undefined,
      cmax: data.color_max ?? data.z_max ?? undefined,
      opacity: 0.88,
      showscale: true,
      colorbar: { title: { text: zLabel }, thickness: 14, len: 0.6 },
      contours: { z: { show: true, usecolormap: true, width: 1 } },
      hovertemplate:
        `Tenor %{x:.2f}y<br>Year %{y:.2f}<br>${zLabel}: %{z:.2f}<extra></extra>`,
    };

    // Ribs: one polyline per actual as-of date, broken by nulls between dates.
    // Null z values (coverage holes) break the line so ribs end where data ends.
    const rx: (number | null)[] = [];
    const ry: (number | null)[] = [];
    const rz: (number | null)[] = [];
    data.dates.forEach((_, i) => {
      const t = data.time_years[i];
      data.tenor_years.forEach((ten, j) => {
        rx.push(ten);
        ry.push(t);
        rz.push(data.z[i][j]);
      });
      rx.push(null);
      ry.push(null);
      rz.push(null);
    });
    const ribs = {
      type: "scatter3d",
      mode: "lines",
      name: "Observed curves",
      x: rx,
      y: ry,
      z: rz,
      line: { color: "rgba(10,10,20,0.55)", width: 2 },
      hoverinfo: "skip",
    };

    return [surface, ribs];
  }, [data]);

  if (error)
    return (
      <div className="surface-msg surface-error">
        Failed to load surface data ({error}). Run{" "}
        <code>python scripts/gen_surface_json.py</code> in <code>backend/</code>.
      </div>
    );
  if (!data) return <div className="surface-msg">Loading surface…</div>;

  return (
    <div style={{ position: "relative", width: "100%", height: "100%" }}>
      {data.flagged && data.flagged.length > 0 && (
        <div className="surface-flag" title={data.flagged.map((f) => `${f.date}: ${f.reason}`).join("\n")}>
          {data.flagged.length} snapshot{data.flagged.length > 1 ? "s" : ""} hidden
          (data quality): {data.flagged.map((f) => f.date).join(", ")}
        </div>
      )}
      <Plot
        data={traces}
        layout={{
        autosize: true,
        paper_bgcolor: "transparent",
        margin: { l: 0, r: 0, t: 10, b: 0 },
        showlegend: true,
        legend: { x: 0, y: 1, bgcolor: "rgba(255,255,255,0.6)" },
        scene: {
          xaxis: { title: { text: "Tenor (years)" } },
          yaxis: { title: { text: "As-of date (year)" }, dtick: 1 },
          zaxis: { title: { text: zLabel } },
          camera: { eye: { x: 1.7, y: -1.7, z: 0.85 } },
          aspectratio: { x: 1.15, y: 1.7, z: 0.7 },
        },
      }}
        config={{ responsive: true, displaylogo: false }}
        useResizeHandler
        style={{ width: "100%", height: "100%" }}
      />
    </div>
  );
}
