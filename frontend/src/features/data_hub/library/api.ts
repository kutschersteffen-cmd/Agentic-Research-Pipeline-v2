import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { storing } from "../../../lib/storing";

export type Kind = "documents" | "values" | "results" | "lists";
export type Answer = S["LibraryAnswer"];
export type DocumentRow = S["LibraryDocument"];
export type Use = S["LibraryUse"];
export type Check = S["DocumentCheck"];
export type Reading = S["DocumentReading"];

const PAGE_ROWS = 50;

export const searchLibrary = async (query: { q: string; kind?: Kind; status?: string; company?: string; run?: string; offset?: number }, signal?: AbortSignal) =>
  unwrap(await typedApi.GET("/api/data-hub/library", { params: { query: { ...query, limit: query.kind ? PAGE_ROWS : undefined } }, signal }));

const doc = (doc_id: string) => ({ params: { path: { doc_id } } });
export const libraryDocument = async (id: string) => unwrap(await typedApi.GET("/api/data-hub/library/documents/{doc_id}", doc(id)));
export const documentText = async (id: string, page: number) =>
  unwrap(await typedApi.GET("/api/data-hub/library/documents/{doc_id}/text", { params: { path: { doc_id: id }, query: { page } } }));
export const findInDocument = async (id: string, q: string) =>
  unwrap(await typedApi.GET("/api/data-hub/library/documents/{doc_id}/find", { params: { path: { doc_id: id }, query: { q } } })).matches;
export const libraryValue = async (id: number) => unwrap(await typedApi.GET("/api/data-hub/library/values/{fact_id}", { params: { path: { fact_id: id } } }));

export async function setHidden(id: string, hidden: boolean): Promise<void> {
  await storing(async () => unwrap(await (hidden ? typedApi.POST("/api/data-hub/library/documents/{doc_id}/hide", doc(id)) : typedApi.POST("/api/data-hub/library/documents/{doc_id}/show", doc(id)))));
}

/** A file or a web address. */
export type Source = File | string;

function form(source: Source, more: Record<string, string> = {}): FormData {
  const out = new FormData();
  if (typeof source === "string") out.append("url", source);
  else out.append("file", source);
  for (const [key, value] of Object.entries(more)) out.append(key, value);
  return out;
}

/** The generated body type names the form's fields; a `FormData` goes out as it is. */
export const sent = (body: FormData) => ({ body: body as never, bodySerializer: (b: unknown) => b as FormData });

export const checkDocument = async (source: Source): Promise<Check> => unwrap(await typedApi.POST("/api/data-hub/library/documents/check", sent(form(source))));

export const addDocument = async (source: Source, company: string, kind: string, year: string): Promise<Reading> =>
  unwrap(await typedApi.POST("/api/data-hub/library/documents", sent(form(source, { company_id: company, kind, ...(year && { year }) }))));

export const documentReading = async (id: string) => unwrap(await typedApi.GET("/api/data-hub/library/documents/{doc_id}/reading", doc(id)));
