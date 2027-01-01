import type { CheckResult, ExtractedField } from "../types";
import { GAP } from "./gap.ts";

/** A number, or text that reads as one ("1,596"); true, false and words like "cash_flow" are not. */
export const isNumeric = (v: unknown): boolean =>
  typeof v === "number" ? Number.isFinite(v) : typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v.replace(/,/g, "")));

/** A raw value as text: true and false as Yes and No, a structured one (a theme verdict like {verdict, exposure_estimate}) as "key: value" pairs, not "[object Object]". */
export const valueText = (v: unknown): string =>
  v !== null && typeof v === "object"
    ? Array.isArray(v) ? v.map(valueText).join(", ") : Object.entries(v).map(([k, x]) => `${k.replace(/_/g, " ")}: ${valueText(x)}`).join(GAP)
    : typeof v === "boolean" ? (v ? "Yes" : "No") : String(v);

/** A value that is missing while excluded keywords left passages out: not the same as "not disclosed". */
export const EXCLUDED_LABEL: Partial<Record<string, string>> = {
  all_excluded: "not read: excluded keywords", some_excluded: "not found: some passages excluded",
};

/** A number with its thousands separated and every digit it has; a year (a whole number from 1900 to 2100 without a unit) and an identifier with leading zeros stay as they are. */
const grouped = (v: string, unit: string | null | undefined): string =>
  (!unit || /year/i.test(unit)) && /^(19\d\d|20\d\d|2100)$/.test(v) ? v : v.replace(/^-?(?!0\d)\d+(?=\.|$)/, (whole) => whole.replace(/\B(?=(\d{3})+$)/g, ","));

const CURRENCIES: Record<string, string> = { "€": "EUR", eur: "EUR", euro: "EUR", us$: "USD", usd: "USD", "£": "GBP", gbp: "GBP", chf: "CHF", cad: "CAD", aud: "AUD", sek: "SEK", nok: "NOK", dkk: "DKK" };
/** How many millions one of each scale is. */
const MILLIONS: Record<string, number> = { thousand: 0.001, thousands: 0.001, k: 0.001, m: 1, mn: 1, mio: 1, million: 1, millions: 1, bn: 1000, billion: 1000, billions: 1000 };
const AMOUNT_UNIT = (() => {
  const either = (words: object) => Object.keys(words).map((w) => w.replace("$", "\\$")).join("|");
  const [currency, scale] = [either(CURRENCIES), either(MILLIONS)];
  return new RegExp(`^(?:in )?(?:(${currency}|\\$) ?(?:in )?(${scale})|(${scale}) (${currency}|\\$)|(${scale}))$`); // currency then scale, scale then currency, or a scale alone
})();

/** An amount in millions of its currency, so that one column has one unit whatever each report writes: `8.5 € billion` as `8,500 EUR m`
 * (DESIGN.md, amounts). Null for a unit that names no currency and scale. A bare "$" or no currency in the unit takes `currency`, which the server
 * knows from the report or the company's country (`"$"` where it does not: it can be USD, CAD or AUD); without it they name none. Null also for an
 * amount too small to read in millions. The server's `arp/core/amounts.py` does the same. */
function amountText(value: unknown, unit: string | null | undefined, currency?: string | null): string | null {
  const m = AMOUNT_UNIT.exec(unit?.trim().toLowerCase() ?? "");
  if (!m || !isNumeric(value)) return null;
  const word = m[1] ?? m[4];
  const label = word && word !== "$" ? CURRENCIES[word] : currency;
  if (!label) return null;
  const millions = Number(String(value).replace(/,/g, "")) * MILLIONS[m[2] ?? m[3] ?? m[5]];
  if (millions !== 0 && Math.abs(millions) < 0.1) return null;
  return `${grouped(String(Number(millions.toPrecision(12))), "m")} ${label} m`;
}

/** `currency`: the one the server found for a value of the review (`ReviewItem.currency`). */
type Amount = Pick<ExtractedField, "value" | "unit"> & Partial<Pick<ExtractedField, "canonical_unit" | "scale_applied" | "fx_rate">> & { currency?: string | null };
/** `amountText`, also for a unit that names a scale but no currency ("In millions", "$ million") where the backend read the currency from the report. */
const fieldAmount = (f: Amount): string | null => {
  const scale = f.fx_rate == null ? (f.scale_applied ?? 1) : 1;
  return amountText(f.value, f.unit, f.currency) ?? (scale === 1 || !isNumeric(f.value) ? null : amountText((Number(String(f.value).replace(/,/g, "")) * scale) / 1e6, `${f.canonical_unit} million`));
};

