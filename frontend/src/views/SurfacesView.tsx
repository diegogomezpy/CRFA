import { useState } from "react";
import { useTranslation } from "react-i18next";

import YieldSurface3D from "../components/YieldSurface3D";

// Pre-exported surface payloads (scripts/gen_surface_json.py).
const CURVES = [
  { key: "sovereign_pyg", labelKey: "surfaces.sovereignPyg", src: "/surface_sovereign_pyg.json" },
  { key: "fx_forward", labelKey: "surfaces.fxForward", src: "/surface_fx_forward.json" },
  { key: "usd_sovereign", labelKey: "surfaces.usdSovereign", src: "/surface_usd_sovereign.json" },
];

export default function SurfacesView() {
  const { t } = useTranslation();
  const [sel, setSel] = useState(0);
  const curve = CURVES[sel];

  return (
    <div className="surfaces-view">
      <div className="curve-tabs">
        {CURVES.map((c, i) => (
          <button
            key={c.key}
            className={i === sel ? "curve-tab active" : "curve-tab"}
            onClick={() => setSel(i)}
          >
            {t(c.labelKey)}
          </button>
        ))}
      </div>
      <p className="muted" style={{ margin: "0 0 10px", fontSize: "0.85rem" }}>
        {t("surfaces.hint")}
      </p>
      <div className="surface-container">
        <YieldSurface3D key={curve.key} src={curve.src} />
      </div>
    </div>
  );
}
