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

/** Titles the screen completes with what is shown: `2,410 proposals, …`, `Share against management by region`. */
export const TITLE = { proposals: "Proposals", gap: "Share against management" };

const keyFigures = () => special("key_figures", "Key figures", 6);
const breaches = () => special("breaches", "Who repeatedly breaches our guidelines", 6);
const repeats = (more: Partial<Widget> = {}) => special("repeats", "Repeat cases", 3, more);
const timeline = () => special("timeline", "Votes against, linked across meetings", 6);
const agenda = () => special("agenda", "Agenda and votes", 6);
const proposals = () => special("proposals", TITLE.proposals, 6);
const gap = () => special("gap", TITLE.gap, 6);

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
  proposals: {
    "Proposal list": () => [proposals()],
    "List with charts": () => [
      keyFigures(),
      chart("For and against by category", "category", "diverging", { then_by: "vote" }),
      chart("Items by year", "year", "bar"),
      proposals(),
    ],
  },
  company: {
    "Company profile": () => [
      keyFigures(),
      special("against_by_year", "Against management by year", 3),
      special("by_category", "What we voted against", 3),
      special("by_year", "How we voted by year", 3),
      special("by_pillar", "E, S and G", 3),
      timeline(),
      special("peers", "Comparison with peers", 6),
      special("master_data", "Master data", 3),
      special("funds", "Funds that hold the share", 3),
      agenda(),
    ],
    "Votes against, linked across meetings": () => [
      timeline(),
      keyFigures(),
      chart("Share against, by subject", "area", "ranking", { measure: "against_pct" }),
      special("by_category", "What we voted against", 3),
      special("against_by_year", "Against management by year", 3),
      special("peers", "Comparison with peers", 3),
      agenda(),
    ],
  },
  benchmark: {
    "Full comparison": () => [
      special("how_to_read", "How to read this page", 6),
      gap(),
      special("over_the_years", "Over the years", 3),
      special("new_topics", "New topics on the agenda", 3),
    ],
    "Gaps only": () => [gap(), special("over_the_years", "Over the years", 6)],
  },
};

/** The special widgets a page offers beside the charts. */
export const SPECIAL: Partial<Record<Page, { kind: Kind; title: string }[]>> = {
  overview: [
    { kind: "key_figures", title: "Key figures" }, { kind: "repeats", title: "Repeat cases" }, { kind: "breaches", title: "Repeated breaches" },
    { kind: "vote_lines", title: "Vote lines" },
  ],
  proposals: [{ kind: "proposals", title: TITLE.proposals }, { kind: "key_figures", title: "Key figures" }],
  company: [
    { kind: "key_figures", title: "Key figures" }, { kind: "timeline", title: "Votes against, linked across meetings" }, { kind: "against_by_year", title: "Against management by year" },
    { kind: "by_category", title: "What we voted against" }, { kind: "by_year", title: "How we voted by year" }, { kind: "by_pillar", title: "E, S and G" },
    { kind: "peers", title: "Comparison with peers" }, { kind: "master_data", title: "Master data" }, { kind: "funds", title: "Funds that hold the share" }, { kind: "agenda", title: "Agenda and votes" },
  ],
  benchmark: [
    { kind: "gap", title: TITLE.gap }, { kind: "how_to_read", title: "How to read this page" }, { kind: "over_the_years", title: "Over the years" }, { kind: "new_topics", title: "New topics on the agenda" },
  ],
};
const TITLE_OF_KIND = Object.fromEntries(Object.values(SPECIAL).flat().map((s) => [s.kind, s.title])) as Partial<Record<Kind, string>>;

const WIDTHS: Width[] = [2, 3, 4, 6];
const NARROWEST: Partial<Record<Kind, Width>> = { key_figures: 3, vote_lines: 4, timeline: 4, agenda: 4, proposals: 4, how_to_read: 3, gap: 3 };
export const widthsOf = (kind: Kind) => WIDTHS.filter((w) => w >= (NARROWEST[kind] ?? 2));
const CHART_OR_TABLE: Kind[] = ["chart", "repeats", "breaches", "against_by_year", "by_category", "by_year", "by_pillar", "timeline", "peers", "gap", "over_the_years", "new_topics"];
/** Whether a widget can be a chart or a table. */
export const hasChart = (kind: Kind) => CHART_OR_TABLE.includes(kind);
/** Whether its chart can be drawn as another type. */
export const hasChartTypes = (kind: Kind) => kind === "chart" || kind === "repeats" || kind === "breaches";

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
export function subtitle(w: Widget, ofCompany = false): string {
  switch (w.kind) {
    case "key_figures": return ofCompany ? "This company in the selected years" : "The votes in the selection above";
    case "vote_lines": return "Ten rows visible, the rest scrolls inside";
    case "repeats": return "The same item, voted against at two or more meetings of a company. All years";
    case "breaches":
      return w.measure === "meetings" && !w.table
        ? "Number of companies voted against in two or more years"
        : "Companies we voted against under the same guideline in two or more years";
    case "timeline": return w.table ? "Every item we voted against, with its reason" : "Our votes against management at each meeting, the newest on the right. All years";
    case "against_by_year": return "This company, its sector in the region, and all our votes";
    case "by_category": return "Items per category, against and not against";
    case "by_year": return "Votes for, against management and other votes. All years";
    case "by_pillar": return "Items per pillar, against and not against";
    case "peers": return "Share against management in the same sector and region";
    case "master_data": return "What the data holds about this company";
    case "funds": return "Years in which each fund voted at a meeting";
    case "proposals": return "Click a row for its details, a column name to sort";
    case "how_to_read": return "What is compared, how to read it and what to do with it";
    case "gap": return "The widest gap first. Click a row to go into it";
    case "over_the_years": return "Share against management in this selection. All years";
    case "new_topics": return "Our own votes, items per topic and year, found by key words. All years";
    case "agenda": return "One meeting at a time, in agenda order. Click a row for the details of an item";
    default:
  }
  if (w.more.length) return `Several measures by ${inText(w.group_by)}, each on its own scale`;
  const measure = w.chart === "diverging" ? "Share of votes cast" : w.chart === "scatter" ? "Items voted and share against" : MEASURES[w.measure].label;
  return `${measure} by ${inText(w.group_by)}${w.then_by && w.chart !== "diverging" ? ` and ${inText(w.then_by)}` : ""}`;
}

const FOR_THE_SCREEN: Kind[] = ["key_figures", "vote_lines", "proposals", "gap", "agenda"];
/** The same line in a file, where nothing can be clicked; it stands beside the chart and the table at once. */
export const fileSubtitle = (w: Widget, ofCompany: boolean) => (FOR_THE_SCREEN.includes(w.kind) ? "" : subtitle({ ...w, table: hasChart(w.kind) && w.kind !== "chart" }, ofCompany).replace(/\.? All years$/, ""));
/** Whether a widget shows every year, whichever is chosen. */
export const everyYearIn = (kind: Kind) => ["timeline", "against_by_year", "by_year", "peers", "funds", "repeats", "breaches", "over_the_years", "new_topics"].includes(kind);

export const newWidget = (page: Page): Widget => (page === "company" ? chart("Votes by proposal category", "category", "ranking") : chart("Votes by sector", "sector", "ranking"));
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

/** What a chart of the page can be grouped by; all votes of one company share its name, sector and country. */
const ONE_COMPANY: Dimension[] = ["company", "sector", "region", "country"];
export const dimensionsOf = (page: Page) => (Object.keys(DIMENSIONS) as Dimension[]).filter((d) => d !== "source" && !(page === "company" && ONE_COMPANY.includes(d)));
