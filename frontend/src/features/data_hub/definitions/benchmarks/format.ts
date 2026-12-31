import type { components } from "../../../../api/schema.gen";
import { GAP } from "../../../../lib/gap.ts";

type S = components["schemas"];
export type Row = S["ComparisonRow"];
export type ErrorClass = NonNullable<Row["class"]>;
export type Stage = NonNullable<Row["stage"]>;

export const benchmarkHref = (id?: string, step?: number | string) =>
  `#/transition/benchmarks${id ? `/${encodeURIComponent(id)}${step ? `/${step}` : ""}` : ""}`;

export const STEPS = ["Source", "Schema", "Run", "Compare"] as const;

/** `1`..`4` from the address, or null for anything else (the page then replaces the address with step 1). */
export const stepOf = (param: string | undefined): number | null => {
  const n = Number(param);
  return param && Number.isInteger(n) && n >= 1 && n <= STEPS.length ? n : null;
};

export const pct = (x: number | null | undefined): string => (x == null ? "–" : `${Math.round(x * 100)} %`);
export const interval = (low: number | null, high: number | null): string =>
  low == null || high == null ? "–" : `${Math.round(low * 100)}–${Math.round(high * 100)} %`;
export const passText = (pass: boolean | null): string => (pass == null ? "–" : pass ? "Yes" : "No");

export const FILTERS = [
  ["Differences", ["different", "arp_only", "provider_only", "no_result"]],
  ["Equal", ["equal"]],
  ["Both empty", ["both_empty"]],
  ["All", null],
] as const;
export type FilterName = (typeof FILTERS)[number][0];
export const filterRows = (rows: Row[], name: FilterName): Row[] => {
  const kinds = FILTERS.find(([n]) => n === name)?.[1];
  return kinds ? rows.filter((r) => kinds.includes(r.outcome as never)) : rows;
};

const REASON: Record<string, string> = {
  no_documents: " (no document)",
  documents_held: " (documents held)",
  field_held: " (value held)",
  no_result_row: " (company not extracted)",
};

const num = (v: unknown): string => (typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 6 }) : String(v));
const withUnit = (v: unknown, unit?: string | null): string => (unit ? `${num(v)} ${unit}` : num(v));

export const providerText = (r: Row): string => (r.provider_value == null ? "–" : withUnit(r.provider_value, r.provider_unit));

/** The ARP cell: the value with its unit, `not found`, `not applicable`, or `no result` with the reason (never shown as not found). */
export function arpText(r: Row): string {
  const a = r.arp;
  if (!a) return `no result${REASON[r.arp_reason ?? ""] ?? ""}`;
  if (a.value_state === "not_found") return "not found";
  if (a.value_state === "not_applicable") return "not applicable";
  return withUnit(a.value, a.unit);
}

export const sourceText = (r: Row): string | null => {
  const { page, quote } = r.arp ?? {};
  if (page == null && !quote) return null;
  return `${page == null ? "" : `p. ${page}`}${page != null && quote ? ": " : ""}${quote ? `"${quote}"` : ""}`;
};

export const reviewHref = (runId: string, itemKey: string) => `#/argus/review/${encodeURIComponent(runId)}/${encodeURIComponent(itemKey)}`;

export const CLASSES: [ErrorClass, string][] = [["arp_wrong", "ARP wrong"], ["provider_wrong", "Provider wrong"], ["definition", "Definition"], ["period_scope", "Period or scope"]];
export const STAGES: [Stage, string][] = [["document", "Document"], ["parsing", "Parsing"], ["ranking", "Ranking"], ["extraction", "Extraction"], ["verification", "Verification"]];

export const runLabel = (r: S["RunEntry"], schemaName: string): string =>
  `${r.reporting_year ?? "–"}${GAP}${schemaName} v${r.schema_version ?? "?"}${GAP}${r.profile ?? "default"}`;
