import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import Plotly from "plotly.js-dist-min";
import createPlotlyComponent from "react-plotly.js/factory";

const Plot = createPlotlyComponent(Plotly);

interface FlaggedRow {
  date: string;
  reason: string;
  time_years: number;
  z: (number | null)[];
}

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
  flagged?: FlaggedRow[];
}

interface Props {
  src?: string;
}

export default function YieldSurface3D({
  src = "/surface_sovereign_pyg.json",
}: Props) {
  const { t } = useTranslation();
  const [data, setData] = useState<SurfaceData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showFlagged, setShowFlagged] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setData(null);
    setError(null);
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
  const flagged = data?.flagged?.filter((f) => Array.isArray(f.z)) ?? [];

  const traces = useMemo(() => {
    if (!data) return [];

    // Merge in flagged snapshots (with their data) when toggled on, keeping the
    // time axis sorted so Plotly renders the quads correctly.
    const combined = data.dates.map((date, i) => ({
      date, time: data.time_years[i], z: data.z[i],
    }));
    if (showFlagged) {
      for (const f of flagged) combined.push({ date: f.date, time: f.time_years, z: f.z });
      combined.sort((a, b) => a.time - b.time);
    }
    const times = combined.map((c) => c.time);
    const zRows = combined.map((c) => c.z);

    const surface = {
      type: "surface",
      name: "Interpolated surface",
      x: data.tenor_years,
      y: times,
      z: zRows,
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

    // Ribs: one polyline per as-of date, broken by nulls between dates.
    const rx: (number | null)[] = [];
    const ry: (number | null)[] = [];
    const rz: (number | null)[] = [];
    combined.forEach((c) => {
      data.tenor_years.forEach((ten, j) => {
        rx.push(ten);
        ry.push(c.time);
        rz.push(c.z[j]);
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
  }, [data, showFlagged, flagged, zLabel]);

  if (error)
    return (
      <div className="surface-msg surface-error">
        Failed to load surface data ({error}). Run{" "}
        <code>python scripts/gen_surface_json.py</code> in <code>backend/</code>.
      </div>
    );
  if (!data) return <div className="surface-msg">{t("common.loading")}</div>;

  return (
    <div style={{ position: "relative", width: "100%", height: "100%" }}>
      {flagged.length > 0 && (
        <button
          className={`surface-flag-toggle${showFlagged ? " on" : ""}`}
          onClick={() => setShowFlagged((s) => !s)}
          title={flagged.map((f) => `${f.date}: ${f.reason}`).join("\n")}
        >
          {showFlagged
            ? t("surfaces.hideFlagged", { count: flagged.length })
            : t("surfaces.showFlagged", { count: flagged.length })}
        </button>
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
