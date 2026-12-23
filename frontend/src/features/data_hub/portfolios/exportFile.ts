// Widgets as a file. The browser draws the charts and builds the tables; the server puts them into Excel, PowerPoint or PDF. A CSV
// holds the tables only and is written here.
import type { CSSProperties } from "react";
import { API_BASE, downloadFile, saveBlob } from "../../../api/client";
import { widgetPng } from "../../../components/charts/chartPng";
import { drawable, type Figure, type WidgetChartType } from "../../../components/charts/widget/figure";
import { toCsv } from "../../../lib/board";

export type ExportFormat = "xlsx" | "pptx" | "pdf" | "csv";
type Cell = string | number | null;
export type ExportWidget = { title: string; subtitle: string; columns: string[]; rows: Cell[][]; chart: WidgetChartType; /** Left out: the file has the table only. */ figure?: Figure };

/** A page or a slide does not scroll: it takes the first rows and columns. */
const PAGE_ROWS = 50;
const PAGE_COLUMNS = 12;

/** Named as the server names its files. */
const fileName = (title: string, ext: string) => `${title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")}.${ext}`;

export async function exportWidgets(title: string, widgets: ExportWidget[], format: ExportFormat, colors: CSSProperties) {
  if (format === "csv") return saveBlob(new Blob([csvOf(widgets)], { type: "text/csv;charset=utf-8" }), fileName(title, "csv"));
  const body = { title, scope_text: null, widgets: await Promise.all(widgets.map((w) => forServer(w, format, colors))) };
  await downloadFile(`${API_BASE}/api/portfolio/export/${format}`, fileName(title, format), body);
}

async function forServer({ title, subtitle, columns, rows, chart, figure }: ExportWidget, format: ExportFormat, colors: CSSProperties) {
  const png = figure && rows.length ? await widgetPng(drawable(chart, figure), figure, colors) : null;
  if (format === "xlsx") return { title, subtitle, columns, rows, png };
  return {
    title,
    subtitle: rows.length > PAGE_ROWS ? `First ${PAGE_ROWS} of ${rows.length.toLocaleString("en-US")} rows` : subtitle,
    columns: columns.slice(0, PAGE_COLUMNS),
    rows: rows.slice(0, PAGE_ROWS).map((row) => row.slice(0, PAGE_COLUMNS)),
    png,
  };
}

/** A text that starts like a formula would run as one in a spreadsheet. */
export const harmless = (cell: Cell): Cell => (typeof cell === "string" && /^[=+\-@\t]/.test(cell) ? `'${cell}` : cell);

/** One table, or several below each other, each under its title. */
export function csvOf(widgets: ExportWidget[]): string {
  const tables = widgets.map((w) => toCsv(w.columns, w.rows.map((row) => row.map(harmless))));
  return tables.length === 1 ? tables[0] : tables.map((table, i) => `${toCsv([widgets[i].title], [])}\n${table}`).join("\n\n");
}
