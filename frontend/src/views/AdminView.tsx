import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { api, ApiError, type CurveMetadataRow, type IngestSourceResult } from "../api/client";

const SOURCES = ["sovereign_pyg_zero", "fx_forward", "sovereign_usd_zero",
                 "corporate_pyg", "corporate_usd", "cda", "irm_auction"];

interface RunResult {
  status: string;
  results: IngestSourceResult[];
}

interface Progress {
  total: number;        // steps in this run (0 until the run announces itself)
  stepsDone: number;    // steps fully completed
  currentStep: string | null;
  sub: number;          // 0..1 progress within the current step (from [i/n] logs)
  log: string[];        // recent progress lines, oldest first
}

const EMPTY_PROGRESS: Progress = { total: 0, stepsDone: 0, currentStep: null, sub: 0, log: [] };

const STATUS_BADGE: Record<string, string> = {
  SUCCESS: "badge-ok", SKIPPED: "badge-warn", FAILED: "badge-err",
};

// Scraper logs count per-date work as "[i/n]" — use it to move the bar within a step.
function subFraction(msg: string): number | null {
  const m = msg.match(/\[(\d+)\/(\d+)\]/);
  if (!m) return null;
  const n = Number(m[2]);
  return n > 0 ? Math.min(Number(m[1]) / n, 1) : null;
}

export default function AdminView() {
  const { t } = useTranslation();
  const [rows, setRows] = useState<CurveMetadataRow[] | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [run, setRun] = useState<RunResult | null>(null);
  const [prog, setProg] = useState<Progress>(EMPTY_PROGRESS);
  const [error, setError] = useState<string | null>(null);
  const logRef = useRef<HTMLPreElement>(null);

  const loadMetadata = () =>
    api.metadata().then((r) => setRows(r.curves)).catch(() => setRows([]));

  useEffect(() => { loadMetadata(); }, []);

  // Keep the live log scrolled to the newest line.
  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [prog.log]);

  async function trigger(sources?: string[]) {
    setRunning(sources ? sources[0] : "all");
    setError(null);
    setRun(null);
    setProg(EMPTY_PROGRESS);
    try {
      for await (const ev of api.ingestStream(sources)) {
        if (ev.type === "start") {
          setProg({ ...EMPTY_PROGRESS, total: ev.total_steps ?? 0,
            log: [`▸ ${ev.total_steps} ${t("admin.steps")}: ${(ev.steps ?? []).join(", ")}`] });
        } else if (ev.type === "step_start") {
          setProg((p) => ({ ...p, currentStep: ev.step ?? null, sub: 0,
            log: [...p.log, `── ${ev.step} ──`] }));
        } else if (ev.type === "log") {
          const s = subFraction(ev.message ?? "");
          setProg((p) => ({ ...p, sub: s ?? p.sub,
            log: [...p.log, `${ev.step}: ${ev.message}`].slice(-250) }));
        } else if (ev.type === "step_done") {
          setProg((p) => ({ ...p, stepsDone: p.stepsDone + 1, sub: 0, currentStep: null }));
        } else if (ev.type === "done") {
          setRun({ status: ev.status ?? "SUCCESS", results: ev.results ?? [] });
          setProg((p) => ({ ...p, stepsDone: p.total, sub: 0, currentStep: null }));
        } else if (ev.type === "error") {
          setError(ev.error_en ?? t("common.error"));
        }
      }
      await loadMetadata();
    } catch (err) {
      setError(err instanceof ApiError ? err.error_en : t("common.error"));
    } finally {
      setRunning(null);
    }
  }

  const finished = run !== null && running === null;
  const indeterminate = running !== null && prog.total === 0;
  const frac = finished ? 1
    : prog.total > 0 ? Math.min((prog.stepsDone + prog.sub) / prog.total, 0.99) : 0;
  const pct = Math.round(frac * 100);
  const showProgress = running !== null || prog.total > 0;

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

      {showProgress && (
        <div className="card ingest-progress">
          <div className="card-head">
            <h3>{running !== null ? t("admin.running") : t("admin.runResult")}</h3>
            <span className="muted">
              {pct}%{prog.currentStep ? ` · ${prog.currentStep}` : ""}
            </span>
          </div>
          <div className={`progress-track${indeterminate ? " indeterminate" : ""}`}>
            <div className="progress-fill"
                 style={indeterminate ? undefined : { width: `${pct}%` }} />
          </div>
          {prog.total > 0 && (
            <div className="progress-steps muted">
              {prog.stepsDone}/{prog.total} {t("admin.steps")}
            </div>
          )}
          {prog.log.length > 0 && (
            <pre className="ingest-log" ref={logRef}>{prog.log.join("\n")}</pre>
          )}
        </div>
      )}

      {finished && (
        <div className="card">
          <h3>{t("admin.runResult")}: {run!.status}</h3>
          <ul className="run-results">
            {run!.results.map((r) => (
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
