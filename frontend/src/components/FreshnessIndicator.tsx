import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { api, type CurveMetadataRow } from "../api/client";

const STALE_DAYS = 45;
const REFERENCE_DATE = new Date();

function ageDays(iso: string): number {
  const then = new Date(iso + "T00:00:00");
  return Math.floor((REFERENCE_DATE.getTime() - then.getTime()) / 86_400_000);
}

/** Header data-freshness indicator: latest curve as-of dates + a staleness badge
 *  that expands to show exactly which curves are stale and how old they are. */
export default function FreshnessIndicator() {
  const { t } = useTranslation();
  const [rows, setRows] = useState<CurveMetadataRow[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);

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
  const stale = success
    .map((r) => ({ ...r, age: ageDays(r.as_of_date) }))
    .filter((r) => r.age > STALE_DAYS)
    .sort((a, b) => b.age - a.age);

  return (
    <span className="freshness">
      <span className="freshness-label">
        {t("freshness.label")} {latest ?? "—"}
      </span>
      {stale.length > 0 && (
        <span className="stale-wrap">
          <button className="badge badge-warn stale-badge" onClick={() => setOpen((o) => !o)}>
            ⚠ {t("freshness.stale")} ({stale.length}) ▾
          </button>
          {open && (
            <div className="stale-popover">
              <div className="stale-popover-title">
                {t("freshness.staleTitle", { count: stale.length })}
              </div>
              <ul>
                {stale.map((r) => (
                  <li key={r.curve_type}>
                    <span className="stale-name">{r.curve_type}</span>
                    <span className="muted">{r.as_of_date}</span>
                    <span className="stale-age">{t("freshness.daysOld", { count: r.age })}</span>
                    {r.source_url && (
                      <a href={r.source_url} target="_blank" rel="noreferrer">↗</a>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </span>
      )}
    </span>
  );
}
