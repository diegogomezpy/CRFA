import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Bar, CartesianGrid, ComposedChart, Legend, Line, LineChart,
  ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

import {
  api, ApiError, type CorrelationResult, type CurveDiffResult,
  type HeatmapResult, type PercentileBand, type SeriesResult,
} from "../api/client";
import HeatmapGrid from "../components/HeatmapGrid";
import InfoTip from "../components/InfoTip";
import PercentileBandChart from "../components/PercentileBandChart";

const METRIC_GROUPS: { group: string; metrics: string[] }[] = [
  { group: "timeseries", metrics: ["level", "slope", "curvature", "spread", "forward"] },
  { group: "distribution", metrics: ["percentiles"] },
  { group: "visual", metrics: ["heatmap", "correlation", "curvediff"] },
];
const SERIES = ["level", "slope", "curvature", "spread", "forward"];
const RATINGS = ["AAA", "AA", "A", "BBB"];
const TYPES = ["sovereign", "corporate", "cda"];
const SAVED_KEY = "crfa_saved_queries";

interface Q {
  metric: string;
  currency: string; type: string; rating: string; institution: string;
  tenor: string; tenor2: string; tenor_mid: string;
  currency2: string; type2: string; rating2: string; institution2: string;
  from: string; to: string; date_a: string; date_b: string;
}

const DEFAULT_Q: Q = {
  metric: "level", currency: "PYG", type: "sovereign", rating: "BBB", institution: "banco",
  tenor: "5", tenor2: "10", tenor_mid: "5",
  currency2: "PYG", type2: "sovereign", rating2: "AAA", institution2: "banco",
  from: "", to: "", date_a: "", date_b: "",
};

const PRESETS: { key: string; labelKey: string; q: Partial<Q> }[] = [
  { key: "s2s10", labelKey: "an.presets.slope", q: { metric: "slope", type: "sovereign", tenor: "2", tenor2: "10" } },
  { key: "lvl5", labelKey: "an.presets.level5", q: { metric: "level", type: "sovereign", tenor: "5" } },
  { key: "credit", labelKey: "an.presets.credit", q: { metric: "spread", type: "corporate", rating: "BBB", tenor: "5", type2: "sovereign" } },
  { key: "ratingsp", labelKey: "an.presets.ratingSpread", q: { metric: "spread", type: "corporate", rating: "BBB", tenor: "5", type2: "corporate", rating2: "AAA" } },
  { key: "fwd", labelKey: "an.presets.forward", q: { metric: "forward", type: "sovereign", tenor: "1", tenor2: "2" } },
  { key: "bands", labelKey: "an.presets.bands", q: { metric: "percentiles", type: "sovereign" } },
  { key: "heat", labelKey: "an.presets.heatmap", q: { metric: "heatmap", type: "sovereign" } },
  { key: "corr", labelKey: "an.presets.correlation", q: { metric: "correlation", type: "sovereign", from: "2020-01-01" } },
];

