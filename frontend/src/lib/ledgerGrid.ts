import type { LedgerGrid } from "../types";

// The ledger grid (#/argus/ledger): one year of extracted values for many companies, a status dot per value.

export type GridCell = LedgerGrid["cells"][number];
type Status = GridCell["status"];

export const STATUS_LABEL: Record<Status, string> = { approved: "Approved", needs_you: "Needs you", calculated: "Calculated", not_disclosed: "Not disclosed", unreviewed: "Unreviewed" };
export const STATUS_ORDER: Status[] = ["approved", "needs_you", "calculated", "not_disclosed", "unreviewed"];

/** A value as stored, a space and its unit; `not disclosed` and `not found` where there is no value to show. */
export function cellText(c: GridCell): string {
  if (c.status === "not_disclosed") return "not disclosed";
  if (c.value === null) return c.status === "unreviewed" ? "not found (unreviewed)" : "not found";
  return c.unit ? `${c.value} ${c.unit}` : String(c.value);
}

export const cellKey = (companyId: string, fieldId: string) => `${companyId.toLowerCase()}\u0000${fieldId}`;

/** The year's cells by company and field. */
export const cellIndex = (g: LedgerGrid): Map<string, GridCell> => new Map(g.cells.map((c) => [cellKey(c.company_id, c.field_id), c]));

export const reviewHref = (c: GridCell) => `#/argus/review/${encodeURIComponent(c.run_id)}/${encodeURIComponent(c.item_key)}`;
export const runHref = (c: GridCell) => `#/argus/inspector/${encodeURIComponent(c.run_id)}`;
