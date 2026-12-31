// What a widget of Portfolio Analytics can show, and how it becomes a figure (spec portfolios-workspace, "Portfolio Analytics").
import type { S } from "../../../types";
import { showsParts, showsSplit, splitSeries, whyNot, type Figure, type Offer } from "../../../components/charts/widget/figure";
import type { FileColumn } from "./FigureTable";
import { criteriaGap, esgCoverage, groupRows, isCompany, type Group, type GroupRow, type Measure, type Position } from "./figures";
import { formatCount, formatDifference, formatIntensity, formatPoints, formatScore, formatShare, formatSmallShare, formatTonnes, formatVolume } from "./format";

export type PortfolioWidget = S["PortfolioWidget"];
/** A portfolio on the page: the chosen one, or the one it is compared with. */
export type Side = { name: string; positions: Position[]; /** The palette colour, when it is not the usual one of its place. */ color?: number };
/** A row over one or two portfolios. `sides` has its figures in each of them, the chosen one first. */
export type WidgetRow = GroupRow & { sides: GroupRow["figures"][]; /** `of` in each of the portfolios. */ ofs?: GroupRow["of"][] };
/** The company of a row as other areas know it, by its registry id, else by its universe id; cash and unknown securities have none. */
export const companyOf = ({ positions: [p] }: WidgetRow): string | undefined => p.company_id ?? p.universe_keys[0];
/** Opens what stands behind a row: the holdings of a group, or a company. */
export type OpenRow = (group: Group, row: { key: string; label: string }) => void;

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

/** "1 of 3" for an ESG criterion in each portfolio, when a gap in either one makes a percentage say too much; else nothing. */
export function criterionTexts(row: WidgetRow): string[] | undefined {
  const ofs = row.ofs ?? [];
  return ofs.some((of) => of?.gap) ? ofs.map((of) => (of && of.known > 0 ? `${of.hit} of ${of.known}` : "—")) : undefined;
}
const companiesText = (n: number) => `${n} ${n === 1 ? "company" : "companies"}`;

/** The second line of a widget, with what stands behind its numbers when a fact is missing for some companies. */
function subtitleWith(sides: Side[], widget: PortfolioWidget): string {
  const text = subtitleOf(widget, sides.length);
  if (widget.show === "table" || sides.length === 0) return text;
  const [{ positions }] = sides;
  if (widget.group === "esg_criterion" && sides.some((side) => criteriaGap(side.positions)))
    return sides.length > 1 ? "Share of the companies with ESG data, by market value" : `Share of the ${companiesText(esgCoverage(positions).rated)} with ESG data, by market value`;
  if (sides.length > 1) return text;
  if (widget.group === "esg_score") {
    const { companies, rated } = esgCoverage(positions);
    return rated < companies ? `${text}, ${companiesText(rated)}` : text;
  }
  const ungraded = widget.group === "transition_grade" ? positions.filter((p) => isCompany(p) && p.transition_grade == null).length : 0;
  return ungraded > 0 ? `${text}, ${ungraded} without a grade` : text;
}
/** The same for the widget that lists the companies with the lowest ESG score. */
export const withRated = (text: string, positions: Position[]) => {
  const { companies, rated } = esgCoverage(positions);
  return rated < companies ? `${text}, ${companiesText(rated)}` : text;
};

/** `Sector` in the middle of a sentence; ESG stays in capitals. */
export const lower = (label: string) => (label.startsWith("ESG") || label.startsWith("WACI") ? label : label[0].toLowerCase() + label.slice(1));

export function offerOf(group: Group, compared = 1): Offer {
  const { noParts, splits } = GROUPS[group];
  return { compared, additive: !noParts, splits: splits.length > 0, dots: !noParts };
}

/** The measures the widget can show as it is drawn now: parts of a whole need one that adds up. */
export function measuresFor({ group, show, chart }: PortfolioWidget): Measure[] {
  const { measures } = GROUPS[group];
  return show === "chart" && showsParts(chart) ? measures.filter((m) => MEASURES[m].additive) : measures;
}

/** The second grouping that is drawn, or null when the chart type shows none. Two portfolios take the place of a split. */
function splitOf({ group, chart, split_by }: PortfolioWidget, compared: number): Group | null {
  const { splits } = GROUPS[group];
  if (compared > 1 || !showsSplit(chart)) return null;
  return splits.find((s) => s === split_by) ?? splits[0] ?? null;
}

const titleFor = (group: Group, measure: Measure) => `${measureText(group, measure).label} by ${lower(GROUPS[group].label)}`;
export const titleOf = (widget: PortfolioWidget) => widget.title.trim() || titleFor(widget.group, widget.measure);

