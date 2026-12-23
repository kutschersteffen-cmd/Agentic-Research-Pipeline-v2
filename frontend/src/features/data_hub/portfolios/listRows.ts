// The rows of the Portfolios list: one per portfolio, or one per legal entity or style with the portfolios joined into one.
import type { S } from "../../../types";
import { splitSeries, type Figure } from "../../../components/charts/widget/figure";
import { formatCount, formatIntensity, formatScore, formatTonnes, formatVolume } from "./format";
import { NOT_SET, styleLabel } from "./labels";

export type Portfolio = S["PortfolioSummary"];

export type GroupBy = "portfolio" | "legal_entity" | "style";
export const GROUPS: Record<GroupBy, string> = { portfolio: "Portfolio", legal_entity: "Legal entity", style: "Active / passive" };

export type Filters = { search: string; legalEntity: string; style: string };
export const NO_FILTERS: Filters = { search: "", legalEntity: "", style: "" };

const LABEL_OF: Record<GroupBy, (p: Portfolio) => string> = {
  portfolio: (p) => p.name,
  legal_entity: (p) => p.legal_entity ?? NOT_SET,
  style: (p) => styleLabel(p.style) ?? NOT_SET,
};

export function matching(portfolios: Portfolio[], { search, legalEntity, style }: Filters): Portfolio[] {
  const text = search.trim().toLowerCase();
  return portfolios.filter((p) =>
    p.name.toLowerCase().includes(text)
    && (!legalEntity || LABEL_OF.legal_entity(p) === legalEntity)
    && (!style || LABEL_OF.style(p) === style));
}

/** The values a filter offers: those that occur, `Not set` last. */
export function filterValues(portfolios: Portfolio[], by: "legal_entity" | "style"): string[] {
  const values = [...new Set(portfolios.map(LABEL_OF[by]))].sort((a, b) => a.localeCompare(b));
  return [...values.filter((v) => v !== NOT_SET), ...values.filter((v) => v === NOT_SET)];
}

export type Totals = Pick<Portfolio, "market_value_eur" | "holdings" | "esg" | "waci" | "financed_emissions_tco2e" | "financed_per_eur_m">;
export type ListRow = Totals & { key: string; label: string; portfolios: Portfolio[] };

const add = (values: number[]) => values.reduce((total, value) => total + value, 0);

/** A figure per euro of several portfolios, from each one's own: weighted by the market value that has the fact. */
function joinedMean(portfolios: Portfolio[], mean: "esg" | "waci", share: "esg_coverage" | "waci_coverage"): number | null {
  const known = portfolios.map((p) => ({ mean: p[mean] ?? 0, weight: (p[share] ?? 0) * p.market_value_eur }));
  const weight = add(known.map((k) => k.weight));
  return weight ? add(known.map((k) => k.mean * k.weight)) / weight : null;
}

/** The figures of several portfolios as if they were one. */
export function joined(portfolios: Portfolio[]): Totals {
  const emissions = portfolios.map((p) => p.financed_emissions_tco2e).filter((t) => t !== null);
  const covered = add(portfolios.map((p) => (p.coverage ?? 0) * p.market_value_eur));
  return {
    market_value_eur: add(portfolios.map((p) => p.market_value_eur)),
    holdings: add(portfolios.map((p) => p.holdings)),
    esg: joinedMean(portfolios, "esg", "esg_coverage"),
    waci: joinedMean(portfolios, "waci", "waci_coverage"),
    financed_emissions_tco2e: emissions.length ? add(emissions) : null,
    financed_per_eur_m: covered ? add(emissions) / (covered / 1_000_000) : null,
  };
}

/** The largest volume first. */
export function listRows(portfolios: Portfolio[], by: GroupBy): ListRow[] {
  const keyOf = by === "portfolio" ? (p: Portfolio) => p.portfolio_id : LABEL_OF[by];
  const groups = new Map<string, Portfolio[]>();
  for (const p of portfolios) groups.set(keyOf(p), [...(groups.get(keyOf(p)) ?? []), p]);
  return [...groups]
    .map(([key, members]) => ({ key, label: LABEL_OF[by](members[0]), portfolios: members, ...joined(members) }))
    .sort((a, b) => b.market_value_eur - a.market_value_eur);
}

type Measure = { id: keyof Totals; label: string; format: (value: number | null) => string; additive?: boolean; max?: number };
export const MEASURES: Measure[] = [
  { id: "market_value_eur", label: "Volume", format: formatVolume, additive: true },
  { id: "financed_emissions_tco2e", label: "Financed emissions", format: formatTonnes, additive: true },
  { id: "financed_per_eur_m", label: "tCO2e per EUR m invested", format: formatIntensity },
  { id: "esg", label: "ESG score", format: formatScore, max: 10 },
  { id: "waci", label: "WACI", format: formatIntensity },
  { id: "holdings", label: "Holdings", format: formatCount, additive: true },
];

export const SPLITS = [{ id: "sector", label: "Sector" }, { id: "region", label: "Region" }];

/** The volume of a row by sector or region. */
function volumeBy(row: ListRow, split: string): Record<string, number> {
  const parts: Record<string, number> = {};
  for (const p of row.portfolios)
    for (const [name, eur] of Object.entries(split === "region" ? p.by_region : p.by_sector)) parts[name] = (parts[name] ?? 0) + eur;
  return parts;
}

/** What the widget draws: `measure` of each row, or with a `split` its volume by sector or region. */
export function listFigure(rows: ListRow[], measure: Measure, split: string | null, open?: (row: ListRow) => void): Omit<Figure, "title"> {
  const sorted = [...rows].sort((a, b) => (b[measure.id] ?? -1) - (a[measure.id] ?? -1));
  const parts = split ? splitSeries(sorted.map((row) => volumeBy(row, split))) : null;
  return {
    rows: sorted.map((row, i) => ({
      key: row.key,
      label: row.label,
      values: parts ? parts.values[i] : [row[measure.id]],
      dots: [{ x: row.esg, y: row.waci, size: row.market_value_eur }],
      onOpen: open && (() => open(row)),
    })),
    series: parts ? parts.names.map((name, i) => ({ name, color: i })) : [{ name: measure.label, color: 0 }],
    format: measure.format,
    additive: measure.additive,
    max: measure.max,
    scatter: {
      across: "ESG score",
      note: "Up: WACI, tCO2e per EUR m revenue. The size of a dot is the volume.",
      empty: "No portfolio has both an ESG score and a WACI.",
      formatY: formatIntensity,
      tip: (dot) => `ESG score ${formatScore(dot.x)}\nWACI ${formatIntensity(dot.y)}\n${formatVolume(dot.size)}`,
    },
  };
}
