import { useState } from "react";
import YieldSurface3D from "./components/YieldSurface3D";
import "./App.css";

const CURVES = [
  {
    key: "sovereign_pyg",
    label: "PYG Sovereign",
    src: "/surface_sovereign_pyg.json",
    blurb:
      "PYG sovereign zero curve across time. Gaps are tenors/dates with no published data (BCP coverage grew from ~1.5y in 2017 to 10y today). The 2023-01 fit artifact is hidden.",
  },
  {
    key: "fx_forward",
    label: "PYG/USD FX Forward",
    src: "/surface_fx_forward.json",
    blurb:
      "PYG/USD forward price out to 3 years. Rises with tenor (the guaraní is priced to depreciate vs the dollar) and drifts with the spot over time.",
  },
  {
    key: "usd_sovereign",
    label: "USD Sovereign (CIP)",
    src: "/surface_usd_sovereign.json",
    blurb:
      "USD sovereign zero implied from the PYG zero + FX forward via covered interest parity. Illustrative (derived from 3-month tenor up): note the negative region in 2020-21, when low PYG rates fell below the FX-implied depreciation — the instability behind storing only the latest USD curve.",
  },
];

export default function App() {
  const [sel, setSel] = useState(0);
  const curve = CURVES[sel];

  return (
    <div className="app">
      <header className="app-header">
        <h1>CRFA · Curve Surfaces</h1>
        <div className="curve-tabs">
          {CURVES.map((c, i) => (
            <button
              key={c.key}
              className={i === sel ? "curve-tab active" : "curve-tab"}
              onClick={() => setSel(i)}
            >
              {c.label}
            </button>
          ))}
        </div>
        <p className="subtitle">
          {curve.blurb} The colored <strong>surface</strong> is linearly
          interpolated between periods; the dark <strong>ribs</strong> mark actual
          observation dates. Drag to rotate · scroll to zoom.
        </p>
      </header>
      <main className="surface-container">
        <YieldSurface3D key={curve.key} src={curve.src} />
      </main>
    </div>
  );
}
