import { useState } from "react";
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
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");

  const [snapshots, setSnapshots] = useState<CurveSnapshot[] | null>(null);
  const [selected, setSelected] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    const params: Record<string, string> = { currency, type };
    if (type === "corporate") params.rating = rating;
    if (type === "cda") params.institution_type = institution;
    if (from) params.from_date = from;
    if (to) params.to_date = to;
    try {
      const res = await api.history(params);
      setSnapshots(res.snapshots);
      setSelected(Math.max(0, res.snapshots.length - 1));
    } catch (err) {
      setError(err instanceof ApiError ? err.error_en : t("common.error"));
      setSnapshots(null);
    } finally {
      setLoading(false);
    }
  }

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
        <label>{t("explorer.fromDate")}
          <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label>{t("explorer.toDate")}
          <input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        </label>
        <button className="primary" onClick={load} disabled={loading}>
          {loading ? t("explorer.loading") : t("explorer.load")}
        </button>
      </div>

      {error && <div className="card error-card">{error}</div>}

      {snapshots && snapshots.length > 0 && (
        <div className="card">
          <label className="snap-select">{t("chart.snapshot")}
            <select value={selected} onChange={(e) => setSelected(Number(e.target.value))}>
              {snapshots.map((s, i) => (
                <option key={s.as_of_date} value={i}>{s.as_of_date}</option>
              ))}
            </select>
          </label>
          <CurveChart series={series} />
        </div>
      )}
      {!snapshots && !error && <div className="card muted">{t("explorer.empty")}</div>}
      {snapshots && snapshots.length === 0 && <div className="card muted">{t("chart.noData")}</div>}
    </div>
  );
}
