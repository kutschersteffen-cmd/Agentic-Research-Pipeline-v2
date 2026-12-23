import { API_BASE, downloadFile } from "../../../api/client";
import { OWN } from "./cube";
import { FILTER_KEYS, type Filters } from "./filters";
import { count, inText, type NameOf } from "./names";

/** Files of a page or of one widget: what a drawn widget says, read from the page as the rows of a sheet. */

export type FileFormat = "xlsx" | "pptx" | "pdf" | "docx";
export const FILE_FORMATS: Record<FileFormat, string> = { xlsx: "Excel", pptx: "PowerPoint", pdf: "PDF", docx: "Word" };

type Cell = string | number | null;
type Table = { columns: string[]; rows: Cell[][] };
export type Sheet = Table & { title: string; subtitle: string; total_rows: number; png: string | null };

/** The most the export takes per widget. */
const MOST: Record<FileFormat, { rows: number; columns: number }> = { xlsx: { rows: 5000, columns: 24 }, pptx: { rows: 1000, columns: 12 }, pdf: { rows: 1000, columns: 12 }, docx: { rows: 1000, columns: 12 } };
/** Of a file with several widgets, unless it is a workbook: nobody leafs through 60 pages of rows. */
const MOST_ROWS_ON_PAPER = 100;
const MOST_SUBTITLE = 500;

/** The text of an element without what only the screen needs (arrows, dots, hints on where to click). */
function textOf(element: Element): string {
  const copy = element.cloneNode(true) as Element;
  copy.querySelectorAll("[aria-hidden=true], [data-screen]").forEach((e) => e.remove());
  return (copy.textContent ?? "").trim();
}

function cellOf(cell: Element): Cell {
  const text = textOf(cell);
  const dot = cell.querySelector("[role=img]")?.getAttribute("aria-label");
  if (dot) return !text ? dot : text === "Against" ? text : `${text} (${dot.toLowerCase()})`;
  if (text === "–" || text === "") return null;
  if (cell.querySelector("em")) return `${text} (derived)`;
  return cell.matches("[data-number], .va-figures *, .fg-key *") && /^\d[\d,]*$/.test(text) ? Number(text.replaceAll(",", "")) : text;
}

const texts = (place: Element, selector: string) => Array.from(place.querySelectorAll(selector), textOf);

/** What a widget drawn as a table, a list of facts or a text says; without any of them its message. */
export function tableIn(place: Element): Table & { total?: number; notes: string[] } {
  const notes = texts(place, ".va-say, .wg-note:not([data-screen]), [role=alert]").filter(Boolean);
  const table = place.querySelector("table");
  if (table) {
    const rows = Array.from(table.querySelectorAll("tbody tr"), (row) => Array.from(row.children, cellOf));
    if (rows.some((row) => row.some((c) => typeof c === "string" && c.endsWith("(derived)")))) notes.push("A reason marked (derived) follows from the type of item, all others are published.");
    return { columns: texts(table, "thead th"), rows, total: Number(table.dataset.total ?? rows.length), notes };
  }
  const facts = Array.from(place.querySelectorAll("dl > div, .va-how > div"), (row) => Array.from(row.children, cellOf));
  if (!facts.length) return { columns: ["Result"], rows: notes.map((note) => [note]), notes: [] };
  const width = Math.max(...facts.map((row) => row.length));
  return { columns: ["Name", "Value", "Note"].slice(0, width), rows: facts.map((row) => [...row, null].slice(0, width)), notes };
}

/** One sheet of the file, cut to what the format takes. */
export function sheetOf(title: string, about: string[], { columns, rows, total = rows.length, notes }: ReturnType<typeof tableIn>, png: string | null, format: FileFormat, alone = true): Sheet {
  const most = { ...MOST[format], ...(!alone && format !== "xlsx" && { rows: MOST_ROWS_ON_PAPER }) };
  const kept = Math.min(rows.length, most.rows);
  const cut = total > kept && format !== "pptx" ? [`The first ${count(kept)} of ${count(total)} rows.`] : []; // a slide says how many it shows
  const sentence = (text: string) => (/[.!?]$/.test(text) ? text : `${text}.`);
  return {
    title, png, total_rows: total, columns: columns.slice(0, most.columns), rows: rows.slice(0, kept).map((row) => row.slice(0, most.columns)),
    subtitle: [...about, ...cut, ...notes].filter(Boolean).map(sentence).join(" ").slice(0, MOST_SUBTITLE),
  };
}

/** The selection in words, for example `2025, category Say on pay`. */
export function scopeText(filters: Filters, names: NameOf): string {
  const parts = FILTER_KEYS.flatMap((key) => {
    const values = filters[key];
    if (!values?.length) return key === "year" ? ["All years"] : [];
    return [`${key === "year" ? "" : `${inText(key)} `}${values.map((v) => names(key, v)).join(", ")}`];
  });
  if (filters.source?.length && filters.source.some((s) => s !== OWN)) parts.push(filters.source.includes("all") ? "all sources" : filters.source.map((s) => names("source", s).replace(/^Own/, "own")).join(" and "));
  if (filters.against_only) parts.push("against management only");
  if (filters.q) parts.push(`with the words “${filters.q}”`);
  return parts.join("; ");
}

export type FileBody = { title: string; scope_text: string; widgets: Sheet[]; color: string };
export const saveFile = (format: FileFormat, body: FileBody, name = "voting") =>
  downloadFile(`${API_BASE}/api/stewardship/voting/votes/dashboards/export/${format}`, `${name}.${format}`, { ...body, scope_text: body.scope_text.slice(0, MOST_SUBTITLE), layout: "report" });
