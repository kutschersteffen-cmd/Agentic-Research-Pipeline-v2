/** What a widget draws, and which chart types can draw it. Plain data: nothing here knows about portfolios or votes. */

export const WIDGET_CHARTS = [
  { id: "bar", label: "Bars", icon: "M3 22V12h6v10zM13 22V4h6v18zM23 22V9h6v13z" },
  { id: "line", label: "Line", icon: "M3 18l8-8 8 5 10-11" },
  { id: "ranking", label: "Ranking", icon: "M3 4h26v4H3zM3 11h18v4H3zM3 18h10v4H3z" },
  { id: "lollipop", label: "Lollipop", icon: "M3 6h20M3 13h13M3 20h7" },
  { id: "donut", label: "Donut", icon: "M16 3a9 9 0 1 0 .1 0M16 8a4 4 0 1 1-.1 0" },
  { id: "waffle", label: "Waffle", icon: "M5 3h5v5H5zM13 3h5v5h-5zM21 3h5v5h-5zM5 11h5v5H5zM13 11h5v5h-5zM21 11h5v5h-5z" },
  { id: "treemap", label: "Treemap", icon: "M3 3h14v18H3zM19 3h10v10H19zM19 15h10v6H19z" },
  { id: "scatter", label: "Scatter", icon: "M6 18h.1M12 12h.1M18 15h.1M23 7h.1M27 10h.1" },
  { id: "stacked", label: "100 % stacked", icon: "M3 4h26v5H3zM15 4v5M3 14h26v5H3zM21 14v5" },
  { id: "heatmap", label: "Heat map", icon: "M3 3h26v18H3zM12 3v18M20 3v18M3 9h26M3 15h26" },
  { id: "small", label: "Small multiples", icon: "M4 10V5M8 10V3M12 10V7M20 10V4M24 10V6M28 10V3M4 21v-4M8 21v-6M12 21v-3M20 21v-5M24 21v-7M28 21v-4" },
  { id: "diverging", label: "Diverging", icon: "M16 2v20M16 5H7M16 5h11M16 12h-5M16 12h13M16 19H5M16 19h8" },
] as const;
export type WidgetChartType = (typeof WIDGET_CHARTS)[number]["id"];

/** One dot of a scatter chart; a dot without `x` or `y` is not drawn. */
export type Dot = { x: number | null; y: number | null; size: number };

export type FigureRow = {
  /** Tells rows apart; two companies can have the same name. */
  key: string;
  label: string;
  /** One value per series. A missing fact is null: it leaves a gap or a dash, never a zero. */
  values: (number | null)[];
  /** One dot per series, for the scatter chart. */
  dots?: (Dot | null)[];
  /** The index of a palette colour for this row, as a part of a whole or in a ranking; without it parts take the colours in order. */
  color?: number;
  /** The words that stand for each value instead of `format(value)`, where a number would hide that facts are missing ("1 of 3"). */
  text?: (string | null)[];
  /** What the first value should reach: a line across the bar and "6 of 8". Only a ranking draws it. */
  target?: number;
  /** Makes the row, bar or box a button. */
  onOpen?: () => void;
};

export type Figure = {
  /** The name of the drawing for screen readers. */
  title: string;
  /** In the order they are drawn, the largest first unless `ordered`. */
  rows: FigureRow[];
  /** The labels have an order of their own (grades, months), so parts of a whole are not sorted by size. */
  ordered?: boolean;
  /** `color` is the index of a palette colour; `format` is for series that each have their own scale. */
  series: { name: string; color: number; format?: (value: number) => string; /** A line of dashes without dots or numbers, for example a target. */ dashed?: boolean }[];
  format: (value: number) => string;
  /** What stands on a narrow bar instead, for example without the decimal. */
  short?: (value: number) => string;
  /** The values add up to a whole, so a zero is nothing to draw and small parts become `Other`. */
  additive?: boolean;
  /** The values are shares of one whole already, so a donut has no total to show. */
  share?: boolean;
  /** The end of the value axis when it is fixed, for example 10 for a score of 10. */
  max?: number;
  /** The most rows a chart with one line per row draws (12 unless given). */
  limit?: number;
  /** The series are things laid side by side (two portfolios), not a second grouping of the rows. */
  compared?: boolean;
  /** The series are different measures of the rows (meetings, a share): always drawn side by side, each on its own scale. */
  ownScales?: boolean;
  /** The rows are points in time. */
  overTime?: boolean;
  scatter?: ScatterText;
};
type ScatterText = {
  across: string;
  note: string;
  empty: string;
  formatY: (v: number) => string;
  /** What stands at a whole number of the horizontal axis; the number itself unless given. */
  formatX?: (v: number) => string;
  /** The end of the vertical axis; the next full hundred unless given. */
  top?: number;
  tip: (dot: Dot) => string;
};

/** What a widget could show with any of its measures; it decides which chart types can be chosen. */
export type Offer = {
  /** How many things are compared; 1 without a comparison. */
  compared: number;
  overTime?: boolean;
  /** At least one measure adds up to a whole. */
  additive?: boolean;
  /** The rows can be split by a second grouping. */
  splits?: boolean;
  dots?: boolean;
};

