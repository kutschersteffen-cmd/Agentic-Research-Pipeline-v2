import { WIDGET_CHARTS, showsSplit, type WidgetChartType } from "../../../components/charts/widget/figure";
import type { S } from "../../../types";
import type { Dimension } from "./cube";
import { DIMENSIONS, inText } from "./names";
import { MEASURES, type Measure } from "./measures";

/** The widgets of a page and the ready-made layouts. An own layout is a document of the same shape on the server. */

export type Page = "overview" | "proposals" | "company" | "benchmark";
export type SavedWidget = S["Widget"];
export type Kind = SavedWidget["kind"];
type Width = SavedWidget["size"];
/** A widget on the screen: the stored fields and an id of its own, so that moving and editing keep it apart from its copy. */
export type Widget = Omit<SavedWidget, "group_by" | "then_by" | "chart" | "filters"> & {
  id: string;
  group_by: Dimension;
  then_by: Dimension | null;
  chart: WidgetChartType;
  filters?: SavedWidget["filters"];
};

let made = 0;
const newId = () => `w${(made += 1)}`;

const blank = { more: [], hide: [], table: false, measure: "items" as Measure, then_by: null };
export function chart(title: string, group_by: Dimension, type: WidgetChartType, more: Partial<Widget> = {}): Widget {
  return { ...blank, id: newId(), kind: "chart", size: 3, title, group_by, chart: type, ...more };
}
function special(kind: Kind, title: string, size: Width, more: Partial<Widget> = {}): Widget {
  return { ...blank, id: newId(), kind, size, title, group_by: "company", chart: "ranking", ...more };
}

const keyFigures = () => special("key_figures", "Key figures", 6);
const breaches = () => special("breaches", "Who repeatedly breaches our guidelines", 6);
const repeats = (more: Partial<Widget> = {}) => special("repeats", "Repeat cases", 3, more);

export const READY_MADE: Record<Page, Record<string, () => Widget[]>> = {
  overview: {
    Overview: () => [
      keyFigures(),
      chart("How much we vote", "year", "bar", { measure: "meetings", size: 2 }),
      chart("Proxy season", "month", "line", { size: 2 }),
      chart("How we voted", "vote", "donut", { size: 2 }),
      chart("Where we vote against management", "category", "ranking", { measure: "against_pct" }),
      chart("For and against by region", "region", "diverging", { then_by: "vote" }),
      chart("Dissent by category and year", "category", "heatmap", { then_by: "year", measure: "against_pct" }),
      chart("Largest markets", "country", "lollipop"),
      chart("E, S and G", "pillar", "donut", { size: 2 }),
      chart("Management and shareholder proposals", "proponent", "diverging", { then_by: "vote", size: 2 }),
      chart("Fund votes per year", "year", "bar", { measure: "fund_votes", size: 2 }),
      chart("Our funds compared", "fund", "ranking", { measure: "meetings", more: ["for_pct", "against_pct"] }),
      repeats(),
      breaches(),
      special("vote_lines", "Vote lines", 6),
    ],
    "Governance dissent": () => [
      keyFigures(),
      chart("Share against, by region", "region", "ranking", { measure: "against_pct" }),
      chart("Share against, by sector", "sector", "lollipop", { measure: "against_pct" }),
      chart("Most dissented companies", "company", "ranking", { measure: "against_pct", size: 6 }),
      chart("Sector and region", "sector", "heatmap", { then_by: "region", measure: "against_pct", size: 6 }),
      chart("Share against, by country", "country", "ranking", { measure: "against_pct" }),
      chart("Share against, by subject", "area", "ranking", { measure: "against_pct", more: ["items"] }),
      repeats({ size: 6, table: true }),
    ],
    "Funds and markets": () => [
      keyFigures(),
      chart("Items by fund", "fund", "ranking"),
      chart("Share against, by fund", "fund", "lollipop", { measure: "against_pct" }),
      chart("Markets", "country", "treemap", { size: 6 }),
      chart("Meeting types", "meeting_type", "bar"),
      chart("Region by year", "region", "small", { then_by: "year" }),
      chart("Our funds compared", "fund", "ranking", { size: 6, measure: "meetings", more: ["items", "for_pct", "against_pct"] }),
      chart("Fund votes per year", "year", "bar", { measure: "fund_votes" }),
      chart("Share against, by legal entity", "legal_entity", "ranking", { measure: "against_pct" }),
    ],
    "Repeated guideline breaches": () => [
      keyFigures(),
      breaches(),
      special("breaches", "Guidelines with repeated breaches", 3, { measure: "meetings" }),
      chart("Votes against, by policy guideline", "guideline", "ranking", { measure: "against_management" }),
      chart("Share against, by subject", "area", "ranking", { measure: "against_pct" }),
      special("breaches", "All repeated breaches", 6, { table: true }),
    ],
    "E, S and G": () => [
      keyFigures(),
      chart("E, S and G", "pillar", "donut", { size: 2 }),
      chart("For and against", "pillar", "diverging", { then_by: "vote", size: 2 }),
      chart("Shareholder proposals by pillar", "pillar", "stacked", { then_by: "proponent", size: 2 }),
      chart("Share against by pillar and region", "region", "heatmap", { then_by: "pillar", measure: "against_pct" }),
      chart("New topics on the agenda", "topic", "heatmap", { then_by: "year" }),
      chart("Pillars by meetings, support and dissent", "pillar", "ranking", { size: 6, measure: "meetings", more: ["items", "for_pct", "against_pct"] }),
    ],
    "Proposal categories": () => [
      keyFigures(),
      chart("What is on the ballot", "category", "treemap", { size: 6 }),
      chart("One square per 1 % of items", "category", "waffle"),
      chart("Volume and dissent", "category", "scatter"),
      chart("Categories by region", "category", "stacked", { then_by: "region", size: 6 }),
    ],
  },
  proposals: {},
  company: {},
  benchmark: {},
};

