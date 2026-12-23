import { API_BASE, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { CHARTS } from "../../../components/charts/charts";
import { chartPng, type Measure } from "./voteCharts";
import { ALL_SOURCES, GROUP_LABELS, query, type Filters, type Group, type StatsRow } from "./votingStats";

// What this screen knows of a saved layout; the pages of Voting Analytics (S["Dashboard"]) know more.
export type WidgetFilters = Partial<S["WidgetFilters"]>;
export type Widget = Pick<S["Widget"], "title" | "measure" | "chart"> & { group_by: Group; then_by?: Group | null; filters: WidgetFilters };
export type Dashboard = Pick<S["Dashboard"], "id" | "title"> & { widgets: Widget[] };
export type ExportFormat = "xlsx" | "pptx" | "docx" | "pdf";

const DASHBOARDS = "/api/stewardship/voting/votes/dashboards";
const STATS = "/api/stewardship/voting/votes/stats";
const MEASURE_LABEL: Record<Measure, string> = { items: "Items", voted: "Voted", against_management: "Against management", against_pct: "Against %", meetings: "Meetings" };

export const dashboardKeys = {
  list: () => ["stewardiq", "vote-dashboards"] as const,
  one: (id: string) => ["stewardiq", "vote-dashboards", id] as const,
  widget: (w: Widget) => ["stewardiq", "vote-widget", w] as const,
};

/** The rows a widget draws: a chart shows at most 12 groups, a table 50, a second group at most 6. */
export function widgetRows(w: Widget) {
  const { filters } = w;
  const query = {
    group_by: w.group_by,
    then_by: w.then_by ?? undefined,
    then_limit: w.chart === "heatmap" ? 12 : 6,
    limit: w.chart === "table" ? 50 : w.chart === "heatmap" ? 40 : 12, // as on the Overview screen: a heat map draws every category and year
    year: filters.year?.length ? filters.year : undefined,
    company: filters.company?.length ? filters.company : undefined,
    category: filters.category?.length ? filters.category : undefined,
    country: filters.country?.length ? filters.country : undefined,
    region: filters.region?.length ? filters.region : undefined,
    sector: filters.sector?.length ? filters.sector : undefined,
    source: filters.source?.length ? filters.source : [ALL_SOURCES],
    proponent: filters.proponent?.length ? filters.proponent : undefined,
    fund: filters.fund?.length ? filters.fund : undefined,
    legal_entity: filters.legal_entity?.length ? filters.legal_entity : undefined,
    against_only: filters.against_only || undefined,
    q: filters.q || undefined,
  };
  return typedApi.GET(STATS, { params: { query } }).then((r) => unwrap(r).rows as StatsRow[]);
}

export const dashboardsApi = {
  list: () => typedApi.GET(DASHBOARDS).then((r) => unwrap(r)),
  get: (id: string) => typedApi.GET(`${DASHBOARDS}/{dashboard_id}`, { params: { path: { dashboard_id: id } } }).then((r) => unwrap(r) as Dashboard),
  put: (d: Dashboard) =>
    typedApi.PUT(`${DASHBOARDS}/{dashboard_id}`, { params: { path: { dashboard_id: d.id } }, body: { title: d.title, widgets: d.widgets } as S["DashboardIn"] }).then((r) => unwrap(r) as Dashboard),
  remove: (id: string) => typedApi.DELETE(`${DASHBOARDS}/{dashboard_id}`, { params: { path: { dashboard_id: id } } }).then((r) => unwrap(r)),
};

const cell = (n: number, key: keyof StatsRow) => (key === "against_pct" ? Math.round(n * 100) / 100 : n);

/** One widget as the table and the picture of an export: the table follows the screen's columns. */
async function exportWidget(w: Widget, rows?: StatsRow[]) {
  const data = rows ?? (await widgetRows(w));
  const chart = CHARTS.find((c) => c.id === w.chart);
  const columns = [GROUP_LABELS[w.group_by], ...(w.then_by ? [GROUP_LABELS[w.then_by]] : []), "Meetings", "Items", "Voted", "Against management", "Against %"];
  const table = data.map((r) => [r.key, ...(w.then_by ? [r.key2 ?? ""] : []), r.meetings, r.items, r.voted, r.against_management, cell(r.against_pct, "against_pct")]);
  const png = chart && data.length ? await chartPng(chart.id, data, w.measure as Measure) : null;
  return { title: w.title, subtitle: chart ? `${chart.label} · ${MEASURE_LABEL[w.measure as Measure]}` : "Table", columns, rows: table, png };
}

/** Builds the files on the server: a body of one widget is a widget export, more is a dashboard export. */
export async function downloadExport(title: string, widgets: Widget[], format: ExportFormat) {
  const body = { title, scope_text: widgets.length > 1 ? `${widgets.length} widgets` : null, widgets: await Promise.all(widgets.map((w) => exportWidget(w))) };
  await downloadFile(`${API_BASE}${DASHBOARDS}/export/${format}`, `${title}.${format}`, body);
}

/** The filters of the screen as the filters of a widget. */
function widgetFilters(f: Filters): WidgetFilters {
  const q = query(f);
  return {
    year: q.year ?? [], company: q.company ?? [], category: q.category ?? [], country: [], region: q.region ?? [], sector: q.sector ?? [],
    source: f.source ? [f.source] : [], proponent: [], fund: [], legal_entity: [], against_only: !!q.against_only, q: q.q ?? null,
  };
}

/** A widget of one group with the filters of a screen: a table, or the chart the screen shows by default. */
export const tableWidget = (group: Group, f: Filters, chart: Widget["chart"] = "table"): Widget => ({
  title: `Items by ${GROUP_LABELS[group].toLowerCase()}`, group_by: group, measure: "items", chart, ...(chart === "heatmap" ? { then_by: "year" as const } : {}), filters: widgetFilters(f),
});
