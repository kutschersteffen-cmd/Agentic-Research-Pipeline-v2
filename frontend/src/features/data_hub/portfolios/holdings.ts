// The Holdings view: which companies of one portfolio, or of two, it lists and in which order (spec portfolios-workspace).
import type { WidgetChartType } from "../../../components/charts/widget/figure";
import { isCompany, type Measure } from "./figures";
import type { WidgetRow } from "./widgets";

export type HeldIn = "either" | "both" | "first" | "second";
type Order = { id: string; label: string; first: (row: WidgetRow) => number | null; /** The smallest first. */ upwards?: boolean };

export type Holdings = {
  search: string;
  sector: string;
  region: string;
  country: string;
  heldIn: HeldIn;
  sortBy: string;
  /** How many rows the table shows. */
  shown: number;
  /** The facts that are extra columns. */
  columns: string[];
  widget: { title: string; show: "chart" | "table"; chart: WidgetChartType; measure: Measure };
};
export const FIRST_ROWS = 50;
export const MORE_ROWS = 100;
export const ALL_HOLDINGS: Holdings = {
  search: "", sector: "", region: "", country: "", heldIn: "either", sortBy: "", shown: FIRST_ROWS, columns: [],
  widget: { title: "", show: "table", chart: "ranking", measure: "weight" },
};
export const PLACES = [{ id: "sector", label: "Sector" }, { id: "region", label: "Region" }, { id: "country", label: "Country" }] as const;

/** The filters that show their counts as bars. */
export const FACETS = [{ id: "sector", label: "Sector" }, { id: "country", label: "Country" }] as const;

const weightIn = (row: WidgetRow, side: number) => row.sides[side].weight ?? 0;

/** What the rows can be sorted by; the first is the usual one. */
export function ordersFor(names: string[]): Order[] {
  if (names.length > 1)
    return [
      { id: "difference", label: "Largest difference in weight", first: (row) => Math.abs(weightIn(row, 0) - weightIn(row, 1)) },
      ...names.map((name, side) => ({ id: `side${side}`, label: `Weight in ${name}`, first: (row: WidgetRow) => weightIn(row, side) })),
    ];
  return [
    { id: "weight", label: "Weight", first: (row) => row.figures.weight },
    { id: "financed_emissions", label: "Financed emissions", first: (row) => row.figures.financed_emissions },
    { id: "waci", label: "WACI", first: (row) => row.figures.waci },
    { id: "esg", label: "ESG score, lowest first", first: (row) => row.figures.esg, upwards: true },
  ];
}

const holds = (row: WidgetRow, side: number) => row.held[side] === true;

/** The rows that are companies: the cash row is not a holding. */
export const companiesIn = (rows: WidgetRow[]): WidgetRow[] => rows.filter((row) => isCompany(row.positions[0]));

/** The rows that the filters leave, in their order; a missing figure comes last. */
export function listed(rows: WidgetRow[], holdings: Holdings, names: string[]): WidgetRow[] {
  const { search, heldIn } = holdings;
  const wanted = search.trim().toLowerCase();
  const found = rows.filter((row) =>
    row.label.toLowerCase().includes(wanted)
    && PLACES.every(({ id }) => !holdings[id] || row.positions[0][id] === holdings[id])
    && (names.length < 2 || heldIn === "either" || (holds(row, 0) === (heldIn !== "second") && holds(row, 1) === (heldIn !== "first"))));
  const orders = ordersFor(names);
  const { first, upwards } = orders.find((o) => o.id === holdings.sortBy) ?? orders[0];
  const last = upwards ? Infinity : -Infinity;
  return found.sort((a, b) => ((first(b) ?? last) - (first(a) ?? last) || 0) * (upwards ? -1 : 1));
}

/** How much of two portfolios is the same, and how many companies they share. */
export function overlap(rows: WidgetRow[]) {
  const count = (test: (row: WidgetRow) => boolean) => companiesIn(rows).filter(test).length;
  return {
    weight: rows.reduce((total, row) => total + Math.min(weightIn(row, 0), weightIn(row, 1)), 0),
    both: count((row) => holds(row, 0) && holds(row, 1)),
    first: count((row) => !holds(row, 1)),
    second: count((row) => !holds(row, 0)),
  };
}

/** The values of one filter with the number of companies the other filters leave, the most in the whole portfolio first, so that a choice moves no line. Cash is not counted; a value that only cash has stays with 0. */
export function facetRows(rows: WidgetRow[], holdings: Holdings, names: string[], id: (typeof FACETS)[number]["id"]): { value: string; count: number }[] {
  const count = (of: WidgetRow[]) => of.reduce((all, row) => all.set(row.positions[0][id], (all.get(row.positions[0][id]) ?? 0) + (isCompany(row.positions[0]) ? 1 : 0)), new Map<string, number>());
  const left = count(listed(rows, { ...holdings, [id]: "" }, names));
  const whole = count(rows);
  if (holdings[id] && !whole.has(holdings[id])) whole.set(holdings[id], 0); // chosen on another portfolio: it stays, also when this one has nothing there
  return [...whole].sort(([a, n], [b, m]) => m - n || a.localeCompare(b)).map(([value]) => ({ value, count: left.get(value) ?? 0 }));
}
