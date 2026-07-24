// Typed client for the CRFA API. Calls are proxied to the FastAPI backend
// (see vite.config.ts). Errors carry the backend's bilingual {error_en, error_es}.

export type Currency = "PYG" | "USD";
export type InstrumentType = "bond" | "treasury" | "cda";
export type Rating = "AAA" | "AA" | "A" | "BBB";
export type IssuerType = "banco" | "financiera";
export type CurveType = "sovereign" | "corporate" | "cda";

export interface PriceRequest {
  instrument_type: InstrumentType;
  issuer_name?: string | null;
  currency: Currency;
  rating?: Rating | null;
  issuer_type?: IssuerType | null;
  face_value: number;
  coupon_rate_pct: number;
  coupon_frequency: string;
  day_count_convention: string;
  business_day_convention: string;
  issue_date: string;
  maturity_date: string;
  settlement_date: string;
  clean_price?: number | null;
}

export interface CurveRef {
  name: string;
  as_of_date: string;
  source_url?: string | null;
}
export interface ChartPoint {
  tenor_years: number;
  rate_pct: number;
}
export interface RiskMetrics {
  macaulay_duration: number;
  modified_duration: number;
  convexity: number;
  dv01_per_100: number;
}
export interface CashflowRow {
  date: string;
  years: number;
  kind: string;
  amount: number;
  discount_factor: number;
  present_value: number;
  weight_pct: number;
}
export interface PriceYieldPoint {
  yield_pct: number;
  price_per_100: number;
  duration_line_per_100: number;
}

export interface PriceResponse {
  ytm_eay_pct: number;
  ytm_nominal_pct: number;
  clean_price_per_100: number;
  dirty_price_per_100: number;
  accrued_interest_per_100: number;
  price_is_fair_value: boolean;
  g_spread_bps: number | null;
  z_spread_bps: number | null;
  credit_spread_bps: number | null;
  risk: RiskMetrics;
  pricing_method: string;
  confidence: string;
  curves_used: CurveRef[];
  explanation_en: string;
  explanation_es: string;
  chart_data: {
    sovereign: ChartPoint[];
    corporate: ChartPoint[];
    par: ChartPoint[];
    bond_position: { tenor_years: number; ytm_pct: number };
  };
  cashflow_breakdown: CashflowRow[];
  price_yield_curve: PriceYieldPoint[];
}

export interface CurveMetadataRow {
  curve_type: string;
  as_of_date: string;
  ingestion_timestamp: string;
  status: string;
  notes: string | null;
  source_url?: string | null;
}

export interface CurveSnapshot {
  as_of_date: string;
  data: ChartPoint[];
}

export class ApiError extends Error {
  error_en: string;
  error_es: string;
  status: number;
  constructor(status: number, error_en: string, error_es: string) {
    super(error_en);
    this.status = status;
    this.error_en = error_en;
    this.error_es = error_es;
  }
  localized(lang: string): string {
    return lang.startsWith("es") ? this.error_es : this.error_en;
  }
}

export interface IngestSourceResult {
  source: string;
  status: string;
  rows_ingested: number;
  detail?: string | null;
}

// One NDJSON line from POST /api/ingest/stream. `type` discriminates the shape.
export interface IngestEvent {
  type: "start" | "step_start" | "log" | "step_done" | "done" | "error";
  total_steps?: number;
  steps?: string[];
  index?: number;
  step?: string;
  sources?: string[];
  message?: string;
  results?: IngestSourceResult[];
  status?: string;
  error_en?: string;
  error_es?: string;
}

// Stream the ingestion run, yielding each progress event as it arrives. Reads
// the NDJSON body line by line so the UI can drive a live progress bar.
async function* ingestStream(sources?: string[]): AsyncGenerator<IngestEvent> {
  const res = await fetch("/api/ingest/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sources: sources ?? null }),
  });
  if (!res.ok || !res.body) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(
      res.status,
      body?.error_en ?? `Stream failed (${res.status}).`,
      body?.error_es ?? `La transmisión falló (${res.status}).`,
    );
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let nl: number;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (line) yield JSON.parse(line) as IngestEvent;
    }
  }
  const tail = buf.trim();
  if (tail) yield JSON.parse(tail) as IngestEvent;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const en = body?.error_en ?? `Request failed (${res.status}).`;
    const es = body?.error_es ?? `La solicitud falló (${res.status}).`;
    throw new ApiError(res.status, en, es);
  }
  return body as T;
}

export const api = {
  price: (req: PriceRequest) =>
    request<PriceResponse>("/api/price", { method: "POST", body: JSON.stringify(req) }),

  metadata: () =>
    request<{ curves: CurveMetadataRow[] }>("/api/curves/metadata"),

  latest: (params: Record<string, string>) =>
    request<{ as_of_date: string; data: ChartPoint[] }>(
      "/api/curves/latest?" + new URLSearchParams(params).toString()),

  history: (params: Record<string, string>) =>
    request<{ snapshots: CurveSnapshot[] }>(
      "/api/curves/history?" + new URLSearchParams(params).toString()),

  ingest: (sources?: string[]) =>
    request<{ status: string; results: IngestSourceResult[] }>(
      "/api/ingest/trigger", { method: "POST", body: JSON.stringify({ sources: sources ?? null }) }),

  ingestStream,

  analyticsSeries: (params: Record<string, string>) =>
    request<SeriesResult>("/api/analytics/series?" + new URLSearchParams(params).toString()),

  analyticsPercentiles: (params: Record<string, string>) =>
    request<PercentileResult>("/api/analytics/percentiles?" + new URLSearchParams(params).toString()),

  analyticsHeatmap: (params: Record<string, string>) =>
    request<HeatmapResult>("/api/analytics/heatmap?" + new URLSearchParams(params).toString()),

  analyticsCorrelation: (params: Record<string, string>) =>
    request<CorrelationResult>("/api/analytics/correlation?" + new URLSearchParams(params).toString()),

  analyticsCurveDiff: (params: Record<string, string>) =>
    request<CurveDiffResult>("/api/analytics/curve-diff?" + new URLSearchParams(params).toString()),
};

export interface HeatmapResult {
  dates: string[];
  tenors: number[];
  z: (number | null)[][];
  min: number | null;
  max: number | null;
}
export interface CorrelationResult {
  tenors: number[];
  n_changes: number;
  matrix: (number | null)[][];
}
export interface CurveDiffResult {
  date_a: string;
  date_b: string;
  points: { tenor: number; a: number; b: number; delta_bps: number }[];
}

export interface SeriesResult {
  metric: string;
  unit: string;
  points: { as_of_date: string; value: number }[];
}
export interface PercentileBand {
  tenor: number;
  p5: number; p25: number; p50: number; p75: number; p95: number;
  min: number; max: number; latest: number | null;
}
export interface PercentileResult {
  currency: string;
  type: string;
  latest_as_of: string;
  n_snapshots: number;
  bands: PercentileBand[];
}