/** The special widgets a page offers beside the charts. */
export const SPECIAL: Partial<Record<Page, { kind: Kind; title: string }[]>> = {
  overview: [
    { kind: "key_figures", title: "Key figures" }, { kind: "repeats", title: "Repeat cases" }, { kind: "breaches", title: "Repeated breaches" },
    { kind: "vote_lines", title: "Vote lines" },
  ],
};
const TITLE_OF_KIND = Object.fromEntries(Object.values(SPECIAL).flat().map((s) => [s.kind, s.title])) as Partial<Record<Kind, string>>;

const WIDTHS: Width[] = [2, 3, 4, 6];
const NARROWEST: Partial<Record<Kind, Width>> = { key_figures: 3, vote_lines: 4 };
export const widthsOf = (kind: Kind) => WIDTHS.filter((w) => w >= (NARROWEST[kind] ?? 2));
/** Whether a widget can be a chart or a table. */
export const hasChart = (kind: Kind) => kind === "chart" || kind === "repeats" || kind === "breaches";

const SPLITS: Dimension[] = ["year", "region", "vote", "pillar", "proponent", "meeting_type"];
/** What the groups of a dimension can be split by; a ranking of companies is not split. */
export const splitsOf = (group: Dimension) => (group === "company" ? [] : SPLITS.filter((d) => d !== group));
export const overTime = (d: Dimension) => d === "year" || d === "month";

/** Why a chart type does not fit the widget, or null when it does. */
export function whyNotHere(type: WidgetChartType, w: Pick<Widget, "kind" | "group_by" | "measure">): string | null {
  if (w.kind !== "chart") return type === "ranking" ? null : "This widget is always a ranking";
  if (type === "line" && !overTime(w.group_by)) return "For figures over time";
  if ((showsSplit(type) || type === "diverging") && !splitsOf(w.group_by).length) return "Needs a dimension that can be split";
  if (type === "diverging" && !splitsOf(w.group_by).includes("vote")) return "Needs a dimension that can be split by vote";
  return null;
}

const PARTS: WidgetChartType[] = ["donut", "waffle", "treemap", "stacked"];
const isShare = (m: Measure) => m === "against_pct" || m === "for_pct";

/** The widget after a change, with everything else fitted to it: a split needs a chart that shows one, a chart of parts needs a measure
 * that adds up, and further measures stand beside a ranking only. */