/** The widget after a change of its settings, with what no longer fits put right. A new group names the widget anew; so does a new
 * measure, unless a person has written the title (`named` lists the titles that are ours). `compared` is the number of portfolios. */
export function changed(widget: PortfolioWidget, change: Partial<PortfolioWidget>, named: string[] = [], compared = 1): PortfolioWidget {
  const next = { ...widget, ...change };
  if (whyNot(next.chart, offerOf(next.group, compared))) next.chart = "ranking";
  const measures = measuresFor(next);
  if (!measures.includes(next.measure)) next.measure = measures[0];
  const ours = [titleFor(widget.group, widget.measure), ...named].includes(titleOf(widget));
  if (next.group !== widget.group || (next.measure !== widget.measure && ours)) next.title = titleFor(next.group, next.measure);
  return next;
}

export function subtitleOf(widget: PortfolioWidget, compared = 1): string {
  const group = lower(GROUPS[widget.group].label);
  if (widget.show === "table") return compared > 1 ? titleFor(widget.group, widget.measure) : `Key figures by ${group}`;
  if (widget.group === "esg_score") return "ESG score and its three pillars";
  if (widget.chart === "scatter") return "ESG score against carbon intensity";
  const split = splitOf(widget, compared);
  return `${titleFor(widget.group, widget.measure)}${split ? ` and ${lower(GROUPS[split].label)}` : ""}`;
}

const MOST_COMPANIES = 10;
const MOST_SPLIT_ROWS = 12;

const NOT_HELD: GroupRow["figures"] = { weight: 0, market_value: 0, financed_emissions: 0, holdings: 0, per_eur_m: null, esg: null, waci: null };

/** Whether the portfolio has this row. The cash row counts no holding, so `holdings` cannot tell. */
export const isHeld = (figures: GroupRow["figures"]): boolean => figures !== NOT_HELD;

/** Every row that one of the portfolios has. */
export function joinedRows(sides: Side[], group: Group): WidgetRow[] {
  const bySide = sides.map((side) => new Map(groupRows(side.positions, group).map((row) => [row.key, row])));
  const all = new Map([...bySide].reverse().flatMap((rows) => [...rows]));
  const rows = [...all].map(([key, row]) => ({ ...row, sides: bySide.map((own) => own.get(key)?.figures ?? NOT_HELD), ofs: bySide.map((own) => own.get(key)?.of) }));
  return group === "transition_grade" ? rows.sort((a, b) => a.key.localeCompare(b.key)) : rows;
}

/** The largest first; with two portfolios the larger of the two values counts. */
export function largestFirst(rows: WidgetRow[], measure: Measure): WidgetRow[] {
  const size = (row: WidgetRow) => Math.max(...row.sides.map((figures) => figures[measure] ?? -1));
  return [...rows].sort((a, b) => size(b) - size(a));
}

/** The rows of the widget, in the order it shows them: the largest first unless the labels have an order of their own. */
export function rowsOf(sides: Side[], { group, measure }: PortfolioWidget): WidgetRow[] {
  const rows = joinedRows(sides, group);
  return GROUPS[group].ordered ? rows : largestFirst(rows, measure);
}

/** The colours of the two portfolios in every chart, and of the marks beside their names. */
export const SIDE_COLORS = [0, 3];
const colorOf = (side: Side, place: number) => side.color ?? SIDE_COLORS[place];
/** Groups whose rows open something: their holdings, or the company. */
export const OPENS: Group[] = ["sector", "region", "country", "company"];

