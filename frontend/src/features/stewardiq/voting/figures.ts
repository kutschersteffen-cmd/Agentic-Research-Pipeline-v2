import type { Dot, Figure, FigureRow, WidgetChartType } from "../../../components/charts/widget/figure";
import { fold, totals, type Counts, type Dimension, type Group, type Selected } from "./cube";
import { overTime, type Widget } from "./layouts";
import { MEASURES, addsUp, formatOf, type Measure } from "./measures";
import { DIMENSIONS, count, percent, type NameOf } from "./names";

/** Turns the selected votes into what a widget draws, as a chart or as a table. */

const MOST = 12;
const MOST_IN_TABLE = 200;
/** A company needs this many items to be ranked, so that one vote does not make 100 %. */
const RANKED_FROM = 20;

/** Votes have fixed colours, so For and Against look the same in every chart. */
const VOTE_ORDER = ["for", "against", "one_year", "withhold", "do_not_vote", "abstain"];
const voteColor = (key: string) => { const i = VOTE_ORDER.indexOf(key); return i < 0 ? 2 : i; };

const inOrder = new Intl.Collator("en", { numeric: true }).compare; // far faster than localeCompare with options, called per pair
const byKey = (a: Group, b: Group) => inOrder(a.keys[0], b.keys[0]);

/** The groups of a widget in the order they are shown: time runs forward, companies by their share against, all others by size. */
function groupsOf(selected: Selected, dimension: Dimension): Group[] {
  const groups = fold(selected, [dimension]);
  if (overTime(dimension)) return groups.sort(byKey);
  if (dimension === "company") {
    const ranked = groups.filter((g) => g.counts.items >= RANKED_FROM);
    const share = (c: Counts) => c.against / c.items;
    return (ranked.length ? ranked : groups).sort((a, b) => share(b.counts) - share(a.counts) || b.counts.items - a.counts.items || byKey(a, b));
  }
  return groups.sort((a, b) => b.counts.items - a.counts.items || byKey(a, b));
}

export type Table = { columns: string[]; rows: { key: string; cells: string[] }[]; note?: string };
export type Drawn = { figure: Figure; chart: WidgetChartType; note?: string };

const largestNote = (shown: number, of: number) => (of > shown ? `Shown: the ${count(shown)} largest of ${count(of)}.` : "");
function noteOf(w: Widget, shown: number, of: number): string | undefined {
  const parts = [
    w.group_by === "company" ? `Companies with at least ${RANKED_FROM} items, the highest share against first.` : largestNote(shown, of),
    w.group_by === "category" || w.then_by === "category" ? "An item with several categories counts in each." : "",
  ];
  return parts.filter(Boolean).join(" ") || undefined;
}

/** The votes of both groupings as rows and series. */
function crossed(w: Widget & { then_by: Dimension }, selected: Selected, names: NameOf, most: number) {
  const pairs = fold(selected, [w.group_by, w.then_by]);
  const cells = new Map(pairs.map((p) => [p.keys.join("\u0001"), p.counts]));
  const all = groupsOf(selected, w.group_by);
  const groups = all.slice(0, most);
  const sizes = new Map<string, number>();
  for (const p of pairs) sizes.set(p.keys[1], (sizes.get(p.keys[1]) ?? 0) + p.counts.items);
  const order = w.then_by === "vote" ? (a: string, b: string) => voteColor(a) - voteColor(b)
    : overTime(w.then_by) ? inOrder
    : (a: string, b: string) => sizes.get(b)! - sizes.get(a)!;
  const splits = [...sizes.keys()].sort(order);
  return {
    of: all.length,
    groups,
    series: splits.map((key, i) => ({ key, name: names(w.then_by, key), color: w.then_by === "vote" ? voteColor(key) : Math.min(i, 5) })),
    at: (group: Group, split: string) => cells.get(`${group.keys[0]}\u0001${split}`),
  };
}

const splitWidget = (w: Widget): w is Widget & { then_by: Dimension } => w.then_by !== null;

type RowOf = (group: Group, values: (number | null)[], more?: Partial<FigureRow>) => FigureRow;

/** `onOpen`: what a click on a group does. */
export function drawingOf(w: Widget, selected: Selected, names: NameOf, onOpen?: (key: string) => void): Drawn {
  const row: RowOf = (g, values, more) => ({ key: g.keys[0], label: names(w.group_by, g.keys[0]), values, ...(onOpen && { onOpen: () => onOpen(g.keys[0]) }), ...more });
  if (w.chart === "diverging") return forAndAgainst(w, selected, row);
  if (splitWidget(w)) return split(w, selected, names, row);
  return w.more.length ? sideBySide(w, selected, row) : plain(w, selected, row);
}

function forAndAgainst(w: Widget, selected: Selected, row: RowOf): Drawn {
  const found = groupsOf(selected, w.group_by);
  const groups = found.slice(0, MOST);
  const refused = refusals(w.group_by, selected);
  const share = (part: number, c: Counts) => (c.cast ? (100 * part) / c.cast : null);
  return {
    chart: "diverging", note: noteOf(w, groups.length, found.length),
    figure: {
      title: w.title, format: percent, compared: true, series: [{ name: "Against or withheld", color: 1 }, { name: "For", color: 0 }],
      rows: groups.map((g) => row(g, [share(refused.get(g.keys[0]) ?? 0, g.counts), share(g.counts.for, g.counts)])),
    },
  };
}

