import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { api, ApiError, type CurveMetadataRow } from "../api/client";

const SOURCES = ["sovereign_pyg_zero", "fx_forward", "sovereign_usd_zero",
                 "corporate_pyg", "corporate_usd", "cda"];

interface RunResult {
  status: string;
  results: { source: string; status: string; rows_ingested: number; detail?: string | null }[];
}

const STATUS_BADGE: Record<string, string> = {
  SUCCESS: "badge-ok", SKIPPED: "badge-warn", FAILED: "badge-err",
};

export default function AdminView() {
  const { t } = useTranslation();
  const [rows, setRows] = useState<CurveMetadataRow[] | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [run, setRun] = useState<RunResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadMetadata = () =>
    api.metadata().then((r) => setRows(r.curves)).catch(() => setRows([]));

  useEffect(() => { loadMetadata(); }, []);

  async function trigger(sources?: string[]) {
    setRunning(sources ? sources[0] : "all");
    setError(null);
    try {
      setRun(await api.ingest(sources));
      await loadMetadata();
    } catch (err) {
      setError(err instanceof ApiError ? err.error_en : t("common.error"));
    } finally {
      setRunning(null);
    }
  }

  return (
    <div className="admin">
      <h2>{t("admin.title")}</h2>
      <p className="muted">{t("admin.subtitle")}</p>

      <div className="admin-actions">
        <button className="primary" onClick={() => trigger()} disabled={running !== null}>
          {running === "all" ? t("admin.running") : t("admin.triggerAll")}
        </button>
        {SOURCES.map((s) => (
          <button key={s} onClick={() => trigger([s])} disabled={running !== null}>
            {running === s ? t("admin.running") : s}
          </button>
        ))}
      </div>

      {error && <div className="card error-card">{error}</div>}

      {run && (
        <div className="card">
          <h3>{t("admin.runResult")}: {run.status}</h3>
          <ul className="run-results">
            {run.results.map((r) => (
              <li key={r.source}>
                <span className="run-src">{r.source}</span>
                <span className={`badge ${STATUS_BADGE[r.status] ?? "badge-warn"}`}>
                  {r.status}
                </span>
                <span className="muted">{r.rows_ingested} {t("admin.rows")}</span>
                {r.detail && <span className="run-detail">— {r.detail}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}

      <table className="admin-table">
        <thead>
          <tr>
            <th>{t("admin.curveType")}</th>
            <th>{t("admin.asOf")}</th>
            <th>{t("admin.ingested")}</th>
            <th>{t("admin.status")}</th>
            <th>{t("admin.source")}</th>
            <th>{t("admin.notes")}</th>
          </tr>
        </thead>
        <tbody>
          {(rows ?? []).map((r) => (
            <tr key={r.curve_type}>
              <td>{r.curve_type}</td>
              <td>{r.as_of_date}</td>
              <td>{r.ingestion_timestamp?.replace("T", " ")}</td>
              <td>
                <span className={`badge ${r.status === "SUCCESS" ? "badge-ok"
                  : r.status === "FAILED" ? "badge-err" : "badge-warn"}`}>
                  {r.status}
                </span>
              </td>
              <td>
                {r.source_url
                  ? <a href={r.source_url} target="_blank" rel="noreferrer">BCP ↗</a>
                  : "—"}
              </td>
              <td className="notes-cell">{r.notes ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
