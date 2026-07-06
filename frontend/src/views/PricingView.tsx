import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { PriceResponse } from "../api/client";
import InstrumentForm from "../components/InstrumentForm";
import OutputPanel from "../components/OutputPanel";

export default function PricingView() {
  const { t } = useTranslation();
  const [result, setResult] = useState<PriceResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  return (
    <div className="pricing-view">
      <div className="left-panel">
        <InstrumentForm
          onResult={(r) => { setResult(r); setError(null); }}
          onError={(msg) => { setError(msg); setResult(null); }}
          onLoading={setLoading}
        />
      </div>
      <div className="right-panel">
        {loading && <p className="muted">{t("form.submitting")}</p>}
        {error && <div className="card error-card" role="alert">{error}</div>}
        {!loading && !error && !result && (
          <div className="card muted empty-output">{t("output.empty")}</div>
        )}
        {!loading && result && <OutputPanel result={result} />}
      </div>
    </div>
  );
}