function split(w: Widget & { then_by: Dimension }, selected: Selected, names: NameOf, row: RowOf): Drawn {
  const all = totals(selected);
  const rule = MEASURES[w.measure];
  const { groups, series, at, of } = crossed(w, selected, names, w.chart === "heatmap" ? 15 : MOST);
  const value = (c: Counts | undefined) => (c ? rule.of(c, all) : rule.percent ? null : 0);
  return {
    chart: w.chart, note: noteOf(w, groups.length, of),
    figure: {
      title: w.title, format: formatOf(w.measure), additive: addsUp(w.measure, [w.group_by, w.then_by]), share: w.measure === "share_pct",
      overTime: overTime(w.group_by) && (w.chart === "heatmap" || w.chart === "small"),
      series, rows: groups.map((g) => row(g, series.map((s) => value(at(g, s.key))))),
    },
  };
}

/** The groups a chart shows, by the size of the measure where they are not years or months. */
function ranked(w: Widget, selected: Selected, most: number) {
  const all = totals(selected);
  const found = groupsOf(selected, w.group_by);
  const shown = found.slice(0, most);
  const value = (g: Group, measure = w.measure) => MEASURES[measure].of(g.counts, all);
  return { found, value, groups: overTime(w.group_by) ? shown : shown.sort((a, b) => (value(b) ?? 0) - (value(a) ?? 0)) };
}

/** Several measures, each on its own scale. */
function sideBySide(w: Widget, selected: Selected, row: RowOf): Drawn {
  const { found, groups, value } = ranked(w, selected, MOST);
  const measures: Measure[] = [w.measure, ...w.more];
  return {
    chart: "ranking", note: noteOf(w, groups.length, found.length),
    figure: {
      title: w.title, format: count, ownScales: true, rows: groups.map((g) => row(g, measures.map((m) => value(g, m)))),
      series: measures.map((m) => ({ name: MEASURES[m].short ?? MEASURES[m].label, color: m === "against_pct" || m === "against_management" ? 1 : 0, format: formatOf(m) })),
    },
  };
}

function plain(w: Widget, selected: Selected, row: RowOf): Drawn {
  const inParts = ["donut", "waffle", "treemap"].includes(w.chart); // the parts make up a whole, so none is left out
  const { found, groups, value } = ranked(w, selected, inParts ? Infinity : MOST);
  return {
    chart: w.chart, note: noteOf(w, groups.length, found.length),
    figure: {
      title: w.title, format: formatOf(w.measure), additive: addsUp(w.measure, [w.group_by]), share: w.measure === "share_pct",
      overTime: overTime(w.group_by) && ["bar", "line"].includes(w.chart),
      series: [{ name: MEASURES[w.measure].label, color: 0 }],
      rows: groups.map((g) => row(g, [value(g)], { dots: [dotOf(g.counts)], ...(w.group_by === "vote" && { color: voteColor(g.keys[0]) }) })),
      ...(w.chart === "scatter" && { scatter: scatterText(found) }),
    },
  };
}

/** How many items of each group we voted against or withheld on. */
function refusals(dimension: Dimension, selected: Selected): Map<string, number> {
  const refused = new Map<string, number>();
  for (const { keys, counts } of fold(selected, [dimension, "vote"])) {
    if (keys[1] === "against" || keys[1] === "withhold") refused.set(keys[0], (refused.get(keys[0]) ?? 0) + counts.items);
  }
  return refused;
}

/** Items across on a scale of 10, 100, 1,000: groups differ in size by a factor of a thousand. */
const dotOf = (c: Counts): Dot => ({ x: Math.log10(c.items), y: (100 * c.against) / c.items, size: c.items });
function scatterText(groups: Group[]): Figure["scatter"] {
  const highest = Math.max(10, ...groups.map((g) => dotOf(g.counts).y!));
  return {
    across: "Items voted", note: "Upwards: share against management. Size of the dot: number of items.", empty: "No votes in this selection.",
    formatX: (x) => count(10 ** x), formatY: (y) => `${count(y)}%`, top: Math.ceil(highest / 20) * 20,
    tip: (dot) => `${count(dot.size)} items\n${percent(dot.y!)} against management`,
  };
}

const COUNTED: Measure[] = ["meetings", "items", "against_management", "against_pct"];
/** Every group as a row, with the figures behind the chart; a widget of a third of the width has room for two of them. */
export function tableOf(w: Widget, selected: Selected, names: NameOf): Table {
  const all = totals(selected);
  const first = DIMENSIONS[w.group_by];
  const text = (m: Measure, c: Counts | undefined) => { const v = c && MEASURES[m].of(c, all); return v === undefined || v === null ? "–" : formatOf(m)(v); };
  if (splitWidget(w)) {
    const { groups, series, at, of } = crossed(w, selected, names, MOST_IN_TABLE);
    return {
      columns: [first, ...series.map((s) => s.name)], note: noteOf(w, groups.length, of),
      rows: groups.map((g) => ({ key: g.keys[0], cells: [names(w.group_by, g.keys[0]), ...series.map((s) => text(w.measure, at(g, s.key)))] })),
    };
  }
  const found = groupsOf(selected, w.group_by);
  const groups = found.slice(0, MOST_IN_TABLE);
  const narrow = w.size === 2;
  const counted = narrow ? [w.measure, "against_pct" as const] : [...COUNTED, w.measure];
  const measures = w.more.length ? [w.measure, ...w.more] : [...new Set(counted)];
  const head = (m: Measure) => (narrow && MEASURES[m].short) || MEASURES[m].label;
  return {
    columns: [first, ...measures.map(head)], note: noteOf(w, groups.length, found.length),
    rows: groups.map((g) => ({ key: g.keys[0], cells: [names(w.group_by, g.keys[0]), ...measures.map((m) => text(m, g.counts))] })),
  };
}
