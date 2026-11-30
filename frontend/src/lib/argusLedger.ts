import { toCsv } from "./board";
import type { Ledger } from "../types";

// The Argus company ledger (#/argus/ledger/<company>): one company's approved values by year.

export const ledgerHref = (companyId: string) => `#/argus/ledger/${encodeURIComponent(companyId)}`;

/** The year columns, oldest first. */
export const ledgerYears = (l: Ledger): string[] => [...new Set(l.rows.flatMap((r) => Object.keys(r.values)))].sort();

/** A value as the table shows it: thousands separated, but a year-like whole number (a coal exit year) as it is. */
export function cellText(v: Ledger["rows"][number]["values"][string] | undefined): string {
  if (v === null || v === undefined) return "open";
  if (typeof v !== "number") return String(v);
  return Number.isInteger(v) && v >= 1900 && v <= 2100 ? String(v) : v.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

/** `field,2023,2024,2025,change,last_run`, one line per field; a year with no value is empty. */
export function ledgerCsv(l: Ledger): string {
  const years = ledgerYears(l);
  return toCsv(["field", ...years, "change", "last_run"], l.rows.map((r) => [r.field, ...years.map((y) => { const v = r.values[y]; return v === null || v === undefined ? null : typeof v === "number" ? v : String(v); }), r.change, r.last_run]));
}
