import { queryOptions } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../../api/typedClient";
import { storing } from "../../../lib/storing";
import type { S } from "../../../types";

/** Reference tables (spec rule-core): factors and limits from outside the reports that formulas read with `lookup`. */
export type TableBody = S["TableBody"];
export type TableView = S["TableView"];

/** One row as it is typed; the server says what is wrong with it. */
export type TypedRow = { key: string; value: string; source: string };
export type Column = keyof TypedRow;
export type Form = { name: string; keyName: string; kind: TableBody["value_kind"]; unit: string; rows: TypedRow[] };

const EMPTY_ROW: TypedRow = { key: "", value: "", source: "" };
export const EMPTY_FORM: Form = { name: "", keyName: "", kind: "number", unit: "", rows: [EMPTY_ROW] };

export const tablesKey = ["reference-tables"] as const;
export const tableKey = (id: string) => [...tablesKey, id] as const;
export const tablesQuery = queryOptions({ queryKey: [...tablesKey, "list"], queryFn: async () => unwrap(await typedApi.GET("/api/reference-tables")) });
export const tableQuery = (id: string) => queryOptions({
  queryKey: tableKey(id), queryFn: async () => unwrap(await typedApi.GET("/api/reference-tables/{table_id}", { params: { path: { table_id: id } } })),
});
export const tableHref = (id: string) => `#/transition/tables/${id}`;

const at = (table_id: string) => ({ params: { path: { table_id } } });
export const tablesApi = {
  create: (body: TableBody) => storing(async () => unwrap(await typedApi.POST("/api/reference-tables", { body }))),
  saveDraft: (id: string, rev: number, body: TableBody | null) => storing(async () => unwrap(await typedApi.PUT("/api/reference-tables/{table_id}/draft", { ...at(id), body: { rev, body } }))),
  release: (id: string, rev: number) => storing(async () => unwrap(await typedApi.POST("/api/reference-tables/{table_id}/release", { ...at(id), body: { rev } }))),
};

export const formOf = (body: TableBody): Form => ({
  name: body.name, keyName: body.key_name ?? "", kind: body.value_kind, unit: body.unit ?? "",
  rows: body.rows.map((r) => ({ key: r.key ?? "", value: String(r.value ?? ""), source: r.source ?? "" })),
});

/** A text that is no number goes out as it is, so that the server can name its row. */
const sent = (value: string, kind: Form["kind"]) => (kind === "number" && value.trim() && Number.isFinite(Number(value)) ? Number(value) : value);

export const bodyOf = (f: Form): TableBody => ({
  name: f.name, key_name: f.keyName.trim() || null, value_kind: f.kind, unit: f.kind === "number" ? f.unit.trim() || null : null,
  rows: f.rows.map((r) => ({ key: f.keyName.trim() ? r.key : null, value: sent(r.value, f.kind), source: r.source })),
});

/** The cells of a copied part of a spreadsheet; null for a text that is a single cell. */
export const cellsOf = (text: string): string[][] | null => {
  const lines = text.replace(/\r/g, "").replace(/\n+$/, "").split("\n");
  return lines.length > 1 || lines[0].includes("\t") ? lines.map((line) => line.split("\t").map((c) => c.trim())) : null;
};

/** `rows` with the cells written over them from `row` and `column` on, as in a spreadsheet; rows are added where there are too few. */
export function pasted(rows: TypedRow[], cells: string[][], row: number, column: number, columns: Column[]): TypedRow[] {
  const next = [...rows];
  cells.forEach((line, i) => {
    const typed = Object.fromEntries(columns.slice(column, column + line.length).map((c, j) => [c, line[j]]));
    next[row + i] = { ...(next[row + i] ?? EMPTY_ROW), ...typed };
  });
  return next;
}

export const isEmptyRow = (r: TypedRow) => !r.key.trim() && !r.value.trim() && !r.source.trim();
export const withRow = (rows: TypedRow[]) => [...rows, EMPTY_ROW];