export function changed(before: Widget, change: Partial<Widget>): Widget {
  const w = { ...before, ...change };
  if (w.kind !== "chart") return { ...w, then_by: null, more: [], size: Math.max(w.size, widthsOf(w.kind)[0]) as Width };
  if (change.group_by === "company" && !isShare(w.measure)) w.measure = "against_pct";
  if (w.then_by && !splitsOf(w.group_by).includes(w.then_by)) w.then_by = null;
  if (change.more?.length) return { ...w, then_by: null, chart: "ranking", table: false, size: Math.max(w.size, 3) as Width };

  const split = showsSplit(w.chart) || w.chart === "diverging";
  if (change.chart) {
    if (change.chart === "diverging") w.then_by = "vote";
    else if (split) w.then_by ??= splitsOf(w.group_by)[0] ?? null;
    else w.then_by = null;
  } else if (w.then_by && !split) w.chart = w.then_by === "vote" ? "stacked" : "heatmap";
  else if (!w.then_by && split) w.chart = overTime(w.group_by) ? "bar" : "ranking";
  if (w.chart === "diverging" && w.then_by !== "vote") w.chart = "heatmap";
  if (w.chart === "line" && !overTime(w.group_by)) w.chart = "ranking";

  const partsOfAShare = PARTS.includes(w.chart) && isShare(w.measure);
  if (partsOfAShare && change.chart) w.measure = "items";
  else if (partsOfAShare) w.chart = w.then_by ? "heatmap" : "ranking";
  if (w.then_by === "vote" && isShare(w.measure)) w.measure = "items"; // of the votes against, every one is against
  if (w.then_by || (change.chart && change.chart !== "ranking")) w.more = [];
  return w;
}

/** The title of a new widget, until the person writes one. */
export function suggestedTitle(w: Widget): string {
  if (w.kind !== "chart") return TITLE_OF_KIND[w.kind] ?? "";
  const measure = w.measure === "against_pct" ? "Share against" : w.measure === "items" ? "Votes" : MEASURES[w.measure].label;
  return `${measure} by ${inText(w.group_by)}`;
}

/** One line under the title: what the widget shows. */
export function subtitle(w: Widget): string {
  switch (w.kind) {
    case "key_figures": return "The votes in the selection above";
    case "vote_lines": return "Ten rows visible, the rest scrolls inside";
    case "repeats": return "The same item, voted against at two or more meetings of a company. All years";
    case "breaches":
      return w.measure === "meetings" && !w.table
        ? "Number of companies voted against in two or more years"
        : "Companies we voted against under the same guideline in two or more years";
    default:
  }
  if (w.more.length) return `Several measures by ${inText(w.group_by)}, each on its own scale`;
  const measure = w.chart === "diverging" ? "Share of votes cast" : w.chart === "scatter" ? "Items voted and share against" : MEASURES[w.measure].label;
  return `${measure} by ${inText(w.group_by)}${w.then_by && w.chart !== "diverging" ? ` and ${inText(w.then_by)}` : ""}`;
}

export const newWidget = (): Widget => chart("Votes by sector", "sector", "ranking");
export const copyOf = (w: Widget): Widget => ({ ...w, id: newId() });

const chartIds = WIDGET_CHARTS.map((c) => c.id) as string[];
/** A stored widget on the screen. One from before the pages can be a table without a chart type. */
export function fromSaved(w: SavedWidget): Widget {
  const known = chartIds.includes(w.chart);
  return { ...w, id: newId(), group_by: w.group_by ?? "company", then_by: w.then_by ?? null, chart: known ? (w.chart as WidgetChartType) : "ranking", table: w.table || !known };
}
const SPECIAL_HAS_NO_GROUP = { group_by: null, then_by: null };
export function toSaved({ id: _, filters, ...w }: Widget): Omit<SavedWidget, "filters"> & Partial<Pick<SavedWidget, "filters">> {
  return { ...w, ...(w.kind === "chart" ? {} : SPECIAL_HAS_NO_GROUP), ...(filters && { filters }) };
}

export const DIMENSION_CHOICES = (Object.keys(DIMENSIONS) as Dimension[]).filter((d) => d !== "source");
