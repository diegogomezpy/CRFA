import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { api, ApiError, type PriceRequest, type PriceResponse } from "../api/client";

const FREQUENCIES = ["annual", "semi_annual", "quarterly", "monthly", "bi_monthly", "bi_annual"];
const DAY_COUNTS = ["Actual/365", "Actual/360", "30/360"];
const RATINGS = ["AAA", "AA", "A", "BBB"];

const today = () => new Date().toISOString().slice(0, 10);

// A date offset from today by whole + fractional years, ISO yyyy-mm-dd.
function isoOffsetYears(deltaYears: number): string {
  const d = new Date();
  d.setMonth(d.getMonth() + Math.round(deltaYears * 12));
  return d.toISOString().slice(0, 10);
}

function addMonthsIso(iso: string, months: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const base = new Date(Date.UTC(y, m - 1, d));
  base.setUTCMonth(base.getUTCMonth() + months);
  return base.toISOString().slice(0, 10);
}

function yearsBetweenIso(a: string, b: string): number {
  const da = Date.parse(a + "T00:00:00Z");
  const db = Date.parse(b + "T00:00:00Z");
  return (db - da) / (365.25 * 86_400_000);
}

const fmtTerm = (years: number) => (Math.round(years * 100) / 100).toString();

interface FormState {
  instrument_type: "bond" | "treasury" | "cda";
  issuer_name: string;
  currency: "PYG" | "USD";
  rating: string;
  issuer_type: "banco" | "financiera";
  face_value: string;
  coupon_rate_pct: string;
  coupon_frequency: string;
  day_count_convention: string;
  business_day_convention: string;
  issue_date: string;
  maturity_date: string;
  term_years: string;
  settlement_date: string;
  clean_price: string;
}

const DEFAULTS: FormState = {
  instrument_type: "bond",
  issuer_name: "",
  currency: "PYG",
  rating: "AAA",
  issuer_type: "banco",
  face_value: "100",
  coupon_rate_pct: "",
  coupon_frequency: "quarterly",
  day_count_convention: "Actual/365",
  business_day_convention: "next",
  issue_date: "",
  maturity_date: "",
  term_years: "",
  settlement_date: today(),
  clean_price: "",
};

// Common Paraguayan instrument configurations (BVA corporate bonds are modally
// quarterly-coupon; Bonos del Tesoro are semi-annual and longer-dated; CDAs are
// short bank deposits). Dates are set relative to today so they stay valid.
const PRESETS: { key: string; labelKey: string; make: () => FormState }[] = [
  {
    key: "pyg_corp", labelKey: "form.presets.pygCorp",
    make: () => ({ ...DEFAULTS, instrument_type: "bond", currency: "PYG", rating: "A",
      coupon_rate_pct: "11", coupon_frequency: "quarterly", face_value: "100",
      issue_date: isoOffsetYears(-1), maturity_date: isoOffsetYears(4), term_years: "5",
      settlement_date: today() }),
  },
  {
    key: "pyg_treasury", labelKey: "form.presets.pygTreasury",
    make: () => ({ ...DEFAULTS, instrument_type: "treasury", currency: "PYG",
      coupon_rate_pct: "8", coupon_frequency: "semi_annual", face_value: "100",
      issue_date: isoOffsetYears(-1), maturity_date: isoOffsetYears(9), term_years: "10",
      settlement_date: today() }),
  },
  {
    key: "usd_corp", labelKey: "form.presets.usdCorp",
    make: () => ({ ...DEFAULTS, instrument_type: "bond", currency: "USD", rating: "AA",
      coupon_rate_pct: "6.5", coupon_frequency: "semi_annual", face_value: "100",
      issue_date: isoOffsetYears(-1), maturity_date: isoOffsetYears(4), term_years: "5",
      settlement_date: today() }),
  },
  {
    key: "pyg_cda", labelKey: "form.presets.pygCda",
    make: () => ({ ...DEFAULTS, instrument_type: "cda", currency: "PYG",
      issuer_type: "banco", coupon_rate_pct: "8", coupon_frequency: "quarterly",
      face_value: "1000000", issue_date: isoOffsetYears(-0.5),
      maturity_date: isoOffsetYears(1.5), term_years: "2", settlement_date: today() }),
  },
];

interface Props {
  onResult: (r: PriceResponse) => void;
  onError: (msg: string) => void;
  onLoading: (loading: boolean) => void;
}

