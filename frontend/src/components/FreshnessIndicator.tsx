import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { api, type CurveMetadataRow } from "../api/client";

const STALE_DAYS = 45;
// Reference "today" for the demo dataset (curves are monthly snapshots from 2026).
const REFERENCE_DATE = new Date();

function ageDays(iso: string): number {
  const then = new Date(iso + "T00:00:00");
  return Math.floor((REFERENCE_DATE.getTime() - then.getTime()) / 86_400_000);
}

/** Header data-freshness indicator: latest curve as-of dates + staleness badge. */
export default function FreshnessIndicator() {
  const { t } = useTranslation();
  const [rows, setRows] = useState<CurveMetadataRow[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    api.metadata()
      .then((r) => setRows(r.curves))
      .catch(() => setFailed(true));
  }, []);

  if (failed) return <span className="freshness error">{t("freshness.error")}</span>;
  if (!rows) return <span className="freshness">{t("freshness.loading")}</span>;

  const success = rows.filter((r) => r.status === "SUCCESS" && r.as_of_date);
  const latest = success.reduce<string | null>(
    (m, r) => (m === null || r.as_of_date > m ? r.as_of_date : m), null);
  const staleCount = success.filter((r) => ageDays(r.as_of_date) > STALE_DAYS).length;

  return (
    <span className="freshness" title={rows.map((r) => `${r.curve_type}: ${r.as_of_date}`).join("\n")}>
      <span className="freshness-label">
        {t("freshness.label")} {latest ?? "—"}
      </span>
      {staleCount > 0 && (
        <span className="badge badge-warn" title={t("freshness.staleTitle", { count: staleCount })}>
          ⚠ {t("freshness.stale")} ({staleCount})
        </span>
      )}
    </span>
  );
}