export function figureOf(sides: Side[], widget: PortfolioWidget, onOpen?: OpenRow, all = rowsOf(sides, widget)): Figure {
  const { group, measure } = widget;
  const compared = sides.length > 1;
  const { label, format, additive, max } = measureText(group, measure);
  const split = splitOf(widget, sides.length);
  const rows = split ? all.slice(0, MOST_SPLIT_ROWS) : all;
  const parts = split && splitParts(rows, split, measure, sides[0].positions);
  return {
    title: subtitleOf({ ...widget, show: "chart" }, sides.length),
    rows: rows.map((row, i) => ({
      key: row.key,
      label: row.label,
      values: parts ? parts.values[i] : row.sides.map((figures) => figures[measure]),
      text: group === "esg_criterion" && measure === "weight" ? criterionTexts(row) : undefined,
      dots: row.sides.map(({ esg, waci, market_value }) => ({ x: esg, y: waci, size: market_value ?? 0 })),
      onOpen: onOpen && OPENS.includes(group) ? () => onOpen(group, row) : undefined,
    })),
    ordered: GROUPS[group].ordered,
    series: parts ? parts.names.map((name, i) => ({ name, color: i }))
      : sides.map((side, i) => ({ name: compared ? side.name : label, color: colorOf(side, i) })),
    compared,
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

/** The measure in each of the portfolios. */
export function sideColumns(group: Group, measure: Measure, sides: Side[]): FileColumn<WidgetRow>[] {
  const { format, fileLabel, percent } = measureText(group, measure);
  return sides.map((side, i) => {
    const value = (row: WidgetRow) => row.sides[i][measure];
    return {
      label: side.name, mark: colorOf(side, i), fileLabel: `${side.name}, ${fileLabel}`, figure: true,
      text: (row) => (group === "esg_criterion" && measure === "weight" ? criterionTexts(row)?.[i] : undefined) ?? format(value(row)),
      value: (row) => (percent ? inPercent(value(row)) : value(row)),
    };
  });
}

/** The measure in each of two portfolios, and the first minus the second. */
export function comparedColumns(group: Group, measure: Measure, sides: Side[]): FileColumn<WidgetRow>[] {
  const { format, fileLabel, percent } = measureText(group, measure);
  const gapped = (row: WidgetRow) => group === "esg_criterion" && measure === "weight" && criterionTexts(row) !== undefined;
  const difference = (row: WidgetRow) => {
    const [x, y] = [row.sides[0][measure], row.sides[1][measure]];
    if (gapped(row)) return null;
    return x === null || y === null ? null : percent ? inPercent(x - y) : x - y;
  };
  return [
    ...sideColumns(group, measure, sides),
    {
      label: "Difference", fileLabel: percent ? "Difference (percentage points)" : `Difference, ${fileLabel}`, figure: true,
      text: (row) => (gapped(row) ? "—" : formatDifference(row.sides[0][measure], row.sides[1][measure], percent ? formatPoints : format)), value: difference,
    },
  ];
}

export const SECTOR: FileColumn<WidgetRow> = { label: "Sector", fileLabel: "Sector", text: (row) => row.positions[0].sector, value: (row) => row.positions[0].sector };

export function columnsOf({ group, measure, width }: PortfolioWidget, sides: Side[]): FileColumn<WidgetRow>[] {
  if (sides.length > 1) return [...(group === "company" ? [SECTOR] : []), ...comparedColumns(group, measure, sides)];
  const figures = (...measures: Measure[]) => measureColumns(group, measures);
  switch (group) {
    case "company":
      return [SECTOR, ...figures("weight", measure === "weight" ? "esg" : measure)];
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

/** A column for each measure of the one portfolio. */
export function measureColumns(group: Group, measures: Measure[]): FileColumn<WidgetRow>[] {
  return [...new Set(measures)].map((id) => {
    const { label, fileLabel, format, percent } = measureText(group, id);
    const value = (row: WidgetRow) => row.figures[id];
    return { label, fileLabel, figure: true, text: (row) => format(value(row)), value: (row) => (percent ? inPercent(value(row)) : value(row)) };
  });
}

/** 0.07 as 7, without the noise of binary fractions. */
export const inPercent = (share: number | null) => (share === null ? null : Number((share * 100).toFixed(6)));

/** What a widget shows, on the screen and in a file. */
export type Content = {
  subtitle: string;
  figure: Figure;
  /** What a row is; the head of the first column. */
  name: string;
  rows: WidgetRow[];
  columns: FileColumn<WidgetRow>[];
  /** What its settings offer. */
  offer: Offer;
  measures: Measure[];
  /** What the series are when things are compared; it takes the place of a split. */
  comparedBy?: string;
  onOpen?: (row: WidgetRow) => void;
  note?: string;
};
export const COMPARED_BY = "The two portfolios";

export function contentOf(sides: Side[], widget: PortfolioWidget, onOpen?: OpenRow, rows = rowsOf(sides, widget)): Content {
  const { group } = widget;
  return {
    subtitle: subtitleWith(sides, widget),
    figure: figureOf(sides, widget, onOpen, rows),
    name: GROUPS[group].label,
    rows,
    columns: columnsOf(widget, sides),
    offer: offerOf(group, sides.length),
    measures: measuresFor(widget),
    comparedBy: sides.length > 1 ? COMPARED_BY : undefined,
    onOpen: onOpen && OPENS.includes(group) ? (row) => onOpen(group, row) : undefined,
  };
}
