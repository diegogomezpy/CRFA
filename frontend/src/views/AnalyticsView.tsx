import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

import { api, ApiError, type PercentileBand, type SeriesResult } from "../api/client";
import PercentileBandChart from "../components/PercentileBandChart";

const METRICS = ["level", "slope", "curvature", "spread", "forward", "percentiles"];
const RATINGS = ["AAA", "AA", "A", "BBB"];
const TYPES = ["sovereign", "corporate", "cda"];

interface Q {
  metric: string;
  currency: string; type: string; rating: string; institution: string;
  tenor: string; tenor2: string; tenor_mid: string;
  // secondary curve (spread)
  currency2: string; type2: string; rating2: string; institution2: string;
  from: string; to: string;
}

const DEFAULT_Q: Q = {
  metric: "level", currency: "PYG", type: "sovereign", rating: "BBB", institution: "banco",
  tenor: "5", tenor2: "10", tenor_mid: "5",
  currency2: "PYG", type2: "sovereign", rating2: "AAA", institution2: "banco",
  from: "", to: "",
};

const PRESETS: { key: string; labelKey: string; q: Partial<Q> }[] = [
  { key: "s2s10", labelKey: "an.presets.slope", q: { metric: "slope", type: "sovereign", tenor: "2", tenor2: "10" } },
  { key: "lvl5", labelKey: "an.presets.level5", q: { metric: "level", type: "sovereign", tenor: "5" } },
  { key: "credit", labelKey: "an.presets.credit", q: { metric: "spread", type: "corporate", rating: "BBB", tenor: "5", type2: "sovereign" } },
  { key: "ratingsp", labelKey: "an.presets.ratingSpread", q: { metric: "spread", type: "corporate", rating: "BBB", tenor: "5", type2: "corporate", rating2: "AAA" } },
  { key: "fwd", labelKey: "an.presets.forward", q: { metric: "forward", type: "sovereign", tenor: "1", tenor2: "2" } },
  { key: "bands", labelKey: "an.presets.bands", q: { metric: "percentiles", type: "sovereign" } },
];