/** A stored code as words: `cash_flow` as `Cash flow`, `eu_taxonomy` as `EU taxonomy`. */
export const codeText = (v: string): string =>
  /^[a-z0-9]+(_[a-z0-9]+)+$/.test(v) ? v.replace(/_/g, " ").replace(/\b(eu|us|esg)\b/g, (w) => w.toUpperCase()).replace(/^./, (c) => c.toUpperCase()) : v;

/** The value after unit and scale were worked in, in full: `1,596,000,000 EUR`. */
export const normalisedText = (f: Pick<ExtractedField, "canonical_value" | "canonical_unit">): string | null =>
  f.canonical_value == null ? null : `${grouped(String(f.canonical_value), f.canonical_unit)} ${f.canonical_unit ?? ""}`.trim();

/** The scale the report gives an amount in (`millions` for 1,000,000); null where it writes the amount in full. */
export const scaleText = (scale: number | null | undefined): string | null =>
  scale == null || scale === 1 ? null : { 1e3: "thousands", 1e6: "millions", 1e9: "billions" }[scale] ?? grouped(String(scale), "x");

/** The value with the unit as the report writes it, where `valueLabel` shows it in another unit; else null. */
export const writtenAmount = (f: Amount): string | null => (fieldAmount(f) ? `${f.value} ${f.unit}` : null);

/** What a field's value reads as: the state wins over the raw value; legacy fields have no state. */
export function valueLabel(f: Amount & Pick<ExtractedField, "value_state" | "not_found_reason">): string {
  const text = isNumeric(f.value) ? grouped(valueText(f.value), f.unit) : codeText(valueText(f.value));
  // Only a number takes the unit: the extractor may leave "%" on a yes/no answer or "USD million" on a category.
  const withUnit = (v: string) => (f.unit && isNumeric(f.value) ? `${v} ${Number(f.value) === 1 ? f.unit.replace(/^(years|months|weeks|days|quarters)$/i, (u) => u.slice(0, -1)) : f.unit}` : v);
  switch (f.value_state) {
    case "not_found": return EXCLUDED_LABEL[f.not_found_reason ?? ""] ?? "not disclosed";
    case "not_applicable": return "not applicable";
    case "zero": return amountText(0, f.unit, f.currency) ?? (f.unit ? `0 ${f.unit}` : "0");
    case "found": return fieldAmount(f) ?? withUnit(text);
    default: return f.value == null ? "not disclosed" : text;
  }
}

/** Zero iff not a bool and the value reads as the number 0 ("0" is zero, false is not); the backend's _is_zero matches. */
export const isZero = (v: unknown): boolean =>
  typeof v !== "boolean" && v != null && String(v).trim() !== "" && Number(v) === 0;

/** The field as a reviewer's edit leaves it; mirrors the backend rule: state follows the value, canonical, scale and FX no longer apply. */
export const withEditedValue = (f: ExtractedField, edited: string): ExtractedField => ({
  ...f,
  value: edited,
  value_state: isZero(edited) ? "zero" : "found",
  canonical_value: null,
  canonical_unit: null,
  scale_applied: null,
  fx_rate: null,
  fx_rate_ref: null,
});

/** Whose exchange rate converted the value, in words. A rate stored without its reference is older than the ECB table. */
export function fxSource(f: Pick<ExtractedField, "fx_rate" | "fx_rate_ref" | "period_end">): string | null {
  if (f.fx_rate == null && !f.fx_rate_ref) return null;
  const [table, , year] = f.fx_rate_ref?.split(":") ?? [];
  return `${table === "fx_v2" ? "ECB" : "Federal Reserve"} annual average ${year ?? f.period_end?.slice(0, 4) ?? ""}`.trim();
}

/** The route as a badge reads; legacy rows have no route and show nothing. */
export function routeLabel(f: Pick<ExtractedField, "route" | "route_reasons">): string | null {
  switch (f.route) {
    case "auto_accept": return "auto-accepted (system)";
    case "review": return "in review";
    case "hold": return `held: ${(f.route_reasons ?? []).join(", ")}`;
    default: return null;
  }
}

/** Checks that failed at warn or block; info failures and passes do not count. */
export const failedChecks = (f: Pick<ExtractedField, "checks">): CheckResult[] =>
  (f.checks ?? []).filter((c) => c.outcome === "fail" && (c.severity === "warn" || c.severity === "block"));

/** The sentences of the broken rules that only leave a note. The stored detail goes on with what was found. */
export const ruleNotes = (f: Pick<ExtractedField, "checks">): string[] =>
  (f.checks ?? []).filter((c) => c.outcome === "fail" && c.severity === "info" && c.check_id.startsWith("rule.")).map((c) => c.detail.split(" Failed.")[0]);
