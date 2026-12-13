import type { RunWalkthrough } from "../types";

type Cell = RunWalkthrough["cells"][number];
export type CellStatus = Cell["status"];

/** The filters of the whole-run view; "" = not set. They live in the hash query. */
export interface RunFilters { company: string; field: string; status: string; min_cost: string }
export const NO_FILTERS: RunFilters = { company: "", field: "", status: "", min_cost: "" };

export const STATUS_WORD: Record<CellStatus, string> = { needs_you: "Needs you", accepted: "Accepted", rejected: "Rejected", not_found: "Not found" };
/** The status a table cell shows when it holds several periods: the first present, in this order. */
const SHOWN_FIRST: CellStatus[] = ["needs_you", "rejected", "not_found", "accepted"];

export const filtersFromSearch = (search: string): RunFilters => {
  const q = new URLSearchParams(search);
  return { company: q.get("company") ?? "", field: q.get("field") ?? "", status: q.get("status") ?? "", min_cost: q.get("min_cost") ?? "" };
};

/** `?company=..&status=..` with the empty ones left out; "" when none is set. */
export const searchOf = (f: RunFilters): string => {
  const q = new URLSearchParams(Object.entries(f).filter(([, v]) => v !== ""));
  return q.size ? `?${q}` : "";
};

export const worstStatus = (cells: Cell[]): CellStatus => SHOWN_FIRST.find((s) => cells.some((c) => c.status === s)) ?? "accepted";

/** "$0.0123" (4 decimals) of the first cost that is known, "—" when none is; " shared call" when a period's call was shared. */
export function costOf(cells: Cell[]): string {
  const cost = cells.find((c) => c.cost_usd != null)?.cost_usd;
  const shared = cells.some((c) => c.grouped) ? " shared call" : "";
  return `${cost == null ? "—" : `$${cost.toFixed(4)}`}${shared}`;
}

/** One period: "Needs you"; several: "2024: Accepted · 2025: Needs you", in period order. */
export function statusOf(cells: Cell[]): string {
  if (cells.length === 1) return STATUS_WORD[cells[0].status];
  return [...cells].sort((a, b) => (a.period_end ?? "").localeCompare(b.period_end ?? ""))
    .map((c) => `${c.period_end?.slice(0, 4) ?? "—"}: ${STATUS_WORD[c.status]}`).join(" · ");
}

/** "Showing 12 of 60 values", or the cut-off line when the answer was capped. */
export const showingLine = (w: Pick<RunWalkthrough, "cells" | "values" | "truncated" | "matching">): string =>
  w.truncated ? `Showing the first 2,000 of ${w.matching.toLocaleString("en-US")} matching values. Narrow the filters.` : `Showing ${w.cells.length} of ${w.values} values`;
