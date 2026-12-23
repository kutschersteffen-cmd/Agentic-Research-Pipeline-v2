import type { Bond, Project, ProjectMatrix } from "../../../../types";
import { eurText } from "../../../../lib/askPortfolio";

// What the approved values of `Green bond report` say. A project's own copy of the schema gives every field a new id; the id it had in
// the preset (`source_field_id`) tells which one it is.

export type Cell = ProjectMatrix["cells"][number];
/** The uses of the proceeds, in the order of the preset. */
export const USES = [
  ["gb_use_renewable_energy", "Renewable energy"], ["gb_use_power_grids", "Power grids"], ["gb_use_green_buildings", "Green buildings"],
  ["gb_use_clean_transport", "Clean transport"], ["gb_use_other", "Other"],
] as const;

const CURRENCY: Record<string, string> = { "€": "eur ", "£": "gbp " }; // a bare $ or ¥ can be several currencies
const SCALE: Record<string, number> = { k: 1e3, thousand: 1e3, thousands: 1e3, m: 1e6, mn: 1e6, mm: 1e6, mio: 1e6, million: 1e6, millions: 1e6, bn: 1e9, billion: 1e9, billions: 1e9 };
const number = (cell: Cell | undefined) => (typeof cell?.value === "number" ? cell.value : null);

/** An amount in its full size, for example 100 `EUR million`; null when the unit does not say its currency. */
export function money(cell: Cell | undefined): { currency: string; amount: number } | null {
  const value = number(cell);
  if (value === null || !cell?.unit) return null;
  const words = cell.unit.toLowerCase().replace(/[€£]/g, (s) => CURRENCY[s]).replace(/\b([a-z]{3})(mn|bn|m|k)\b/, "$1 $2").replace(/\./g, "").split(/\s+/).filter(Boolean);
  const scales = words.filter((w) => w in SCALE);
  const [currency, ...others] = words.filter((w) => !(w in SCALE));
  if (!currency || !/^[a-z]{3}$/.test(currency) || others.length > 0 || scales.length > 1) return null;
  return { currency: currency.toUpperCase(), amount: value * (scales.length ? SCALE[scales[0]] : 1) };
}

const TONNES: [RegExp, number][] = [[/^(t|tons|tonnes)$/, 1], [/^(kt|thousandt|thousandtons|thousandtonnes|kilotonnes)$/, 1e3], [/^(milliont|milliontons|milliontonnes|megatonnes)$/, 1e6], [/^kg$/, 1e-3]];
/** Emissions in tonnes; null when the unit cannot be read with certainty (`MT` may be metric or mega). */
export function tonnes(cell: Cell | undefined): number | null {
  const value = number(cell);
  if (value === null || !cell?.unit) return null;
  const mass = cell.unit.replace(/₂/g, "2").replace(/\s*(\/|per)\s*(year|yr|a)$|\s*p\.?\s?a\.?$/i, "").replace(/(of\s+)?co2[\s-]*(eq?|equivalents?)?$/i, "").replace(/\bmetric\b/i, "").replace(/[\s-]/g, "");
  const factor = mass === "Mt" ? 1e6 : mass === "MT" || mass === "mt" ? null : TONNES.find(([unit]) => unit.test(mass.toLowerCase()))?.[1];
  return factor ? value * factor : null;
}

/** `part` as a share of `whole`; null while one is missing or they are not in one currency. */
function shareOf(part: Cell | undefined, whole: Cell | undefined): number | null {
  const [a, b] = [money(part), money(whole)];
  if (a && b) return a.currency === b.currency && b.amount > 0 ? a.amount / b.amount : null;
  const [x, y] = [number(part), number(whole)];
  return x !== null && y !== null && y > 0 && part?.unit === whole?.unit ? x / y : null;
}

export interface Use { id: string; label: string; share: number; cell: Cell }
/** What the newest report of a company with approved values says. */
export interface Report {
  year: number;
  values: Record<string, Cell>;
  /** Allocated proceeds by use, as shares of the allocated amount; uses without a share are left out. */
  uses: Use[];
  mainUse: Use | null;
  /** Allocated amount as a share of the issue size. */
  allocated: number | null;
  /** Tonnes of avoided CO₂ per EUR 1 million of issue size. */
  avoidedPerMillion: number | null;
}

const COUNTED = ["approved", "calculated"];

function report(year: number, values: Record<string, Cell>): Report {
  const allocated = values.gb_allocated_amount;
  const uses = USES.flatMap(([id, label]) => {
    const share = shareOf(values[id], allocated);
    return share ? [{ id, label, share, cell: values[id] }] : [];
  });
  const [avoided, size] = [tonnes(values.gb_avoided_co2), money(values.gb_issue_size)];
  return {
    year, values, uses, mainUse: uses.reduce<Use | null>((most, u) => (!most || u.share > most.share ? u : most), null),
    allocated: shareOf(allocated, values.gb_issue_size),
    avoidedPerMillion: avoided !== null && size?.currency === "EUR" && size.amount > 0 ? avoided / (size.amount / 1e6) : null,
  };
}

export interface Reports {
  byCompany: Map<string, Report>;
  open: Map<string, Cell[]>;
  /** The newest year a run has read, whatever became of its values. */
  readUpTo: Map<string, number>;
}

/** Per company its report, and the values that still wait for a person. The report is the newest year with an approved allocated amount, so that
 * one still in review does not hide the one before; only without such a year it is the newest with any approved value. */