export default function AnalyticsView() {
  const { t } = useTranslation();
  const [q, setQ] = useState<Q>(DEFAULT_Q);
  const [series, setSeries] = useState<SeriesResult | null>(null);
  const [bands, setBands] = useState<PercentileBand[] | null>(null);
  const [heat, setHeat] = useState<HeatmapResult | null>(null);
  const [corr, setCorr] = useState<CorrelationResult | null>(null);
  const [diff, setDiff] = useState<CurveDiffResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<{ name: string; q: Q }[]>(
    () => { try { return JSON.parse(localStorage.getItem(SAVED_KEY) || "[]"); } catch { return []; } });

  const set = (k: keyof Q, v: string) => setQ((s) => ({ ...s, [k]: v }));
  const m = q.metric;
  const isSeries = SERIES.includes(m);
  const isSpread = m === "spread";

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

  useEffect(() => {
    let cancelled = false;
    setLoading(true); setError(null);
    const range: Record<string, string> = {};
    if (q.from) range.from_date = q.from;
    if (q.to) range.to_date = q.to;
    const reset = () => { setSeries(null); setBands(null); setHeat(null); setCorr(null); setDiff(null); };

    let run: Promise<void>;
    if (m === "percentiles")
      run = api.analyticsPercentiles({ ...curveParams(""), ...range }).then((r) => { if (!cancelled) { reset(); setBands(r.bands); } });
    else if (m === "heatmap")
      run = api.analyticsHeatmap({ ...curveParams(""), ...range }).then((r) => { if (!cancelled) { reset(); setHeat(r); } });
    else if (m === "correlation")
      run = api.analyticsCorrelation({ ...curveParams(""), ...range }).then((r) => { if (!cancelled) { reset(); setCorr(r); } });
    else if (m === "curvediff") {
      if (!q.date_a || !q.date_b) { setLoading(false); return; }
      run = api.analyticsCurveDiff({ ...curveParams(""), date_a: q.date_a, date_b: q.date_b }).then((r) => { if (!cancelled) { reset(); setDiff(r); } });
    } else
      run = api.analyticsSeries({
        metric: m, ...curveParams(""), tenor: q.tenor,
        ...(["slope", "curvature", "forward"].includes(m) ? { tenor2: q.tenor2 } : {}),
        ...(m === "curvature" ? { tenor_mid: q.tenor_mid } : {}),
        ...(isSpread ? curveParams("2") : {}), ...range,
      }).then((r) => { if (!cancelled) { reset(); setSeries(r); } });

    run.catch((err) => { if (!cancelled) setError(err instanceof ApiError ? err.error_en : t("common.error")); })
       .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [q, curveParams, m, isSpread, t]);

  const saveQuery = () => {
    const name = prompt(t("an.saveName"));
    if (!name) return;
    const next = [...saved.filter((s) => s.name !== name), { name, q }];
    setSaved(next); localStorage.setItem(SAVED_KEY, JSON.stringify(next));
  };
  const deleteSaved = (name: string) => {
    const next = saved.filter((s) => s.name !== name);
    setSaved(next); localStorage.setItem(SAVED_KEY, JSON.stringify(next));
  };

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

  const tenorLabel = m === "slope" || m === "curvature" ? t("an.tenorShort")
    : m === "forward" ? t("an.tenorFrom") : t("an.tenor");
  const tenor2Label = m === "forward" ? t("an.tenorTo") : t("an.tenorLong");

  return (
    <div className="explorer">
      <h2>{t("an.title")}</h2>
      <p className="view-intro">{t("an.intro")}</p>

      <div className="preset-btns" style={{ marginBottom: 10 }}>
        {PRESETS.map((p) => (
          <button key={p.key} className="preset-btn" onClick={() => setQ({ ...DEFAULT_Q, ...p.q })}>
            {t(p.labelKey)}
          </button>
        ))}
      </div>

      {(saved.length > 0 || true) && (
        <div className="overlay-chips" style={{ marginBottom: 12 }}>
          <button className="preset-btn" onClick={saveQuery}>★ {t("an.save")}</button>
          {saved.map((s) => (
            <span key={s.name} className="chip" style={{ borderColor: "#7b8794", color: "var(--text-h)" }}>
              <button style={{ padding: 0 }} onClick={() => setQ(s.q)}>{s.name}</button>
              <button onClick={() => deleteSaved(s.name)}>×</button>
            </span>
          ))}
        </div>
      )}

      <div className="explorer-controls">
        <label>{t("an.metric")}<InfoTip text={t("an.metricHelp")} />
          <select value={m} onChange={(e) => set("metric", e.target.value)}>
            {METRIC_GROUPS.map((g) => (
              <optgroup key={g.group} label={t(`an.groups.${g.group}`)}>
                {g.metrics.map((x) => <option key={x} value={x}>{t(`an.metrics.${x}`)}</option>)}
              </optgroup>
            ))}
          </select>
        </label>
        <CurveControls p="" />
        {isSeries && <label>{tenorLabel}
          <input type="number" step="any" value={q.tenor} onChange={(e) => set("tenor", e.target.value)} />
        </label>}
        {m === "curvature" && <label>{t("an.tenorMid")}
          <input type="number" step="any" value={q.tenor_mid} onChange={(e) => set("tenor_mid", e.target.value)} />
        </label>}
        {["slope", "curvature", "forward"].includes(m) && <label>{tenor2Label}
          <input type="number" step="any" value={q.tenor2} onChange={(e) => set("tenor2", e.target.value)} />
        </label>}
        {m === "curvediff" ? (
          <>
            <label>{t("an.dateA")}<input type="date" value={q.date_a} onChange={(e) => set("date_a", e.target.value)} /></label>
            <label>{t("an.dateB")}<input type="date" value={q.date_b} onChange={(e) => set("date_b", e.target.value)} /></label>
          </>
        ) : (
          <>
            <label>{t("explorer.fromDate")}<input type="date" value={q.from} onChange={(e) => set("from", e.target.value)} /></label>
            <label>{t("explorer.toDate")}<input type="date" value={q.to} onChange={(e) => set("to", e.target.value)} /></label>
          </>
        )}
        {isSeries && <a className="csv-btn" href={"/api/analytics/series?" + new URLSearchParams({
          metric: m, ...curveParams(""), tenor: q.tenor,
          ...(["slope", "curvature", "forward"].includes(m) ? { tenor2: q.tenor2 } : {}),
          ...(m === "curvature" ? { tenor_mid: q.tenor_mid } : {}),
          ...(isSpread ? curveParams("2") : {}),
          ...(q.from ? { from_date: q.from } : {}), ...(q.to ? { to_date: q.to } : {}), format: "csv",
        }).toString()} download>{t("explorer.downloadCsv")}</a>}
      </div>

      {isSpread && (
        <div className="explorer-controls spread-second">
          <span className="vs-label">{t("an.vs")}</span>
          <CurveControls p="2" />
        </div>
      )}

      <div className="metric-desc">{t(`an.desc.${m}`)}</div>

      {loading && <div className="card muted">{t("explorer.loading")}</div>}
      {error && <div className="card error-card">{error}</div>}

      {!loading && !error && series && (
        <div className="card">
          <h3>{t(`an.metrics.${m}`)} ({series.unit}) · {series.points.length} {t("an.points")}</h3>
          {series.points.length === 0 ? <p className="muted">{t("chart.noData")}</p> : (
            <ResponsiveContainer width="100%" height={360}>
              <LineChart data={series.points} margin={{ top: 8, right: 24, bottom: 24, left: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="as_of_date" tick={{ fontSize: 11 }} minTickGap={40} />
                <YAxis domain={["auto", "auto"]} tickFormatter={(v) => Number(v).toFixed(1)}
                       label={{ value: series.unit, angle: -90, position: "insideLeft" }} />
                <Tooltip formatter={(v) => [`${Number(v).toFixed(2)} ${series.unit}`, t(`an.metrics.${m}`)]} />
                <Line dataKey="value" stroke="#2d6cdf" strokeWidth={2} dot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>
      )}

      {!loading && !error && bands && (
        <div className="card">
          <p className="muted chart-note" style={{ marginTop: 0 }}>{t("an.bandsHint")}</p>
          <PercentileBandChart bands={bands} />
        </div>
      )}

      {!loading && !error && heat && (
        <div className="card">
          <p className="muted chart-note" style={{ marginTop: 0 }}>{t("an.heatmapHint")}</p>
          <HeatmapGrid kind="sequential" unit="%"
            rowLabels={heat.tenors.map((x) => `${x}y`)}
            colLabels={heat.dates}
            z={heat.tenors.map((_, ti) => heat.dates.map((_, di) => heat.z[di][ti]))} />
        </div>
      )}

      {!loading && !error && corr && (
        <div className="card">
          <p className="muted chart-note" style={{ marginTop: 0 }}>
            {t("an.correlationHint", { count: corr.n_changes })}
          </p>
          <HeatmapGrid kind="diverging" cellW={54} cellH={40}
            rowLabels={corr.tenors.map((x) => `${x}y`)}
            colLabels={corr.tenors.map((x) => `${x}y`)}
            z={corr.matrix} colLabelEvery={1} />
        </div>
      )}

      {!loading && !error && diff && (
        <div className="card">
          <h3>{diff.date_a} → {diff.date_b}</h3>
          <ResponsiveContainer width="100%" height={360}>
            <ComposedChart data={diff.points} margin={{ top: 8, right: 24, bottom: 24, left: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
              <XAxis dataKey="tenor" type="number" domain={["dataMin", "dataMax"]}
                     tickFormatter={(v) => `${Number(v).toFixed(1)}y`} />
              <YAxis yAxisId="rate" tickFormatter={(v) => Number(v).toFixed(1)}
                     label={{ value: t("chart.rate"), angle: -90, position: "insideLeft" }} />
              <YAxis yAxisId="delta" orientation="right" tickFormatter={(v) => Number(v).toFixed(0)}
                     label={{ value: t("an.deltaBps"), angle: 90, position: "insideRight" }} />
              <Tooltip formatter={(v, n) => [Number(v).toFixed(2), n]} labelFormatter={(v) => `${Number(v).toFixed(2)}y`} />
              <Legend />
              <ReferenceLine yAxisId="delta" y={0} stroke="var(--border)" />
              <Bar yAxisId="delta" dataKey="delta_bps" name={t("an.deltaBps")} fill="#0097a7" opacity={0.35} />
              <Line yAxisId="rate" dataKey="a" name={diff.date_a} stroke="#7b8794" strokeWidth={2} dot={false} isAnimationActive={false} />
              <Line yAxisId="rate" dataKey="b" name={diff.date_b} stroke="#2d6cdf" strokeWidth={2.5} dot={false} isAnimationActive={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}

      {!loading && !error && m === "curvediff" && (!q.date_a || !q.date_b) && (
        <div className="card muted">{t("an.pickTwoDates")}</div>
      )}
    </div>
  );
}
