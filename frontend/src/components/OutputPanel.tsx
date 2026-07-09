import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { PriceResponse } from "../api/client";
import CurveChart, { type Series } from "./CurveChart";
import InfoTip from "./InfoTip";
import PriceYieldChart from "./PriceYieldChart";

const ddmmyyyy = (iso: string) => {
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
};

function bps(v: number | null, na: string) {
  return v === null ? na : `${v > 0 ? "+" : ""}${v.toFixed(0)}`;
}

export default function OutputPanel({ result }: { result: PriceResponse }) {
  const { t, i18n } = useTranslation();
  const [nominal, setNominal] = useState(false);
  const [showExpl, setShowExpl] = useState(true);
  const [showCf, setShowCf] = useState(false);
  const lang = i18n.language.startsWith("es") ? "es" : "en";
  const isCda = result.pricing_method === "CDA";

  const ytm = nominal ? result.ytm_nominal_pct : result.ytm_eay_pct;
  const asOf = result.curves_used.map((c) => c.as_of_date).sort()[0];
  const explanation = lang === "es" ? result.explanation_es : result.explanation_en;

  const series: Series[] = [];
  if (result.chart_data.sovereign.length)
    series.push({ key: "sov", name: t("chart.sovereign"), color: "#2d6cdf",
                  data: result.chart_data.sovereign });
  if (result.chart_data.par.length)
    series.push({ key: "par", name: t("chart.par"), color: "#0097a7",
                  data: result.chart_data.par });
  if (result.chart_data.corporate.length)
    series.push({
      key: "corp", color: isCda ? "#2e7d32" : "#7b1fa2",
      name: isCda ? t("chart.cdaCurve") : t("chart.corporate"),
      data: result.chart_data.corporate,
    });

  return (
    <div className="output">
      <section className="card">
        <h2>{t("output.title")}</h2>
        <div className="yield-grid">
          <Row label={isCda ? t("output.ytm") : t("output.fairValueYtm")}>
            <span className="yield-value">{ytm.toFixed(2)}%</span>
            <span className="unit-toggle" role="group">
              <button className={!nominal ? "active" : ""} onClick={() => setNominal(false)}>
                {t("output.eay")}
              </button>
              <button className={nominal ? "active" : ""} onClick={() => setNominal(true)}>
                {t("output.nominal")}
              </button>
            </span>
          </Row>

          <Row label={result.price_is_fair_value ? t("output.fairPrice") : t("output.cleanPrice")}>
            <span className="price-value">{result.clean_price_per_100.toFixed(3)}</span>
            <span className="muted">{t("output.per100")}</span>
          </Row>
          <Row label={t("output.dirtyPrice")}>
            {result.dirty_price_per_100.toFixed(3)}{" "}
            <span className="muted">
              ({t("output.accrued")} {result.accrued_interest_per_100.toFixed(3)})
            </span>
          </Row>

          {!isCda && (
            <>
              <Row label={<>{t("output.gSpread")}<InfoTip text={t("output.help.gSpread")} /></>}>
                {bps(result.g_spread_bps, t("output.na"))} {result.g_spread_bps !== null && t("output.bps")}
              </Row>
              <Row label={<>{t("output.zSpread")}<InfoTip text={t("output.help.zSpread")} /></>}>
                {result.z_spread_bps === null
                  ? <span title={t("output.zSpreadTooltip")}>{t("output.na")}</span>
                  : `${bps(result.z_spread_bps, "")} ${t("output.bps")}`}
              </Row>
              <Row label={<>{t("output.creditSpread")}<InfoTip text={t("output.help.creditSpread")} /></>}>
                {result.credit_spread_bps === null ? t("output.na")
                  : `${result.credit_spread_bps.toFixed(0)} ${t("output.bps")}`}
              </Row>
            </>
          )}

          <Row label={<>{t("risk.modDuration")}<InfoTip text={t("risk.help.modDuration")} /></>}>
            {result.risk.modified_duration.toFixed(2)} <span className="muted">{t("risk.years")}</span>
            <span className="muted"> · {t("risk.macaulay")} {result.risk.macaulay_duration.toFixed(2)}</span>
          </Row>
          <Row label={<>{t("risk.convexity")}<InfoTip text={t("risk.help.convexity")} /></>}>
            {result.risk.convexity.toFixed(2)}
          </Row>
          <Row label={<>{t("risk.dv01")}<InfoTip text={t("risk.help.dv01")} /></>}>
            {result.risk.dv01_per_100.toFixed(4)} <span className="muted">{t("output.per100")}</span>
          </Row>

          <Row label={t("output.pricingMethod")}>
            {t(`output.method.${result.pricing_method}`)}
          </Row>
          <Row label={t("output.confidence")}>
            <span className={`badge ${result.confidence === "HIGH" ? "badge-ok" : "badge-err"}`}>
              {result.confidence}
            </span>
          </Row>
          <Row label={t("output.asOf")}>{asOf ? ddmmyyyy(asOf) : "—"}</Row>
          <Row label={t("output.dataSources")}>
            <ul className="sources">
              {result.curves_used.map((c) => (
                <li key={c.name}>
                  {c.source_url
                    ? <a href={c.source_url} target="_blank" rel="noreferrer">{c.name} ↗</a>
                    : c.name}
                  {" "}<span className="muted">({ddmmyyyy(c.as_of_date)})</span>
                </li>
              ))}
            </ul>
          </Row>
        </div>
      </section>

      <section className="card">
        <div className="card-head">
          <h3>{t("output.explanation")}</h3>
          <button className="link" onClick={() => setShowExpl((s) => !s)}>
            {showExpl ? t("output.explanationHide") : t("output.explanationShow")}
          </button>
        </div>
        {showExpl && <p className="explanation">{explanation}</p>}
      </section>

      <section className="card">
        <h3>{t("chart.title")}</h3>
        <CurveChart series={series} bondPosition={result.chart_data.bond_position} />
        {result.chart_data.par.length > 0 && (
          <p className="muted chart-note">{t("chart.parZeroNote")}</p>
        )}
      </section>

      <section className="card">
        <h3>{t("py.title")}</h3>
        <p className="muted" style={{ margin: "0 0 8px", fontSize: "0.82rem" }}>
          {t("py.hint")}
        </p>
        <PriceYieldChart
          points={result.price_yield_curve}
          currentYieldPct={result.ytm_eay_pct}
          currentPrice={result.dirty_price_per_100}
        />
      </section>

      <section className="card">
        <div className="card-head">
          <h3>{t("cf.title")}</h3>
          <button className="link" onClick={() => setShowCf((s) => !s)}>
            {showCf ? t("output.explanationHide") : t("output.explanationShow")}
          </button>
        </div>
        {showCf && (
          <div className="cf-table-wrap">
            <table className="cf-table">
              <thead>
                <tr>
                  <th>{t("cf.date")}</th>
                  <th>{t("cf.years")}</th>
                  <th>{t("cf.kind")}</th>
                  <th>{t("cf.amount")}</th>
                  <th>{t("cf.df")}</th>
                  <th>{t("cf.pv")}</th>
                  <th>{t("cf.weight")}</th>
                </tr>
              </thead>
              <tbody>
                {result.cashflow_breakdown.map((r, i) => (
                  <tr key={i}>
                    <td>{r.date}</td>
                    <td>{r.years.toFixed(2)}</td>
                    <td>{t(`cf.kinds.${r.kind}`)}</td>
                    <td>{r.amount.toFixed(3)}</td>
                    <td>{r.discount_factor.toFixed(4)}</td>
                    <td>{r.present_value.toFixed(3)}</td>
                    <td>
                      <span className="cf-weight-bar" style={{ width: `${Math.min(100, r.weight_pct * 2)}%` }} />
                      {r.weight_pct.toFixed(1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

function Row({ label, children }: { label: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="yield-row">
      <span className="yield-label">{label}</span>
      <span className="yield-cell">{children}</span>
    </div>
  );
}
