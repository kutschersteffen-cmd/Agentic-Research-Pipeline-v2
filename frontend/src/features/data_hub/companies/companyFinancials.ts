import type { S } from "../../../types";
import { currencyOf, inBillions, pctText, sharesText, storedText, valueText } from "./ledgerFormat";

/** The figures of a company's Overview, worked out from the ledger's Trends and Finances. Nothing here reads or draws. */

type Row = S["ValueRow"];
type Series = Record<string, (Row | null)[]>;
export type Financials = { years: number[]; series: Series; cagr: number | null };
export type Cell = { text: string; title?: string; factId?: number; marks?: string[] };
export type FinancialLine = { label: string; cells: Cell[] };
export type Figure = Cell & { label: string; note?: string };

const AMOUNTS: [key: string, label: string][] = [
  ["revenue", "Revenue"], ["operating_income", "Operating income"], ["capex", "Capex"], ["rnd", "R&D"], ["free_cash_flow", "Free cash flow"],
  ["net_debt", "Net debt (minus: net cash)"],
];
const EMPTY: Cell = { text: "—" };

export function financialsOf(trends: Partial<S["TrendsContent"]> | undefined, finances: Partial<S["SeriesContent"]> | undefined): Financials {
  return { years: trends?.years ?? [], series: { ...trends?.series, ...finances?.series }, cagr: trends?.cagr_pct ?? null };
}

const amount = (row: Row | null | undefined): number | null => (typeof row?.value === "number" ? row.value : null);

/** `part` as a percentage of `whole`; null when one is missing, the units differ or the whole is not positive. */
export function shareOf(part: Row | null | undefined, whole: Row | null | undefined): number | null {
  const [p, w] = [amount(part), amount(whole)];
  return p != null && w != null && w > 0 && part!.unit === whole!.unit ? (p / w) * 100 : null;
}

/** Growth of the year at `i` in percent; null unless the calendar year before it is stored too. */
function growthAt({ years, series }: Financials, i: number): number | null {
  const [now, before] = [series.revenue?.[i], series.revenue?.[i - 1]];
  const ratio = years[i] - years[i - 1] === 1 ? shareOf(now, before) : null;
  return ratio == null ? null : ratio - 100;
}

const percentCell = (p: number | null): Cell => (p == null ? EMPTY : { text: pctText(p) });

/** The currency of every amount in the table, or an empty text when they differ: then each cell names its own. */
export function commonCurrency({ series }: Financials): string {
  const found = new Set(Object.values(series).flatMap((rows) => rows.flatMap((r) => (r ? [currencyOf(r.unit)] : []))));
  return found.size === 1 ? [...found][0] : "";
}

function amountCells(rows: (Row | null)[], currency: string): Cell[] {
  const billions = rows.some((r) => r && inBillions([r.value], r.unit));
  return rows.map((r) => (r ? { text: valueText(r.value, r.unit, billions).replace(` ${currency} `, " "), title: storedText(r.value, r.unit), factId: r.fact_id, marks: r.marks } : EMPTY));
}

/** The Financials table: one line per figure that has a value in some year; the amounts leave out the currency they share. */
export function financialLines(f: Financials): FinancialLine[] {
  const derived: Record<string, FinancialLine> = {
    revenue: { label: "Growth", cells: f.years.map((_, i) => percentCell(growthAt(f, i))) },
    operating_income: { label: "Operating margin", cells: f.years.map((_, i) => percentCell(shareOf(f.series.operating_income?.[i], f.series.revenue?.[i]))) },
    capex: { label: "Capex, share of revenue", cells: f.years.map((_, i) => percentCell(shareOf(f.series.capex?.[i], f.series.revenue?.[i]))) },
  };
  const currency = commonCurrency(f);
  const comparable = (f.series.revenue ?? []).filter((r) => amount(r) != null).length > 1; // then Growth stays, also when no two years follow each other
  const lines = AMOUNTS.flatMap(([key, label]) => [{ label, cells: amountCells(f.series[key] ?? [], currency) }, ...(derived[key] ? [derived[key]] : [])]);
  return lines.filter((l) => l.cells.some((c) => c !== EMPTY) || (comparable && l === derived.revenue));
}

