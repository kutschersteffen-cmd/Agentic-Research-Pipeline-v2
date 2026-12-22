// What a widget of Portfolio Analytics can show, and how it becomes a figure (spec portfolios-workspace, "Portfolio Analytics").
import type { S } from "../../../types";
import { showsParts, showsSplit, splitSeries, whyNot, type Figure, type Offer } from "../../../components/charts/widget/figure";
import type { FileColumn } from "./FigureTable";
import { groupRows, type Group, type GroupRow, type Measure, type Position } from "./figures";
import { formatCount, formatIntensity, formatScore, formatShare, formatSmallShare, formatTonnes, formatVolume } from "./format";

export type PortfolioWidget = S["PortfolioWidget"];

type MeasureText = {
  label: string;
  format: (value: number | null) => string;
  additive?: boolean;
  /** The end of the scale. */
  max?: number;
  /** In a file the number stands alone, so the head of its column names the unit; shares are written in percent. */
  fileLabel: string;
  percent?: boolean;
};
const MEASURES: Record<Measure, MeasureText> = {
  weight: { label: "Weight", format: formatShare, additive: true, fileLabel: "Weight (%)", percent: true },
  market_value: { label: "Market value", format: formatVolume, additive: true, fileLabel: "Market value (EUR)" },
  financed_emissions: { label: "Financed emissions", format: formatTonnes, additive: true, fileLabel: "Financed emissions (tCO2e)" },
  per_eur_m: { label: "tCO2e per EUR m invested", format: formatIntensity, fileLabel: "tCO2e per EUR m invested" },
  esg: { label: "ESG score", format: formatScore, max: 10, fileLabel: "ESG score" },
  waci: { label: "WACI", format: formatIntensity, fileLabel: "WACI (tCO2e/EUR m)" },
  holdings: { label: "Holdings", format: formatCount, additive: true, fileLabel: "Holdings" },
};

type GroupText = {
  label: string;
  measures: Measure[];
  splits: Group[];
  /** The rows are not parts of the portfolio, so they do not add up to it. */
  noParts?: boolean;
  /** The rows have an order of their own. */
  ordered?: boolean;
};
const ALL_MEASURES: Measure[] = ["weight", "market_value", "financed_emissions", "per_eur_m", "esg", "waci", "holdings"];
export const GROUPS: Record<Group, GroupText> = {
  sector: { label: "Sector", measures: ALL_MEASURES, splits: ["region", "country"] },
  region: { label: "Region", measures: ALL_MEASURES, splits: ["sector", "transition_grade"] },
  country: { label: "Country", measures: ALL_MEASURES, splits: ["sector"] },
  company: { label: "Company", measures: ["weight", "market_value", "financed_emissions", "esg", "waci"], splits: [] },
  transition_grade: { label: "Transition grade", measures: ["weight", "holdings", "financed_emissions"], splits: ["sector", "region"], ordered: true },
  esg_criterion: { label: "ESG criterion", measures: ["weight", "holdings"], splits: [], noParts: true },
  esg_score: { label: "ESG score", measures: ["esg"], splits: [], noParts: true, ordered: true },
};
const COMPANIES_ONLY: Group[] = ["transition_grade", "esg_criterion"];

/** A measure as the group writes it. */
export function measureText(group: Group, measure: Measure): MeasureText {
  if (measure === "holdings" && COMPANIES_ONLY.includes(group)) return { ...MEASURES.holdings, label: "Companies", fileLabel: "Companies" };
  if (measure === "weight" && group === "esg_criterion") return { ...MEASURES.weight, format: formatSmallShare };
  return MEASURES[measure];
}

/** `Sector` in the middle of a sentence; ESG stays in capitals. */
export const lower = (label: string) => (label.startsWith("ESG") || label.startsWith("WACI") ? label : label[0].toLowerCase() + label.slice(1));

export function offerOf(group: Group): Offer {
  const { noParts, splits } = GROUPS[group];
  return { compared: 1, additive: !noParts, splits: splits.length > 0, dots: !noParts };
}

/** The measures the widget can show as it is drawn now: parts of a whole need one that adds up. */
export function measuresFor({ group, show, chart }: PortfolioWidget): Measure[] {
  const { measures } = GROUPS[group];
  return show === "chart" && showsParts(chart) ? measures.filter((m) => MEASURES[m].additive) : measures;
}

/** The second grouping that is drawn, or null when the chart type shows none. */
export function splitOf({ group, chart, split_by }: PortfolioWidget): Group | null {
  const { splits } = GROUPS[group];
  if (!showsSplit(chart)) return null;
  return splits.find((s) => s === split_by) ?? splits[0] ?? null;
}

const titleFor = (group: Group, measure: Measure) => `${measureText(group, measure).label} by ${lower(GROUPS[group].label)}`;
export const titleOf = (widget: PortfolioWidget) => widget.title.trim() || titleFor(widget.group, widget.measure);

/** The widget after a change of its settings, with what no longer fits put right. A new group names the widget anew; so does a new
 * measure, unless a person has written the title (`named` lists the titles that are ours). */