export default function AnalyticsView() {
  const { t } = useTranslation();
  const [q, setQ] = useState<Q>(DEFAULT_Q);
  const [series, setSeries] = useState<SeriesResult | null>(null);
  const [bands, setBands] = useState<PercentileBand[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const set = (k: keyof Q, v: string) => setQ((s) => ({ ...s, [k]: v }));
  const isPct = q.metric === "percentiles";
  const isSpread = q.metric === "spread";

  const curveParams = useCallback((prefix: "" | "2") => {
    const cur = prefix === "2" ? q.currency2 : q.currency;
    const ty = prefix === "2" ? q.type2 : q.type;
    const rt = prefix === "2" ? q.rating2 : q.rating;
    const inst = prefix === "2" ? q.institution2 : q.institution;
    const p: Record<string, string> = { [`currency${prefix}`]: cur, [`type${prefix}`]: ty };
    if (ty === "corporate") p[`rating${prefix}`] = rt;
    if (ty === "cda") p[`institution_type${prefix}`] = inst;
    return p;
  }, [q]);

  const csvHref = () => {
    const p: Record<string, string> = {
      metric: q.metric, ...curveParams(""), tenor: q.tenor, format: "csv",
    };
    if (["slope", "curvature", "forward"].includes(q.metric)) p.tenor2 = q.tenor2;
    if (q.metric === "curvature") p.tenor_mid = q.tenor_mid;
    if (isSpread) Object.assign(p, curveParams("2"));
    if (q.from) p.from_date = q.from;
    if (q.to) p.to_date = q.to;
    return "/api/analytics/series?" + new URLSearchParams(p).toString();
  };

  useEffect(() => {
    let cancelled = false;
    setLoading(true); setError(null);
    const range: Record<string, string> = {};
    if (q.from) range.from_date = q.from;
    if (q.to) range.to_date = q.to;

    const run = isPct
      ? api.analyticsPercentiles({ ...curveParams(""), ...range })
          .then((r) => { if (!cancelled) { setBands(r.bands); setSeries(null); } })
      : api.analyticsSeries({
          metric: q.metric, ...curveParams(""), tenor: q.tenor,
          ...(["slope", "curvature", "forward"].includes(q.metric) ? { tenor2: q.tenor2 } : {}),
          ...(q.metric === "curvature" ? { tenor_mid: q.tenor_mid } : {}),
          ...(isSpread ? curveParams("2") : {}), ...range,
        }).then((r) => { if (!cancelled) { setSeries(r); setBands(null); } });

    run.catch((err) => { if (!cancelled) setError(err instanceof ApiError ? err.error_en : t("common.error")); })
       .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [q, curveParams, isPct, isSpread, t]);

  const CurveControls = ({ p }: { p: "" | "2" }) => {
    const ty = p === "2" ? q.type2 : q.type;
    return (
      <>
        <label>{t("explorer.currency")}
          <select value={p === "2" ? q.currency2 : q.currency}
                  onChange={(e) => set(p === "2" ? "currency2" : "currency", e.target.value)}>
            <option value="PYG">PYG</option><option value="USD">USD</option>
          </select>
        </label>
        <label>{t("explorer.curveType")}
          <select value={ty} onChange={(e) => set(p === "2" ? "type2" : "type", e.target.value)}>
            {TYPES.map((x) => <option key={x} value={x}>{t(`explorer.type.${x}`)}</option>)}
          </select>
        </label>
        {ty === "corporate" && (
          <label>{t("explorer.rating")}
            <select value={p === "2" ? q.rating2 : q.rating}
                    onChange={(e) => set(p === "2" ? "rating2" : "rating", e.target.value)}>
              {RATINGS.map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
          </label>
        )}
        {ty === "cda" && (
          <label>{t("explorer.institution")}
            <select value={p === "2" ? q.institution2 : q.institution}
                    onChange={(e) => set(p === "2" ? "institution2" : "institution", e.target.value)}>
              <option value="banco">{t("form.banco")}</option>
              <option value="financiera">{t("form.financiera")}</option>
            </select>
          </label>
        )}
      </>
    );
  };

  return (
    <div className="explorer">
      <h2>{t("an.title")}</h2>

      <div className="preset-btns" style={{ marginBottom: 14 }}>
        {PRESETS.map((p) => (
          <button key={p.key} className="preset-btn"
                  onClick={() => setQ({ ...DEFAULT_Q, ...p.q })}>
            {t(p.labelKey)}
          </button>
        ))}
      </div>

      <div className="explorer-controls">
        <label>{t("an.metric")}
          <select value={q.metric} onChange={(e) => set("metric", e.target.value)}>
            {METRICS.map((m) => <option key={m} value={m}>{t(`an.metrics.${m}`)}</option>)}
          </select>
        </label>
        <CurveControls p="" />
        {!isPct && <label>{isSpread ? t("an.tenor") : t("an.tenor")}
          <input type="number" step="any" value={q.tenor} onChange={(e) => set("tenor", e.target.value)} />
        </label>}
        {q.metric === "curvature" && <label>{t("an.tenorMid")}
          <input type="number" step="any" value={q.tenor_mid} onChange={(e) => set("tenor_mid", e.target.value)} />
        </label>}
        {["slope", "curvature", "forward"].includes(q.metric) && <label>{t("an.tenor2")}
          <input type="number" step="any" value={q.tenor2} onChange={(e) => set("tenor2", e.target.value)} />
        </label>}
        <label>{t("explorer.fromDate")}
          <input type="date" value={q.from} onChange={(e) => set("from", e.target.value)} />
        </label>
        <label>{t("explorer.toDate")}
          <input type="date" value={q.to} onChange={(e) => set("to", e.target.value)} />
        </label>
        {!isPct && <a className="csv-btn" href={csvHref()} download>{t("explorer.downloadCsv")}</a>}
      </div>

      {isSpread && (
        <div className="explorer-controls spread-second">
          <span className="vs-label">{t("an.vs")}</span>
          <CurveControls p="2" />
        </div>
      )}

      {loading && <div className="card muted">{t("explorer.loading")}</div>}
      {error && <div className="card error-card">{error}</div>}

      {!loading && !error && isPct && bands && (
        <div className="card">
          <p className="muted" style={{ margin: "0 0 8px", fontSize: "0.82rem" }}>{t("an.bandsHint")}</p>
          <PercentileBandChart bands={bands} />
        </div>
      )}

      {!loading && !error && !isPct && series && (
        <div className="card">
          <h3>{t(`an.metrics.${q.metric}`)} ({series.unit}) · {series.points.length} {t("an.points")}</h3>
          {series.points.length === 0 ? <p className="muted">{t("chart.noData")}</p> : (
            <ResponsiveContainer width="100%" height={360}>
              <LineChart data={series.points} margin={{ top: 8, right: 24, bottom: 24, left: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="as_of_date" tick={{ fontSize: 11 }} minTickGap={40} />
                <YAxis domain={["auto", "auto"]} tickFormatter={(v) => Number(v).toFixed(1)}
                       label={{ value: series.unit, angle: -90, position: "insideLeft" }} />
                <Tooltip formatter={(v) => [`${Number(v).toFixed(2)} ${series.unit}`, t(`an.metrics.${q.metric}`)]} />
                <Line dataKey="value" stroke="#2d6cdf" strokeWidth={2} dot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>
      )}
    </div>
  );
}
