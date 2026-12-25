import type { S } from "../../../types";

/** The NACE sections the sector filter offers: the letter is sent as `nace`, the label is shown. */
export const NACE_SECTIONS: { value: string; label: string }[] = [
  ["A", "Agriculture, forestry and fishing"], ["B", "Mining and quarrying"], ["C", "Manufacturing"],
  ["D", "Electricity, gas, steam and air conditioning supply"], ["E", "Water supply, sewerage, waste management and remediation"],
  ["F", "Construction"], ["G", "Wholesale and retail trade"], ["H", "Transportation and storage"],
  ["I", "Accommodation and food service activities"], ["J", "Information and communication"], ["K", "Financial and insurance activities"],
  ["L", "Real estate activities"], ["M", "Professional, scientific and technical activities"], ["N", "Administrative and support service activities"],
  ["O", "Public administration and defence"], ["P", "Education"], ["Q", "Human health and social work activities"],
  ["R", "Arts, entertainment and recreation"], ["S", "Other service activities"], ["T", "Activities of households as employers"],
  ["U", "Activities of extraterritorial organisations"],
].map(([value, label]) => ({ value, label }));

export type Scope = "coverage" | "held" | "all";
export const GROUP_NAME = "My coverage";

/** A row of the Companies table, whichever source it comes from; a column the source lacks is null. */
export interface CompanyRow {
  id: string;
  name: string;
  ticker: string | null;
  sector: string | null;
  country: string | null;
  revenue: S["Money"] | null;
  capexPct: number | null;
  rndPct: number | null;
}

export const fromList = (r: S["CompanyListRow"]): CompanyRow =>
  ({ id: r.id, name: r.name, ticker: r.ticker, sector: r.sector, country: r.country, revenue: r.revenue ?? null, capexPct: r.capex_pct ?? null, rndPct: r.rnd_pct ?? null });

export const fromHead = (h: S["LedgerHead"]): CompanyRow =>
  ({ id: h.id, name: h.name, ticker: h.ticker, sector: h.sector, country: h.country, revenue: h.revenue ?? null, capexPct: h.capex_pct ?? null, rndPct: h.rnd_pct ?? null });

export const fromIssuer = (i: S["Issuer"]): CompanyRow =>
  ({ id: i.company_id, name: i.issuer_name, ticker: null, sector: i.sector, country: i.region, revenue: null, capexPct: null, rndPct: null });

/** The sector filter on a row whose sector is free text: the section's label or its letter. */
const inSection = (sector: string | null, nace: string): boolean => {
  const label = NACE_SECTIONS.find((s) => s.value === nace)?.label.toLowerCase();
  const text = (sector ?? "").toLowerCase();
  return !!text && (text === nace.toLowerCase() || (!!label && (text.includes(label) || label.includes(text))));
};

/** Search (name or ticker), sector and country over rows that are all loaded (My coverage, Held, a saved group). */
export function filterRows(rows: CompanyRow[], f: { q: string; country: string | null; nace: string | null }): CompanyRow[] {
  const q = f.q.trim().toLowerCase();
  return rows.filter((r) =>
    (!q || r.name.toLowerCase().includes(q) || (r.ticker ?? "").toLowerCase().includes(q)) &&
    (!f.country || r.country === f.country) && (!f.nace || inSection(r.sector, f.nace)));
}

export type Sort = { by: "name" | "sector" | "country"; desc: boolean } | null;

const compare = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

/** The rows as the server sorts its list: capital and small letters count the same, rows without a value come last either way, ties go by name. */
export function sortRows(rows: CompanyRow[], sort: Sort): CompanyRow[] {
  if (!sort) return rows;
  const text = (r: CompanyRow) => r[sort.by]?.toLowerCase() ?? "";
  return [...rows].sort((a, b) =>
    Number(!text(a)) - Number(!text(b)) || (sort.desc ? -1 : 1) * compare(text(a), text(b)) || compare(a.name.toLowerCase(), b.name.toLowerCase()) || compare(a.id, b.id));
}

/** Rows by sector for the list pane, sectors in alphabetical order, companies by name; no sector sorts last as "Unclassified". */
export function bySector(rows: CompanyRow[]): [string, CompanyRow[]][] {
  const groups = new Map<string, CompanyRow[]>();
  for (const r of rows) groups.set(r.sector || "Unclassified", [...(groups.get(r.sector || "Unclassified") ?? []), r]);
  return [...groups].sort(([a], [b]) => (a === "Unclassified" ? 1 : b === "Unclassified" ? -1 : a.localeCompare(b)))
    .map(([sector, list]) => [sector, [...list].sort((a, b) => a.name.localeCompare(b.name))]);
}