export function changed(widget: PortfolioWidget, change: Partial<PortfolioWidget>, named: string[] = []): PortfolioWidget {
  const next = { ...widget, ...change };
  if (whyNot(next.chart, offerOf(next.group))) next.chart = "ranking";
  const measures = measuresFor(next);
  if (!measures.includes(next.measure)) next.measure = measures[0];
  const ours = [titleFor(widget.group, widget.measure), ...named].includes(titleOf(widget));
  if (next.group !== widget.group || (next.measure !== widget.measure && ours)) next.title = titleFor(next.group, next.measure);
  return next;
}

export function subtitleOf(widget: PortfolioWidget): string {
  const group = lower(GROUPS[widget.group].label);
  if (widget.show === "table") return `Key figures by ${group}`;
  if (widget.chart === "scatter") return "ESG score against carbon intensity";
  const split = splitOf(widget);
  return `${titleFor(widget.group, widget.measure)}${split ? ` and ${lower(GROUPS[split].label)}` : ""}`;
}

const MOST_COMPANIES = 10;
const MOST_SPLIT_ROWS = 12;

/** The rows of the widget, in the order it shows them: the largest first unless the labels have an order of their own. */
export function rowsOf(positions: Position[], { group, measure }: PortfolioWidget): GroupRow[] {
  const rows = groupRows(positions, group);
  return GROUPS[group].ordered ? rows : rows.sort((a, b) => (b.figures[measure] ?? -1) - (a.figures[measure] ?? -1));
}

export function figureOf(positions: Position[], widget: PortfolioWidget): Figure {
  const { group, measure } = widget;
  const { label, format, additive, max } = measureText(group, measure);
  const split = splitOf(widget);
  const all = rowsOf(positions, widget);
  const rows = split ? all.slice(0, MOST_SPLIT_ROWS) : all;
  const parts = split && splitParts(rows, split, measure, positions);
  return {
    title: subtitleOf({ ...widget, show: "chart" }),
    rows: rows.map((row, i) => ({
      key: row.key,
      label: row.label,
      values: parts ? parts.values[i] : [row.figures[measure]],
      dots: [{ x: row.figures.esg, y: row.figures.waci, size: row.figures.market_value ?? 0 }],
    })),
    ordered: GROUPS[group].ordered,
    series: parts ? parts.names.map((name, i) => ({ name, color: i })) : [{ name: label, color: 0 }],
    format,
    additive: additive && !GROUPS[group].noParts,
    share: measure === "weight",
    max,
    limit: group === "company" ? MOST_COMPANIES : undefined,
    scatter: GROUPS[group].noParts ? undefined : {
      across: "ESG score",
      note: "Up: carbon intensity, tCO2e per EUR m revenue. The size of a dot is the market value.",
      empty: "Nothing here has both an ESG score and a carbon intensity.",
      formatY: formatIntensity,
      tip: (dot) => `ESG score ${formatScore(dot.x)}\nCarbon intensity ${formatIntensity(dot.y)}\n${formatVolume(dot.size)}`,
    },
  };
}

/** The measure of each row, cut by a second grouping. Weights stay shares of the whole portfolio. */
function splitParts(rows: GroupRow[], split: Group, measure: Measure, positions: Position[]) {
  const whole = positions.reduce((total, p) => total + p.market_value_eur, 0);
  const cut = rows.map((row) => groupRows(row.positions, split));
  const by = (value: (r: GroupRow) => number | null) => cut.map((parts) => Object.fromEntries(parts.map((r) => [r.label, value(r)])));
  const size = (r: GroupRow) => r.figures.market_value ?? 0;
  if (!MEASURES[measure].additive) return splitSeries(by((r) => r.figures[measure]), by(size) as Record<string, number>[]);
  return splitSeries(by((r) => (measure === "weight" ? size(r) / whole : r.figures[measure])));
}

export function columnsOf({ group, measure, width }: PortfolioWidget): FileColumn<GroupRow>[] {
  const figures = (...measures: Measure[]) => [...new Set(measures)].map((id): FileColumn<GroupRow> => {
    const { label, fileLabel, format, percent } = measureText(group, id);
    const value = (row: GroupRow) => row.figures[id];
    return { label, fileLabel, figure: true, text: (row) => format(value(row)), value: (row) => (percent ? inPercent(value(row)) : value(row)) };
  });
  switch (group) {
    case "company": {
      const sector = (row: GroupRow) => row.positions[0].sector;
      return [{ label: "Sector", fileLabel: "Sector", text: sector, value: sector }, ...figures("weight", measure === "weight" ? "esg" : measure)];
    }
    case "transition_grade":
      return figures("weight", "holdings", "financed_emissions");
    case "esg_criterion":
      return figures("weight", "holdings");
    case "esg_score":
      return figures("esg");
    default:
      if (width === 6) return figures("weight", "market_value", "holdings", "esg", "waci", "financed_emissions", measure);
      return ["financed_emissions", "waci", "per_eur_m"].includes(measure) ? figures("weight", "holdings", "esg", measure) : figures("weight", "market_value", "holdings", "esg");
  }
}

/** 0.07 as 7, without the noise of binary fractions. */
const inPercent = (share: number | null) => (share === null ? null : Number((share * 100).toFixed(6)));