export function reportsOf(matrix: ProjectMatrix, preset: Map<string, string>): Reports {
  const years = new Map<string, Map<number, Record<string, Cell>>>();
  const open: Reports["open"] = new Map();
  const readUpTo: Reports["readUpTo"] = new Map();
  for (const cell of matrix.cells) {
    const id = preset.get(cell.field_id);
    if (!id) continue;
    readUpTo.set(cell.company_id, Math.max(cell.year, readUpTo.get(cell.company_id) ?? cell.year));
    if (cell.status === "needs_you") open.set(cell.company_id, [...(open.get(cell.company_id) ?? []), cell]);
    if (!COUNTED.includes(cell.status) || cell.value === null) continue;
    const ofCompany = years.get(cell.company_id) ?? new Map<number, Record<string, Cell>>();
    ofCompany.set(cell.year, { ...ofCompany.get(cell.year), [id]: cell });
    years.set(cell.company_id, ofCompany);
  }
  const byCompany = new Map([...years].map(([company, byYear]) => {
    const allocated = [...byYear.keys()].filter((y) => byYear.get(y)!.gb_allocated_amount);
    const year = Math.max(...(allocated.length ? allocated : byYear.keys()));
    return [company, report(year, byYear.get(year)!)] as const;
  }));
  return { byCompany, open, readUpTo };
}

/** Preset id of each field that came from it, by the field's id in the project. */
export const presetFields = (matrix: ProjectMatrix) =>
  new Map(matrix.fields.flatMap((f) => (f.source_field_id?.startsWith("gb_") ? [[f.field_id, f.source_field_id] as const] : [])));

/** A bond with what its issuer's report says. */
export interface Followed {
  bond: Bond; report: Report | null; open: number; accepted: boolean;
  /** The newest year a run has read of the issuer; null before the first. */
  readUpTo: number | null;
}

export const follow = (project: Project, bonds: Bond[], reports: Reports): Followed[] => bonds.map((bond) => ({
  bond, report: (bond.company_id && reports.byCompany.get(bond.company_id)) || null, open: (bond.company_id && reports.open.get(bond.company_id)?.length) || 0,
  readUpTo: (bond.company_id && reports.readUpTo.get(bond.company_id)) || null,
  accepted: bond.fiscal_year !== null && project.setup.reports_accepted[bond.security_id] === bond.fiscal_year && !bond.report_in,
}));

/** Where a bond stands, in a word or two; `need`: a person must act. */
export function statusOf({ bond, report: read, open, accepted, readUpTo }: Followed): { text: string; need: boolean } {
  if (!bond.company_id) return { text: "Issuer not in the register", need: false };
  if (bond.report_overdue) return { text: "Report missing", need: true };
  if (open > 0) return { text: `Needs you: ${open}`, need: true };
  if (accepted) return { text: `Accepted without a report for ${bond.fiscal_year}`, need: false };
  if (readUpTo === null) return { text: bond.last_report ? "Report not read yet" : "No report yet", need: false };
  if (bond.report_in && bond.fiscal_year !== null && readUpTo < bond.fiscal_year) return { text: "New report not read yet", need: false };
  return { text: read ? "Approved" : "No approved value", need: false };
}

export interface PortfolioRow {
  id: string; name: string; bonds: number; held: number | null;
  /** Of the amount held, the share in bonds whose issuer's report was read. */
  withReport: number | null;
  allocated: number | null; avoidedPerMillion: number | null;
}

/** The bonds by portfolio; a mean is weighted with the amount held and counts only the bonds that have the figure. */
export function byPortfolio(rows: Followed[]): PortfolioRow[] {
  const portfolios = new Map<string, { name: string; held: { eur: number | null; report: Report | null }[] }>();
  for (const { bond, report: read } of rows) {
    for (const p of bond.portfolios) {
      const entry = portfolios.get(p.id) ?? { name: p.name, held: [] };
      entry.held.push({ eur: p.held_eur, report: read });
      portfolios.set(p.id, entry);
    }
  }
  return [...portfolios].map(([id, { name, held }]) => {
    const total = held.some((h) => h.eur === null) ? null : held.reduce((sum, h) => sum + h.eur!, 0);
    const mean = (figure: (r: Report) => number | null) => {
      const counted = held.flatMap((h) => { const value = h.report && figure(h.report); return h.eur && value != null ? [[h.eur, value]] : []; });
      const weight = counted.reduce((sum, [eur]) => sum + eur, 0);
      return weight > 0 ? counted.reduce((sum, [eur, value]) => sum + eur * value, 0) / weight : null;
    };
    const read = held.reduce((sum, h) => sum + (h.report ? h.eur ?? 0 : 0), 0);
    return { id, name, bonds: held.length, held: total, withReport: total ? read / total : null, allocated: mean((r) => r.allocated), avoidedPerMillion: mean((r) => r.avoidedPerMillion) };
  }).sort((a, b) => a.name.localeCompare(b.name));
}

export const percent = (share: number | null) => (share === null ? "–" : `${(100 * share).toLocaleString("en-US", { maximumFractionDigits: 1 })} %`);
export const heldText = (eur: number | null) => (eur === null ? "–" : eurText(eur, eur >= 1e5 ? "millions" : "units"));
export const tonnesText = (t: number | null) => (t === null ? "–" : `${t.toLocaleString("en-US", { maximumFractionDigits: 1 })} t`);
