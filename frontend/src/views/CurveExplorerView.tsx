import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { api, ApiError, type ChartPoint, type CurveSnapshot } from "../api/client";
import CurveChart, { type Series } from "../components/CurveChart";
import { downloadChartPng } from "../utils/exportChart";

const TYPES = ["sovereign", "corporate", "cda"];
const RATINGS = ["AAA", "AA", "A", "BBB"];
const PALETTE = ["#7b1fa2", "#2e7d32", "#e0674f", "#f0b400", "#0097a7", "#c2185b",
                 "#5d4037", "#455a64"];

// Sovereign curves are daily (up to 3650 points) — thin them for a readable line.
function thin<T>(arr: T[], max = 150): T[] {
  if (arr.length <= max) return arr;
  const step = Math.ceil(arr.length / max);
  return arr.filter((_, i) => i % step === 0);
}

interface Overlay {
  id: string;
  label: string;
  color: string;
  data: ChartPoint[];
}

export default function CurveExplorerView() {
  const { t } = useTranslation();
  const [currency, setCurrency] = useState("PYG");
  const [type, setType] = useState("sovereign");
  const [rating, setRating] = useState("BBB");
  const [institution, setInstitution] = useState("banco");

  const [snapshots, setSnapshots] = useState<CurveSnapshot[] | null>(null);
  const [selected, setSelected] = useState(0);
  const [overlays, setOverlays] = useState<Overlay[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chartRef = useRef<HTMLDivElement>(null);

  const queryParams = useCallback((): Record<string, string> => {
    const p: Record<string, string> = { currency, type };
    if (type === "corporate") p.rating = rating;
    if (type === "cda") p.institution_type = institution;
    return p;
  }, [currency, type, rating, institution]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api.history(queryParams())
      .then((res) => {
        if (cancelled) return;
        setSnapshots(res.snapshots);
        setSelected(Math.max(0, res.snapshots.length - 1));
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.error_en : t("common.error"));
        setSnapshots(null);
      })
      .finally(() => !cancelled && setLoading(false));
    return () => { cancelled = true; };
  }, [queryParams, t]);

  const activeLabel = () => {
    const base = type === "corporate" ? `${currency} ${rating}`
      : type === "cda" ? `${currency} CDA ${institution}` : `${currency} ${t("explorer.type.sovereign")}`;
    return snap ? `${base} @ ${snap.as_of_date}` : base;
  };

  const snap = snapshots?.[selected];

  const pinCurrent = () => {
    if (!snap) return;
    setOverlays((prev) => [...prev, {
      id: `${activeLabel()}-${Date.now()}`,
      label: activeLabel(),
      color: PALETTE[prev.length % PALETTE.length],
      data: snap.data,
    }]);
  };

  const csvHref = "/api/curves/history?" +
    new URLSearchParams({ ...queryParams(), format: "csv" }).toString();

  const series: Series[] = [
    ...overlays.map((o) => ({ key: o.id, name: o.label, color: o.color, data: thin(o.data) })),
    ...(snap ? [{ key: "active", name: activeLabel(), color: "#2d6cdf", data: thin(snap.data) }] : []),
  ];

  const downloadPng = () => {
    if (!chartRef.current) return;
    const filename = `${activeLabel().replace(/[^\w.-]+/g, "_")}.png`;
    downloadChartPng(chartRef.current, filename, {
      legend: series.map((s) => ({ name: s.name, color: s.color })),
    }).catch(() => setError(t("common.error")));
  };

  return (
    <div className="explorer">
      <h2>{t("explorer.title")}</h2>
      <div className="explorer-controls">
        <label>{t("explorer.currency")}
          <select value={currency} onChange={(e) => setCurrency(e.target.value)}>
            <option value="PYG">PYG</option><option value="USD">USD</option>
          </select>
        </label>
        <label>{t("explorer.curveType")}
          <select value={type} onChange={(e) => setType(e.target.value)}>
            {TYPES.map((x) => <option key={x} value={x}>{t(`explorer.type.${x}`)}</option>)}
          </select>
        </label>
        {type === "corporate" && (
          <label>{t("explorer.rating")}
            <select value={rating} onChange={(e) => setRating(e.target.value)}>
              {RATINGS.map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
          </label>
        )}
        {type === "cda" && (
          <label>{t("explorer.institution")}
            <select value={institution} onChange={(e) => setInstitution(e.target.value)}>
              <option value="banco">{t("form.banco")}</option>
              <option value="financiera">{t("form.financiera")}</option>
            </select>
          </label>
        )}
        <button className="primary" onClick={pinCurrent} disabled={!snap}>
          {t("explorer.addToChart")}
        </button>
        <a className="csv-btn" href={csvHref} download>{t("explorer.downloadCsv")}</a>
        <button className="csv-btn" onClick={downloadPng} disabled={!snap}>
          {t("explorer.downloadPng")}
        </button>
      </div>

      {overlays.length > 0 && (
        <div className="overlay-chips">
          {overlays.map((o) => (
            <span key={o.id} className="chip" style={{ borderColor: o.color, color: o.color }}>
              {o.label}
              <button onClick={() => setOverlays((p) => p.filter((x) => x.id !== o.id))}>×</button>
            </span>
          ))}
          <button className="chip-clear" onClick={() => setOverlays([])}>
            {t("explorer.clearOverlays")}
          </button>
        </div>
      )}

      {loading && <div className="card muted">{t("explorer.loading")}</div>}
      {error && <div className="card error-card">{error}</div>}

      {!loading && snapshots && snapshots.length > 0 && snap && (
        <div className="card">
          <div className="time-slider">
            <span className="snap-date">{snap.as_of_date}</span>
            <input
              type="range" min={0} max={snapshots.length - 1} value={selected}
              onChange={(e) => setSelected(Number(e.target.value))}
              aria-label={t("chart.snapshot")}
            />
            <span className="muted snap-range">
              {snapshots[0].as_of_date} … {snapshots[snapshots.length - 1].as_of_date}
              {" "}({snapshots.length})
            </span>
          </div>
          <div ref={chartRef}>
            <CurveChart series={series} />
          </div>
        </div>
      )}
      {!loading && snapshots && snapshots.length === 0 &&
        <div className="card muted">{t("chart.noData")}</div>}
    </div>
  );
}
