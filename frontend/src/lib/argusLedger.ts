/** A value as the table shows it: thousands separated, but a year-like whole number (a coal exit year) as it is. */
export function cellText(v: string | number | boolean | null | undefined): string {
  if (v === null || v === undefined) return "open";
  if (typeof v !== "number") return String(v);
  return Number.isInteger(v) && v >= 1900 && v <= 2100 ? String(v) : v.toLocaleString("en-US", { maximumFractionDigits: 2 });
}