/** The statements' groups; a figure that is not stored stays a dash there. */
const STATEMENTS: [title: string, figures: [key: string, label: string][]][] = [
  ["Income statement", [["revenue", "Revenue"], ["gross_profit", "Gross profit"], ["sga", "Selling, general and administrative"], ["rnd", "R&D"], ["depreciation", "Depreciation"], ["operating_income", "Operating income"], ["income_tax", "Income tax"], ["net_income", "Net income"]]],
  ["Per share", [["eps_diluted", "Diluted earnings per share"], ["diluted_shares", "Diluted shares"]]],
  ["Cash flow", [["operating_cash_flow", "Operating cash flow"], ["capex", "Capex"], ["free_cash_flow", "Free cash flow"], ["investing_cash_flow", "Investing cash flow"], ["financing_cash_flow", "Financing cash flow"], ["dividends", "Dividends"], ["buybacks", "Share buybacks"], ["stock_compensation", "Stock compensation"]]],
  ["Balance sheet", [["total_assets", "Total assets"], ["current_assets", "Current assets"], ["cash", "Cash"], ["goodwill", "Goodwill"], ["total_liabilities", "Total liabilities"], ["current_liabilities", "Current liabilities"], ["long_term_debt", "Long-term debt"], ["equity", "Equity"]]],
];
export type Statements = Pick<Financials, "years" | "series">;

/** Whether a figure is stored that the short table does not have. */
export const hasMore = ({ series = {} }: Partial<Statements>): boolean =>
  Object.entries(series).some(([key, rows]) => !AMOUNTS.some(([shown]) => shown === key) && rows.some(Boolean));

/** Every figure of the statements, by group. */
export function statementGroups({ years, series }: Statements): { title: string; lines: FinancialLine[] }[] {
  const { eps_diluted, diluted_shares, ...amounts } = series;
  const currency = commonCurrency({ years, series: amounts, cagr: null });
  const perShare = (rows: (Row | null)[], text: (n: number) => string): Cell[] =>
    rows.map((r) => (typeof r?.value === "number" ? { text: text(r.value), title: `${r.value.toLocaleString("en-US")} ${r.unit}`, factId: r.fact_id, marks: r.marks } : EMPTY));
  const cells = (key: string): Cell[] => {
    if (!series[key]?.length) return years.map(() => EMPTY);
    if (key === "eps_diluted") return perShare(eps_diluted, (n) => n.toFixed(2));
    return key === "diluted_shares" ? perShare(diluted_shares, (n) => sharesText(n * 1e6)) : amountCells(amounts[key], currency);
  };
  return STATEMENTS.map(([title, figures]) => ({ title, lines: figures.map(([key, label]) => ({ label, cells: cells(key) })) }));
}

/** The newest value of a figure: its row and the place of its year. */
export function newest(f: Financials, key: string): { row: Row; at: number } | null {
  const at = (f.series[key] ?? []).findLastIndex((r) => amount(r) != null);
  return at < 0 ? null : { row: f.series[key][at]!, at };
}

const amountFigure = (label: string, row: Row, note: string, value = row.value): Figure =>
  ({ label, text: valueText(value, row.unit), title: storedText(value, row.unit), factId: row.fact_id, note });

/** A figure whose note is its share of the same year's revenue; the note names the year when that is not the newest revenue's. */
function figureWithShare(f: Financials, key: string, label: string, noun: string): Figure {
  const hit = newest(f, key);
  if (!hit) return { label, ...EMPTY };
  const share = shareOf(hit.row, f.series.revenue?.[hit.at]);
  const year = `FY${f.years[hit.at]}`;
  if (share == null) return amountFigure(label, hit.row, year);
  return amountFigure(label, hit.row, `${pctText(share)} ${noun}${hit.at === newest(f, "revenue")?.at ? "" : `, ${year}`}`);
}

function growthFigure(f: Financials): Figure {
  const stored = f.years.filter((_, i) => amount(f.series.revenue?.[i]) != null);
  if (f.cagr != null) {
    return { label: "Revenue growth", text: `${f.cagr > 0 ? "+" : ""}${pctText(f.cagr)}`, note: `a year, ${stored[0]}–${stored[stored.length - 1]}` };
  }
  return { label: "Revenue growth", ...EMPTY, note: stored.length === 0 ? "no revenue stored" : stored.length === 1 ? "one year stored" : undefined };
}

/** Net cash or net debt, whichever the newest year shows; R&D for a company with neither. */
function balanceFigure(f: Financials): Figure {
  const debt = newest(f, "net_debt");
  if (!debt) {
    const rnd = newest(f, "rnd");
    return rnd ? amountFigure("R&D", rnd.row, `FY${f.years[rnd.at]}`) : { label: "R&D", ...EMPTY };
  }
  const value = amount(debt.row)!;
  return amountFigure(value < 0 ? "Net cash" : "Net debt", debt.row, `FY${f.years[debt.at]}`, Math.abs(value));
}

/** The first five key figures; the sixth, the rating, is not a ledger value. */
export function keyFigures(f: Financials): Figure[] {
  const revenue = newest(f, "revenue");
  return [
    revenue ? amountFigure("Revenue", revenue.row, `FY${f.years[revenue.at]}`) : { label: "Revenue", ...EMPTY },
    growthFigure(f),
    figureWithShare(f, "operating_income", "Operating income", "margin"),
    figureWithShare(f, "capex", "Capex", "of revenue"),
    balanceFigure(f),
  ];
}
