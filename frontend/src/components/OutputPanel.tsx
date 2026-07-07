import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { PriceResponse } from "../api/client";
import CurveChart, { type Series } from "./CurveChart";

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
  const lang = i18n.language.startsWith("es") ? "es" : "en";
  const isCda = result.pricing_method === "CDA";

  const ytm = nominal ? result.ytm_nominal_pct : result.ytm_eay_pct;
  const asOf = result.curves_used.map((c) => c.as_of_date).sort()[0];
  const explanation = lang === "es" ? result.explanation_es : result.explanation_en;

  const series: Series[] = [];
  if (result.chart_data.sovereign.length)
    series.push({ key: "sov", name: t("chart.sovereign"), color: "#2d6cdf",
                  data: result.chart_data.sovereign });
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
              <Row label={t("output.gSpread")}>{bps(result.g_spread_bps, t("output.na"))} {result.g_spread_bps !== null && t("output.bps")}</Row>
              <Row label={t("output.zSpread")}>
                {result.z_spread_bps === null
                  ? <span title={t("output.zSpreadTooltip")}>{t("output.na")}</span>
                  : `${bps(result.z_spread_bps, "")} ${t("output.bps")}`}
              </Row>
              <Row label={t("output.creditSpread")}>
                {result.credit_spread_bps === null ? t("output.na")
                  : `${result.credit_spread_bps.toFixed(0)} ${t("output.bps")}`}
              </Row>
            </>
          )}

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
      </section>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="yield-row">
      <span className="yield-label">{label}</span>
      <span className="yield-cell">{children}</span>
    </div>
  );
}
