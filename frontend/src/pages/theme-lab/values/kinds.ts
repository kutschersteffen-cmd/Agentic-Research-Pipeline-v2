import type { ClassifiedCompany, ValueField, ValueRow } from "./valuesApi";
import { valueWord } from "./valuesLogic";

type Kind = ClassifiedCompany["kind"];
type DecidedBy = ClassifiedCompany["decided_by"];

/** The six kinds in the order the rules are tried in; `color` needs the palette variables of the page (`paletteStyle`). Slot 4 is left out: it is close to the amber that means a person must act. */
export const KINDS: { id: Kind; name: string; line: string; color: string; rule: string }[] = [
  { id: "pure_play", name: "Pure play", line: "The theme is most of its business", color: "var(--c0)", rule: "The share of its revenue from the theme is at least the limit." },
  { id: "growing", name: "Growing", line: "It sells already, and sales, volume or capacity go up", color: "var(--c2)", rule: "It sells, and the change of its revenue, volume or capacity is at least the limit." },
  { id: "investing", name: "Investing now", line: "It puts money or a new plant into the business", color: "var(--c3)", rule: "Its share of CapEx is higher than its share of revenue, or it plans new capacity." },
  { id: "market", name: "On the market", line: "It sells, but no growth is stated", color: "var(--c1)", rule: "It sells: it states revenue from the theme, ongoing sales or a commercial milestone." },
  { id: "early", name: "Early stage", line: "Research, pilot or demonstration, no sales yet", color: "color-mix(in oklab, var(--c0) 45%, var(--arp-ink))", rule: "It states a lab, pilot or demonstration milestone, a research or pilot stage, or an R&D programme." },
  { id: "unknown", name: "Not enough values", line: "The report does not say enough", color: "var(--c5)", rule: "None of the rules above fits." },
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

/** A number as the page shows it: whole where it is whole, else one decimal, below 1 two digits, so that a small one is not 0; a change has its sign. */
export function numberText(v: number, signed = false): string {
  const text = (Math.abs(v) >= 100 || Number.isInteger(v) ? Math.round(v) : Math.abs(v) < 1 ? Number(v.toPrecision(2)) : Math.round(v * 10) / 10).toLocaleString("en-US");
  return signed && v > 0 ? `+${text}` : text.replace("-", "−");
}
export const percentText = (v: number | null | undefined, signed = false) => (v === null || v === undefined ? null : `${numberText(v, signed)} %`);

/** What a cell of the Values table says for a value that is stated: the value that counts, not rounded, with the unit of the row or of its field.
 * A number without any unit is shown as the report prints it ("500 MW"), but not after a correction: then `text` still is the old one. */
export function valueText(row: Pick<ValueRow, "value" | "text" | "unit" | "decision">, field?: Pick<ValueField, "type" | "unit">): string | null {
  const corrected = row.decision?.state === "corrected", value = corrected ? row.decision!.value : row.value, unit = row.unit ?? field?.unit;
  if (typeof value === "number" && !unit && !corrected && row.text) return row.text;
  return valueWord(field?.type === "enum" && typeof value === "string" ? value.replaceAll("_", " ") : value, unit) || null;
}

/** The name of a value without its activity in front, which the page names already: "Electrolysers: installed capacity" is "Installed capacity". */
export function shortName(field: Pick<ValueField, "name" | "activity">): string {
  const start = `${field.activity}: `;
  if (!field.activity || !field.name.startsWith(start)) return field.name;
  const rest = field.name.slice(start.length);
  return rest.charAt(0).toUpperCase() + rest.slice(1);
}
