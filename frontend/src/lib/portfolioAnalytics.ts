import type { S, Served } from "../types";

export type Analytics = Served<S["AnalyticsResponse"]>;
export type Series = Served<S["SeriesResponse"]>;
export type AnalyticsView = Served<S["AnalyticsView"]>;
export type GroupBy = AnalyticsView["group_by"];
export type Show = AnalyticsView["show"];

export const MAX_MEASURES = 6;
export const GROUPS: { id: GroupBy; label: string }[] = [
  { id: "company_id", label: "Company" },
  { id: "sector", label: "Sector" },
  { id: "country", label: "Country" },
  { id: "portfolio_id", label: "Portfolio" },
  { id: "asset_class", label: "Asset class" },
];
/** `series` is the API's name for the display the page calls `Over time`. */
export const SHOWS: { id: Show; label: string }[] = [
  { id: "table", label: "Table" },
  { id: "bars", label: "Bars" },
  { id: "scatter", label: "Scatter" },
  { id: "series", label: "Over time" },
];

export const groupLabel = (id: GroupBy) => GROUPS.find((g) => g.id === id)!.label;

/** Why the chosen display cannot run on this many measures, or null when it can. */
export function measureProblem(show: Show, count: number): string | null {
  if (show === "scatter" && count !== 2) return "Scatter needs exactly two measures.";
  if (show === "series" && count !== 1) return "Over time needs exactly one measure.";
  return null;
}

const NUMBER = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });
export const formatValue = (v: number | null) => (v === null ? "–" : NUMBER.format(v));

const COMPACT = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
/** Short numbers for axis ends: 809.3K, 120M. */
export const formatCompact = (v: number) => COMPACT.format(v);

type Metric = Analytics["metrics"][number];
export const measureHeader = (m: Metric) => (m.unit ? `${m.name} (${m.unit})` : m.name);

/** `Coverage: <name> <n>%` per measure; `n/a` where the metric reports no covered weight. */
export function coverageLine(metrics: Metric[]): string {
  return "Coverage: " + metrics.map((m) => `${m.name} ${m.covered_weight_pct === null ? "n/a" : `${Math.round(m.covered_weight_pct)}%`}`).join(" · ");
}

const cell = (text: string) => (/[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text);
const raw = (v: number | null) => (v === null ? "" : String(v));
const csv = (rows: string[][]) => rows.map((r) => r.map(cell).join(",")).join("\n") + "\n";

/** The table as CSV: header, then raw numbers (empty for null). */
export function tableCsv(a: Analytics): string {
  return csv([[groupLabel(a.group_by), ...a.metrics.map(measureHeader)], ...a.rows.map((r) => [r.label, ...a.metrics.map((m) => raw(r.values[m.metric_id]))])]);
}

/** The monthly series as CSV: one row per month-end, one column per portfolio name. */
export function seriesCsv(s: Series): string {
  const ids = Object.keys(s.labels);
  return csv([["Month end", ...ids.map((id) => s.labels[id])], ...s.points.map((p) => [p.as_of, ...ids.map((id) => raw(p.values[id]))])]);
}

export const csvName = (asOf: string | undefined) => `portfolio-analytics-${asOf ?? "latest"}.csv`;

export function downloadCsv(text: string, filename: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

/** Rows that have both scatter values, and how many were left out. */
export function scatterPoints(a: Analytics) {
  const [x, y] = a.metrics.map((m) => m.metric_id);
  const points = a.rows.flatMap((r) => (r.values[x] === null || r.values[y] === null ? [] : [{ label: r.label, x: r.values[x] as number, y: r.values[y] as number }]));
  return { points, left: a.rows.length - points.length };
}

/** `rd_lab` as `Rd lab`: the domain id with spaces and a capital. */
const domainHeading = (domain: string) => domain.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());

/** The measures under headings by domain, headings sorted, `null` as Other (last). */
export function metricSections<T extends { domain?: string | null }>(metrics: T[]): [string, T[]][] {
  const sections = new Map<string, T[]>();
  for (const m of metrics) {
    const heading = m.domain ? domainHeading(m.domain) : "Other";
    sections.set(heading, [...(sections.get(heading) ?? []), m]);
  }
  return [...sections].sort(([a], [b]) => (a === "Other" ? 1 : b === "Other" ? -1 : a.localeCompare(b)));
}