const OVER_TIME: WidgetChartType[] = ["line", "bar", "heatmap", "small"];
const PARTS: WidgetChartType[] = ["donut", "waffle", "treemap", "stacked"];
const ONE_WHOLE_EACH: WidgetChartType[] = ["donut", "waffle", "treemap"];
const SPLIT: WidgetChartType[] = ["stacked", "heatmap", "small"];

export const showsParts = (type: WidgetChartType) => PARTS.includes(type);
export const showsSplit = (type: WidgetChartType) => SPLIT.includes(type);

/** Why a chart type cannot be chosen, or null when it can. */
export function whyNot(type: WidgetChartType, offer: Offer): string | null {
  const other = "Not for this figure";
  if (offer.overTime) return OVER_TIME.includes(type) ? null : other;
  if (type === "line") return "For figures over time";
  if (type === "diverging") return offer.compared === 2 ? null : "Needs a comparison";
  if (type === "scatter") return offer.dots && offer.compared <= 2 ? null : other;
  if (showsParts(type) && !offer.additive) return other;
  if (showsSplit(type) && offer.compared < 2 && !offer.splits) return "Needs a figure that can be split";
  if (ONE_WHOLE_EACH.includes(type) && offer.compared > 2) return other;
  return null;
}

/** The chart type to draw: the chosen one, or the plain one when it cannot show the figure (a comparison was taken away). */
export function drawable(type: WidgetChartType, figure: Figure): WidgetChartType {
  const { compared, overTime, additive, series, scatter } = figure;
  const offer = { compared: compared ? series.length : 1, overTime, additive, splits: !compared && series.length > 1, dots: !!scatter };
  if (whyNot(type, offer) === null) return type;
  return overTime ? "line" : "ranking";
}

export const ONE_LINE_PER_ROW: WidgetChartType[] = ["ranking", "lollipop", "bar", "diverging"];
const MOST_PARTS = 6;

export const sum = (values: (number | null)[]) => values.reduce<number>((a, v) => a + (v ?? 0), 0);

/** At most six rows: the first five and one with the rest, so the parts still add up to the whole. */
export function withOther(rows: FigureRow[]): FigureRow[] {
  if (rows.length <= MOST_PARTS) return rows;
  const rest = rows.slice(MOST_PARTS - 1);
  return [...rows.slice(0, MOST_PARTS - 1), { key: "other", label: `Other (${rest.length})`, values: rows[0].values.map((_, j) => sum(rest.map((r) => r.values[j]))) }];
}

/** The series of a figure that is split by a second grouping, from the parts of each row: at most six, the rest together as
 * `Other`. The largest come first, by their values, or by `sizes` when the values do not add up; those have no `Other`. */
export function splitSeries(rows: Record<string, number | null>[], sizes?: Record<string, number>[]): { names: string[]; values: (number | null)[][] } {
  const totals = new Map<string, number>();
  for (const parts of sizes ?? rows) for (const [name, value] of Object.entries(parts)) totals.set(name, (totals.get(name) ?? 0) + (value ?? 0));
  const all = [...totals].sort((a, b) => b[1] - a[1]).map(([name]) => name);
  const own = all.length > MOST_PARTS ? all.slice(0, MOST_PARTS - 1) : all;
  const rest = all.slice(own.length);
  if (sizes) return { names: own, values: rows.map((parts) => own.map((name) => parts[name] ?? null)) };
  const amount = (parts: Record<string, number | null>, names: string[]) => sum(names.map((name) => parts[name] ?? 0));
  return {
    names: rest.length ? [...own, `Other (${rest.length})`] : own,
    values: rows.map((parts) => [...own.map((name) => parts[name] ?? 0), ...(rest.length ? [amount(parts, rest)] : [])]),
  };
}

/** Rows become series and series become rows. */
export function turned({ rows, series }: Pick<Figure, "rows" | "series">): Pick<Figure, "rows" | "series"> {
  return {
    rows: series.map((s, j) => ({ key: `${j}`, label: s.name, values: rows.map((r) => r.values[j]) })),
    series: rows.map((r, i) => ({ name: r.label, color: Math.min(i, MOST_PARTS - 1) })),
  };
}

/** A value as it is written, with its target. */
export const written = (figure: Figure, row: FigureRow, j: number): string => {
  const own = row.text?.[j];
  if (own != null) return own;
  const v = row.values[j];
  return v === null ? "–" : figure.format(v) + (j === 0 && row.target !== undefined ? ` of ${figure.format(row.target)}` : "");
};

/** The figure as the chart type needs it: without empty rows, not too many of them, and turned where time runs across. */
export function asDrawn(type: WidgetChartType, figure: Figure): Figure {
  if (type === "scatter") return figure;
  if (figure.overTime) {
    if (showsSplit(type)) return { ...figure, ...turned(figure) };
    if (figure.series.length <= MOST_PARTS) return figure;
    const byFirst = turned(figure).rows.sort((a, b) => (b.values[0] ?? 0) - (a.values[0] ?? 0));
    return { ...figure, ...turned({ rows: withOther(byFirst), series: figure.rows.map((r) => ({ name: r.label, color: 0 })) }) };
  }
  const lines = ONE_LINE_PER_ROW.includes(type);
  const filled = figure.rows.filter((r) => (lines && (r.target !== undefined || r.text)) || r.values.some((v) => v !== null && (v !== 0 || !figure.additive)));
  return { ...figure, rows: lines ? filled.slice(0, figure.limit ?? 12) : filled };
}