export default function InstrumentForm({ onResult, onError, onLoading }: Props) {
  const { t, i18n } = useTranslation();
  const [form, setForm] = useState<FormState>(DEFAULTS);
  const [submitting, setSubmitting] = useState(false);
  const isCda = form.instrument_type === "cda";
  const isTreasury = form.instrument_type === "treasury";

  const set = (k: keyof FormState, v: string) => setForm((f) => ({ ...f, [k]: v }));

  // Issue date, maturity date and term are linked: editing any two updates the
  // third (issue + term -> maturity; maturity + term -> issue; issue + maturity
  // -> term). Whichever field you didn't just touch is recomputed.
  const setIssue = (v: string) => setForm((f) => {
    const n = Number(f.term_years);
    if (v && f.term_years && n > 0) return { ...f, issue_date: v, maturity_date: addMonthsIso(v, Math.round(n * 12)) };
    if (v && f.maturity_date) return { ...f, issue_date: v, term_years: fmtTerm(yearsBetweenIso(v, f.maturity_date)) };
    return { ...f, issue_date: v };
  });
  const setMaturity = (v: string) => setForm((f) => {
    const n = Number(f.term_years);
    if (v && f.issue_date) return { ...f, maturity_date: v, term_years: fmtTerm(yearsBetweenIso(f.issue_date, v)) };
    if (v && f.term_years && n > 0) return { ...f, maturity_date: v, issue_date: addMonthsIso(v, -Math.round(n * 12)) };
    return { ...f, maturity_date: v };
  });
  const setTerm = (v: string) => setForm((f) => {
    const n = Number(v);
    if (v && n > 0 && f.issue_date) return { ...f, term_years: v, maturity_date: addMonthsIso(f.issue_date, Math.round(n * 12)) };
    if (v && n > 0 && f.maturity_date) return { ...f, term_years: v, issue_date: addMonthsIso(f.maturity_date, -Math.round(n * 12)) };
    return { ...f, term_years: v };
  });

  const errors = useMemo(() => validate(form), [form]);
  const isValid = Object.keys(errors).length === 0;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!isValid) return;
    setSubmitting(true);
    onLoading(true);
    try {
      const res = await api.price(toRequest(form));
      onResult(res);
      // Keep the inputs so the trader can tweak and re-quote quickly.
    } catch (err) {
      onError(err instanceof ApiError ? err.localized(i18n.language) : t("common.error"));
    } finally {
      setSubmitting(false);
      onLoading(false);
    }
  }

  return (
    <form className="form" onSubmit={submit} noValidate>
      <h2>{t("form.title")}</h2>

      <div className="presets">
        <span className="presets-label">{t("form.presets.title")}</span>
        <div className="preset-btns">
          {PRESETS.map((p) => (
            <button key={p.key} type="button" className="preset-btn"
                    onClick={() => setForm(p.make())}>
              {t(p.labelKey)}
            </button>
          ))}
        </div>
      </div>

      <label>
        {t("form.instrumentType")}
        <select value={form.instrument_type}
                onChange={(e) => set("instrument_type", e.target.value)}>
          <option value="bond">{t("form.bond")}</option>
          <option value="treasury">{t("form.treasury")}</option>
          <option value="cda">{t("form.cda")}</option>
        </select>
      </label>

      <label>
        {t("form.issuerName")}
        <input value={form.issuer_name} onChange={(e) => set("issuer_name", e.target.value)} />
      </label>

      <label>
        {t("form.currency")}
        <select value={form.currency} onChange={(e) => set("currency", e.target.value)}>
          <option value="PYG">PYG</option>
          <option value="USD">USD</option>
        </select>
      </label>

      {!isCda && !isTreasury && (
        <label>
          {t("form.rating")}
          <select value={form.rating} onChange={(e) => set("rating", e.target.value)}>
            {RATINGS.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </label>
      )}

      {isCda && (
        <label>
          {t("form.issuerType")}
          <select value={form.issuer_type} onChange={(e) => set("issuer_type", e.target.value)}>
            <option value="banco">{t("form.banco")}</option>
            <option value="financiera">{t("form.financiera")}</option>
          </select>
        </label>
      )}

      <Field label={t("form.faceValue")} error={errors.face_value && t(errors.face_value)}>
        <input type="number" step="any" value={form.face_value}
               onChange={(e) => set("face_value", e.target.value)} />
      </Field>

      <Field label={t("form.couponRate")} error={errors.coupon_rate_pct && t(errors.coupon_rate_pct)}>
        <input type="number" step="any" value={form.coupon_rate_pct}
               onChange={(e) => set("coupon_rate_pct", e.target.value)} />
      </Field>

      <label>
        {t("form.couponFrequency")}
        <select value={form.coupon_frequency} onChange={(e) => set("coupon_frequency", e.target.value)}>
          {FREQUENCIES.map((f) => <option key={f} value={f}>{t(`form.freq.${f}`)}</option>)}
        </select>
      </label>

      <label>
        {t("form.dayCount")}
        <select value={form.day_count_convention}
                onChange={(e) => set("day_count_convention", e.target.value)}>
          {DAY_COUNTS.map((d) => <option key={d} value={d}>{d}</option>)}
        </select>
      </label>

      <label>
        {t("form.businessDay")}
        <select value={form.business_day_convention}
                onChange={(e) => set("business_day_convention", e.target.value)}>
          <option value="next">{t("form.bdc.next")}</option>
          <option value="previous">{t("form.bdc.previous")}</option>
        </select>
      </label>

      <label>
        {t("form.issueDate")}
        <input type="date" value={form.issue_date} onChange={(e) => setIssue(e.target.value)} />
      </label>

      <Field label={t("form.term")} hint={t("form.termHint")}>
        <input type="number" step="any" min="0" value={form.term_years}
               onChange={(e) => setTerm(e.target.value)} />
      </Field>

      <Field label={t("form.maturityDate")} error={errors.maturity_date && t(errors.maturity_date)}>
        <input type="date" value={form.maturity_date}
               onChange={(e) => setMaturity(e.target.value)} />
      </Field>

      <label>
        {t("form.settlementDate")}
        <input type="date" value={form.settlement_date}
               onChange={(e) => set("settlement_date", e.target.value)} />
      </label>

      <Field label={t("form.cleanPrice")} error={errors.clean_price && t(errors.clean_price)}
             hint={t("form.cleanPriceHint")}>
        <input type="number" step="any" value={form.clean_price}
               onChange={(e) => set("clean_price", e.target.value)} />
      </Field>

      <div className="form-actions">
        <button type="submit" className="primary" disabled={!isValid || submitting}>
          {submitting ? t("form.submitting") : t("form.submit")}
        </button>
        <button type="button" onClick={() => setForm({ ...DEFAULTS, settlement_date: today() })}>
          {t("form.reset")}
        </button>
      </div>
    </form>
  );
}

