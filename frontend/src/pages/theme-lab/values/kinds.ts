import type { ClassifiedCompany, ValueRow } from "./valuesApi";

type Kind = ClassifiedCompany["kind"];
type DecidedBy = ClassifiedCompany["decided_by"];

/** The six kinds in the order the rules are tried in; `color` is the palette slot of their charts, never amber. */
export const KINDS: { id: Kind; name: string; line: string; color: number; rule: string }[] = [
  { id: "pure_play", name: "Pure play", line: "The theme is most of its business", color: 0, rule: "The share of its revenue from the theme is at least the limit." },
  { id: "growing", name: "Growing", line: "It sells already, and sales, volume or capacity go up", color: 1, rule: "It sells, and the change of its revenue, volume or capacity is at least the limit." },
  { id: "investing", name: "Investing now", line: "It puts money or a new plant into the business", color: 2, rule: "Its share of CapEx is higher than its share of revenue, or it plans new capacity." },
  { id: "market", name: "On the market", line: "It sells, but no growth is stated", color: 3, rule: "It sells: it states revenue from the theme, ongoing sales or a commercial milestone." },
  { id: "early", name: "Early stage", line: "Research, pilot or demonstration, no sales yet", color: 4, rule: "It states a lab, pilot or demonstration milestone, a research or pilot stage, or an R&D programme." },
  { id: "unknown", name: "Not enough values", line: "The report does not say enough", color: 5, rule: "None of the rules above fits." },
];
export const kindOf = (id: Kind) => KINDS.find((k) => k.id === id)!;

export const DECIDED_BY: Record<DecidedBy, string> = {
  revenue: "Revenue", volume: "Volume", capacity: "Capacity", capex: "CapEx", stage: "Stage", milestone: "Milestone", programme: "R&D programme", nothing: "Nothing stated",
};

/** The columns of "Values by company": the field of the company, its name, and the unit of its number. */
export const COLUMNS = [
  { id: "revenue_share", name: "Revenue share", unit: "%" },
  { id: "revenue_change", name: "Revenue change", unit: "%" },
  { id: "volume_change", name: "Volume change", unit: "%" },
  { id: "capex_share", name: "CapEx share", unit: "%" },
  { id: "capacity_change", name: "Capacity change", unit: "%" },
  { id: "milestone", name: "Milestone", unit: "" },
] as const;
export type ColumnId = (typeof COLUMNS)[number]["id"];

const MILESTONES: Record<string, string> = { lab: "Lab", pilot: "Pilot", demonstration: "Demonstration", first_commercial: "First commercial", series_production: "Series production" };
export const milestoneText = (m: string | null | undefined) => (m ? MILESTONES[m] ?? m.replaceAll("_", " ") : null);

/** A number as the page shows it: whole where it is whole, else one decimal; a change has its sign. */
export function numberText(v: number, signed = false): string {
  const text = (Math.abs(v) >= 100 || Number.isInteger(v) ? Math.round(v) : Math.round(v * 10) / 10).toLocaleString("en-US");
  return signed && v > 0 ? `+${text}` : text.replace("-", "−");
}
export const percentText = (v: number | null | undefined, signed = false) => (v === null || v === undefined ? null : `${numberText(v, signed)} %`);

/** What a cell of the Values table says for a value that is stated. */
export function valueText(row: Pick<ValueRow, "value" | "text" | "unit">): string | null {
  const { value, text, unit } = row;
  if (value === null || value === undefined) return null;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return `${numberText(value)}${unit ? (unit === "%" ? " %" : ` ${unit}`) : ""}`;
  return text && !unit ? text : `${value}${unit ? ` ${unit}` : ""}`;
}
