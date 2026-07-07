import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { api, ApiError, type CurveSnapshot } from "../api/client";
import CurveChart, { type Series } from "../components/CurveChart";

const TYPES = ["sovereign", "corporate", "cda"];
const RATINGS = ["AAA", "AA", "A", "BBB"];

// Sovereign curves are daily (up to 3650 points) — thin them for a readable line.
function thin<T>(arr: T[], max = 150): T[] {
  if (arr.length <= max) return arr;
  const step = Math.ceil(arr.length / max);
  return arr.filter((_, i) => i % step === 0);
}

export default function CurveExplorerView() {
  const { t } = useTranslation();
  const [currency, setCurrency] = useState("PYG");
  const [type, setType] = useState("sovereign");
  const [rating, setRating] = useState("BBB");
  const [institution, setInstitution] = useState("banco");

  const [snapshots, setSnapshots] = useState<CurveSnapshot[] | null>(null);
  const [selected, setSelected] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const queryParams = useCallback((): Record<string, string> => {
    const p: Record<string, string> = { currency, type };
    if (type === "corporate") p.rating = rating;
    if (type === "cda") p.institution_type = institution;
    return p;
  }, [currency, type, rating, institution]);

  // Auto-load the full history whenever the curve selection changes; the time
  // slider then scrubs across snapshots (no manual date typing needed).
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api.history(queryParams())
      .then((res) => {
        if (cancelled) return;
        setSnapshots(res.snapshots);
        setSelected(Math.max(0, res.snapshots.length - 1)); // latest by default
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.error_en : t("common.error"));
        setSnapshots(null);
      })
      .finally(() => !cancelled && setLoading(false));
    return () => { cancelled = true; };
  }, [queryParams, t]);

  const csvHref = "/api/curves/history?" +
    new URLSearchParams({ ...queryParams(), format: "csv" }).toString();

  const snap = snapshots?.[selected];
  const series: Series[] = snap
    ? [{ key: "curve", name: t(`explorer.type.${type}`), color: "#2d6cdf",
         data: thin(snap.data) }]
    : [];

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
        <a className="csv-btn" href={csvHref} download>{t("explorer.downloadCsv")}</a>
      </div>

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
          <CurveChart series={series} />
        </div>
      )}
      {!loading && snapshots && snapshots.length === 0 &&
        <div className="card muted">{t("chart.noData")}</div>}
    </div>
  );
}
