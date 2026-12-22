import { CHARTS, Chart as SharedChart, type ChartProps, type ChartRow, type ChartType } from "../../../components/charts/charts";
import { chartPng as sharedChartPng } from "../../../components/charts/chartPng";
import type { StatsRow } from "./votingStats";

/** The shared charts for the rows of `/votes/stats`: which figure they draw, how it reads and the colours of a vote. */

export { CHARTS, capOf, type ChartType } from "../../../components/charts/charts";

export const MEASURES = [
  { id: "items", label: "Items" },
  { id: "voted", label: "Voted" },
  { id: "against_management", label: "Against management" },
  { id: "against_pct", label: "Against %" },
  { id: "meetings", label: "Meetings" },
] as const;
export type Measure = (typeof MEASURES)[number]["id"];

/** The measures that add up across groups; a share of a percentage or of overlapping meeting counts means nothing. */
export const ADDITIVE: Measure[] = ["items", "voted", "against_management"];

const FOR = "#2E8B62";
const AGAINST = "#C0525A";
const count = (v: number) => v.toLocaleString("en-US");
const percent = (v: number) => `${v}%`;

type Drawing = Omit<ChartProps, "type">;

const itemsByAgainst = (rows: StatsRow[]): Drawing => ({
  rows: rows.map((r) => ({ label: r.key, values: [r.items, r.against_pct] })),
  name: "Items",
  series: ["Items", "Against %"],
  format: (v, i) => (i === 1 ? percent(v) : count(v)),
  tip: ({ label, values: [items, against] }) => `${label}: ${count(items)} items, ${percent(against)} against`,
});

const forVsAgainst = (rows: StatsRow[]): Drawing => ({
  rows: rows.map((r) => ({ label: r.key, values: [r.against_management, r.voted - r.against_management] })),
  name: "votes",
  series: ["Against management", "With management"],
  format: count,
  colors: [AGAINST, FOR],
});

/** One row per group with a value for each group of the second grouping; a missing pair counts as 0. */
function crossed(rows: StatsRow[], measure: Measure): { rows: ChartRow[]; series: string[] } {
  const series = [...new Set(rows.map((r) => r.key2 ?? ""))];
  const groups = new Map<string, number[]>();
  for (const r of rows) {
    const values = groups.get(r.key) ?? series.map(() => 0);
    values[series.indexOf(r.key2 ?? "")] = r[measure];
    groups.set(r.key, values);
  }
  return { rows: [...groups].map(([label, values]) => ({ label, values })), series };
}

function oneMeasure(type: ChartType, rows: StatsRow[], measure: Measure): Drawing {
  const chart = CHARTS.find((c) => c.id === type)!;
  const used = "additive" in chart && !ADDITIVE.includes(measure) ? "items" : measure;
  const data = "split" in chart && rows.some((r) => r.key2) ? crossed(rows, used) : { rows: rows.map((r) => ({ label: r.key, values: [r[used]] })) };
  return { ...data, name: MEASURES.find((m) => m.id === used)!.label, format: used === "against_pct" ? percent : count };
}

function voteChart(type: ChartType, rows: StatsRow[], measure: Measure): ChartProps {
  if (type === "treemap" || type === "scatter") return { type, ...itemsByAgainst(rows) };
  if (type === "diverging") return { type, ...forVsAgainst(rows) };
  return { type, ...oneMeasure(type, rows, measure) };
}

export function Chart({ type, rows, measure }: { type: ChartType; rows: StatsRow[]; measure: Measure }) {
  return <SharedChart {...voteChart(type, rows, measure)} />;
}

export const chartPng = (type: ChartType, rows: StatsRow[], measure: Measure) => sharedChartPng(voteChart(type, rows, measure));
