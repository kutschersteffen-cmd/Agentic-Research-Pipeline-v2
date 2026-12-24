import type { CheckResult, ExtractedField } from "../types";

/** A number, or text that reads as one ("1,596"); true, false and words like "cash_flow" are not. */
export const isNumeric = (v: unknown): boolean =>
  typeof v === "number" ? Number.isFinite(v) : typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v.replace(/,/g, "")));

/** A raw value as text: true and false as Yes and No, a structured one (a theme verdict like {verdict, exposure_estimate}) as "key: value" pairs, not "[object Object]". */
export const valueText = (v: unknown): string =>
  v !== null && typeof v === "object"
    ? Array.isArray(v) ? v.map(valueText).join(", ") : Object.entries(v).map(([k, x]) => `${k.replace(/_/g, " ")}: ${valueText(x)}`).join(" · ")
    : typeof v === "boolean" ? (v ? "Yes" : "No") : String(v);

/** A value that is missing while excluded keywords left passages out: not the same as "not disclosed". */
export const EXCLUDED_LABEL: Partial<Record<string, string>> = {
  all_excluded: "not read: excluded keywords", some_excluded: "not found: some passages excluded",
};

/** A number with its thousands separated and every digit it has; a year (a whole number from 1900 to 2100 without a unit) and an identifier with leading zeros stay as they are. */
const grouped = (v: string, unit: string | null | undefined): string =>
  (!unit || /year/i.test(unit)) && /^(19\d\d|20\d\d|2100)$/.test(v) ? v : v.replace(/^-?(?!0\d)\d+(?=\.|$)/, (whole) => whole.replace(/\B(?=(\d{3})+$)/g, ","));

/** What a field's value reads as: the state wins over the raw value; legacy fields have no state. */
export function valueLabel(f: Pick<ExtractedField, "value" | "value_state" | "unit" | "not_found_reason">): string {
  const text = isNumeric(f.value) ? grouped(valueText(f.value), f.unit) : valueText(f.value);
  // Only a number takes the unit: the extractor may leave "%" on a yes/no answer or "USD million" on a category.
  const withUnit = (v: string) => (f.unit && isNumeric(f.value) ? `${v} ${f.unit}` : v);
  switch (f.value_state) {
    case "not_found": return EXCLUDED_LABEL[f.not_found_reason ?? ""] ?? "not disclosed";
    case "not_applicable": return "not applicable";
    case "zero": return f.unit ? `0 ${f.unit}` : "0";
    case "found": return withUnit(text);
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
