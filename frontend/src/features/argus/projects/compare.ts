// How the values of an ESG project compare over years and within a sector (spec argus-project-screens, decision 21). Pure: matrix in, rows out.
import { cellText } from "../../../lib/argusLedger";
import type { ProjectMatrix } from "../../../types";

export type Cell = ProjectMatrix["cells"][number];
export type Company = ProjectMatrix["companies"][number];
export type Field = ProjectMatrix["fields"][number];
type NumberCell = Cell & { value: number };

/** A sector's median says something from this many companies on. */
export const MEDIAN_NEEDS = 3;
export const TOO_FEW = `Needs ${MEDIAN_NEEDS} companies with an approved value`;

const STATUS_LABEL: Record<Cell["status"], string> = {
  approved: "Approved", calculated: "Calculated", not_disclosed: "Not disclosed", needs_you: "Needs you", unreviewed: "Not reviewed",
};
export const statusLabel = (cell: Cell | undefined) => (cell ? STATUS_LABEL[cell.status] : "Not read");

/** The value as text, without its unit. */
export function valueText(cell: { value: Cell["value"]; unit: string | null; status: string } | undefined): string {
  if (!cell) return "–";
  if (cell.status === "not_disclosed") return "not disclosed"; // a miss a person confirmed
  if (typeof cell.value === "boolean") return cell.value ? "Yes" : "No";
  if (typeof cell.value === "string") return cell.value.replace(/_/g, " "); // a choice is stored as its id: eu_taxonomy
  return cellText(cell.value, cell.unit);
}

const isSettled = (cell: Cell | undefined): cell is Cell => cell?.status === "approved" || cell?.status === "calculated";
/** Only a settled number counts in a comparison. */
const counts = (cell: Cell | undefined): cell is NumberCell => isSettled(cell) && typeof cell.value === "number";

export type CellAt = (companyId: string, fieldId: string, year: number) => Cell | undefined;
const lookups = new WeakMap<ProjectMatrix, CellAt>();
/** Finds a cell; built once per matrix, which can hold tens of thousands. */
export function cellLookup(matrix: ProjectMatrix): CellAt {
  const known = lookups.get(matrix);
  if (known) return known;
  const cells = new Map(matrix.cells.map((c) => [`${c.company_id}/${c.field_id}/${c.year}`, c]));
  const at: CellAt = (companyId, fieldId, year) => cells.get(`${companyId}/${fieldId}/${year}`);
  lookups.set(matrix, at);
  return at;
}

/** The years that hold a cell of the field, newest first: a planned value can be years ahead of the reported ones. */
export function yearsOf(matrix: ProjectMatrix, fieldId: string): number[] {
  const own = new Set(matrix.cells.filter((c) => c.field_id === fieldId).map((c) => c.year));
  return matrix.years.filter((y) => own.has(y));
}

/** The year a comparison opens with, of the years that hold the field: the asked one, else the matrix's own year, in which most companies
 * have reported, or the last before it. One company's early report or a target for 2030 does not move everyone there. */
export function yearShown(matrix: ProjectMatrix, years: number[], asked: number | null): number | undefined {
  if (asked !== null && years.includes(asked)) return asked;
  return years.find((y) => y <= (matrix.default_year ?? Infinity)) ?? years[0];
}

export interface Difference { by: number; text: string }

/** `value` against `base`: percent, or points when both are percentages; null when the base is not above 0. */
function difference(value: number, base: number, unit: string | null): Difference | null {
  if (base <= 0) return null;
  const points = unit === "%";
  const by = Number((points ? value - base : (value / base - 1) * 100).toFixed(1));
  const sign = by > 0 ? "+" : by < 0 ? "−" : "";
  return { by, text: `${sign}${Math.abs(by).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} ${points ? "points" : "%"}` };
}

/** The change from the prior year: both years settled and in the same unit, else null. */
export function changeOf(now: Cell | undefined, prior: Cell | undefined): Difference | null {
  return counts(now) && counts(prior) && now.unit === prior.unit ? difference(now.value, prior.value, now.unit) : null;
}

export function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = sorted.length >> 1;
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

export interface SectorRow { company: Company; cell: Cell | undefined; counted: boolean; against: Difference | null }
export interface SectorGroup { sector: string; counted: number; unit: string | null; median: number | null; rows: SectorRow[] }

/** The unit a sector compares in: the field's own; for a field without one, the unit most of the settled values have. */
function unitOf(field: Field, cells: NumberCell[]): string | null {
  if (field.unit) return field.unit;
  const uses = new Map<string | null, number>();
  for (const c of cells) uses.set(c.unit, (uses.get(c.unit) ?? 0) + 1);
  return [...uses].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
}

function sectorGroup(matrix: ProjectMatrix, sector: string | null, companies: Company[], field: Field, year: number): SectorGroup {
  const at = cellLookup(matrix);
  const cells = companies.map((c) => at(c.company_id, field.field_id, year));
  const settled = cells.filter(counts);
  const unit = unitOf(field, settled);
  const values = settled.filter((c) => c.unit === unit).map((c) => c.value);
  const mid = values.length >= MEDIAN_NEEDS ? median(values) : null;
  const rows = companies.map((company, i): SectorRow => {
    const cell = cells[i];
    const counted = counts(cell) && cell.unit === unit;
    return { company, cell, counted, against: counted && mid !== null ? difference(cell.value, mid, unit) : null };
  });
  return { sector: sector || "No sector", counted: values.length, unit, median: mid, rows };
}

/** One indicator in one year, by sector: the companies' values and the median of those that count. `No sector` comes last. */
export function sectorGroups(matrix: ProjectMatrix, field: Field, year: number): SectorGroup[] {
  const bySector = new Map<string, Company[]>();
  for (const c of matrix.companies) bySector.set(c.sector ?? "", [...(bySector.get(c.sector ?? "") ?? []), c]);
  return [...bySector].sort(([a], [b]) => (a === "" ? 1 : b === "" ? -1 : a.localeCompare(b)))
    .map(([sector, companies]) => sectorGroup(matrix, sector, companies, field, year));
}

/** The same for the sector of one company of the project. */
export function sectorOf(matrix: ProjectMatrix, field: Field, year: number, companyId: string): SectorGroup {
  const sector = matrix.companies.find((c) => c.company_id === companyId)?.sector ?? null;
  return sectorGroup(matrix, sector, matrix.companies.filter((c) => c.sector === sector), field, year);
}

export interface Tally { approved: number; notDisclosed: number; needsYou: number; unreviewed: number }
/** How many of the cells a person settled, must look at, or has not looked at. */
export function tally(cells: Cell[]): Tally {
  const of = (...statuses: Cell["status"][]) => cells.filter((c) => statuses.includes(c.status)).length;
  return { approved: of("approved", "calculated"), notDisclosed: of("not_disclosed"), needsYou: of("needs_you"), unreviewed: of("unreviewed") };
}