function Field({ label, error, hint, children }: {
  label: string; error?: string | false; hint?: string; children: React.ReactNode;
}) {
  return (
    <label>
      {label}
      {children}
      {hint && <small className="hint">{hint}</small>}
      {error && <small className="field-error">{error}</small>}
    </label>
  );
}

function validate(f: FormState): Record<string, string> {
  const e: Record<string, string> = {};
  const face = Number(f.face_value);
  const coupon = Number(f.coupon_rate_pct);

  if (!f.face_value || !(face > 0)) e.face_value = "validation.facePositive";
  if (f.coupon_rate_pct === "" || coupon < 0 || coupon > 50) e.coupon_rate_pct = "validation.couponRange";
  if (!f.issue_date) e.issue_date = "validation.required";
  if (!f.settlement_date) e.settlement_date = "validation.required";
  if (!f.maturity_date) e.maturity_date = "validation.required";
  else if (f.settlement_date && f.maturity_date <= f.settlement_date)
    e.maturity_date = "validation.maturityAfterSettlement";
  if (f.clean_price !== "") {
    const p = Number(f.clean_price);
    if (!(p >= 1 && p <= 200)) e.clean_price = "validation.priceRange";
  }
  return e;
}

function toRequest(f: FormState): PriceRequest {
  const isCda = f.instrument_type === "cda";
  const isBond = f.instrument_type === "bond";
  return {
    instrument_type: f.instrument_type,
    issuer_name: f.issuer_name || null,
    currency: f.currency,
    rating: isBond ? (f.rating as PriceRequest["rating"]) : null,
    issuer_type: isCda ? f.issuer_type : null,
    face_value: Number(f.face_value),
    coupon_rate_pct: Number(f.coupon_rate_pct),
    coupon_frequency: f.coupon_frequency,
    day_count_convention: f.day_count_convention,
    business_day_convention: f.business_day_convention,
    issue_date: f.issue_date,
    maturity_date: f.maturity_date,
    settlement_date: f.settlement_date,
    clean_price: f.clean_price === "" ? null : Number(f.clean_price),
  };
}
