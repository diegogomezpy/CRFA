import { useState } from "react";
import { useTranslation } from "react-i18next";

import YieldSurface3D from "../components/YieldSurface3D";

// Base surfaces (single curve each).
const BASE = [
  { key: "sovereign_pyg", labelKey: "surfaces.sovereignPyg" },
  { key: "fx_forward", labelKey: "surfaces.fxForward" },
  { key: "usd_sovereign", labelKey: "surfaces.usdSovereign" },
];

// Corporate NSS surfaces need a rating.
const CORP = [
  { key: "corporate_pyg", labelKey: "surfaces.corporatePyg", currency: "pyg" },
  { key: "corporate_usd", labelKey: "surfaces.corporateUsd", currency: "usd" },
];
const RATINGS = ["AAA", "AA", "A", "BBB"];

export default function SurfacesView() {
  const { t } = useTranslation();
  const [sel, setSel] = useState("sovereign_pyg");
  const [rating, setRating] = useState("BBB");

  const corp = CORP.find((c) => c.key === sel);
  const src = corp
    ? `/surface_corporate_${corp.currency}_${rating.toLowerCase()}.json`
    : `/surface_${sel}.json`;

  return (
    <div className="surfaces-view">
      <div className="curve-tabs">
        {[...BASE, ...CORP].map((c) => (
          <button
            key={c.key}
            className={c.key === sel ? "curve-tab active" : "curve-tab"}
            onClick={() => setSel(c.key)}
          >
            {t(c.labelKey)}
          </button>
        ))}
        {corp && (
          <select className="rating-select" value={rating}
                  onChange={(e) => setRating(e.target.value)}>
            {RATINGS.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        )}
      </div>
      <p className="muted" style={{ margin: "0 0 10px", fontSize: "0.85rem" }}>
        {t("surfaces.hint")}
      </p>
      <div className="surface-container">
        <YieldSurface3D key={src} src={src} />
      </div>
    </div>
  );
}
