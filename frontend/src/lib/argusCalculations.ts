import { queryOptions, type QueryClient } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import type { S } from "../types";
import { projectKeys } from "./argusProjects";
import { storing } from "./storing";

// The calculations of an Argus project (spec calculation-workbench, slice 3): formulas that fill a field from the values the extraction read.

export type CalculationLine = S["CalculationLine"];
export type CalculationBody = S["Body"];
export type CalcResult = S["ResultView"];
export type CalcInput = S["InputView"];
export type NewSchemaField = S["NewSchemaField"];
export type CalcCase = S["CalculationCase"];
export type CaseBody = S["CaseBody"];
export type CaseInput = S["CaseInput"];
export type StoredValue = S["StoredValue"];
export type CaseDecision = S["DecideCase"]["decision"];

const at = (id: string) => ({ project_id: id });
const one = (id: string, calculationId: string) => ({ project_id: id, calculation_id: calculationId });

export const calcApi = {
  list: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/calculations", { params: { path: at(id) } }).then(unwrap),
  get: (id: string, calculationId: string) =>
    typedApi.GET("/api/argus/projects/{project_id}/calculations/{calculation_id}", { params: { path: one(id, calculationId) } }).then(unwrap),
  create: (id: string, fieldId: string, addonId: string | null) =>
    storing(() => typedApi.POST("/api/argus/projects/{project_id}/calculations", { params: { path: at(id) }, body: { field_id: fieldId, addon_id: addonId } }).then(unwrap)),
  run: (id: string) => typedApi.POST("/api/argus/projects/{project_id}/calculations/run", { params: { path: at(id) } }).then(unwrap),
  saveDraft: (id: string, calculationId: string, rev: number, body: CalculationBody | null) =>
    storing(() => typedApi.PUT("/api/argus/projects/{project_id}/calculations/{calculation_id}/draft", { params: { path: one(id, calculationId) }, body: { rev, body } }).then(unwrap)),
  release: (id: string, calculationId: string, rev: number) =>
    storing(() => typedApi.POST("/api/argus/projects/{project_id}/calculations/{calculation_id}/release", { params: { path: one(id, calculationId) }, body: { rev } }).then(unwrap)),
  tryOut: (id: string, calculationId: string, body: CalculationBody, year: number, tryCase: { company_id: string; body: CaseBody } | null = null) =>
    typedApi.POST("/api/argus/projects/{project_id}/calculations/{calculation_id}/try", { params: { path: one(id, calculationId) }, body: { body, year, case: tryCase } }).then(unwrap),
  cases: (id: string, calculationId: string, companyId: string) =>
    typedApi.GET("/api/argus/projects/{project_id}/calculations/{calculation_id}/cases", { params: { path: one(id, calculationId), query: { company_id: companyId } } }).then(unwrap),
  saveCase: (id: string, calculationId: string, companyId: string, year: number, body: CaseBody, reason: string) =>
    storing(() => typedApi.POST("/api/argus/projects/{project_id}/calculations/{calculation_id}/cases", { params: { path: one(id, calculationId) }, body: { company_id: companyId, year, body, reason } }).then(unwrap)),
  decide: (id: string, calculationId: string, caseId: string, decision: CaseDecision) =>
    storing(() => typedApi.POST("/api/argus/projects/{project_id}/calculations/{calculation_id}/cases/{case_id}/decision", { params: { path: { ...one(id, calculationId), case_id: caseId } }, body: { decision } }).then(unwrap)),
  /** `take`: the agent's formula becomes the draft; otherwise it is discarded. */
  suggestion: (id: string, calculationId: string, rev: number, take: boolean) =>
    storing(() => typedApi.POST("/api/argus/projects/{project_id}/calculations/{calculation_id}/suggestion", { params: { path: one(id, calculationId) }, body: { rev, take } }).then(unwrap)),
  values: (id: string, calculationId: string, companyId: string) =>
    typedApi.GET("/api/argus/projects/{project_id}/calculations/{calculation_id}/values", { params: { path: one(id, calculationId), query: { company_id: companyId } } }).then(unwrap),
  draftFormula: (id: string, calculationId: string, text: string) =>
    typedApi.POST("/api/argus/projects/{project_id}/calculations/{calculation_id}/formula-draft", { params: { path: one(id, calculationId) }, body: { text } }).then(unwrap),
  /** With a company: only its row, each input with the document and page it was read from. */
  results: (id: string, calculationId: string, year: number | null, companyId?: string) =>
    typedApi.GET("/api/argus/projects/{project_id}/calculations/{calculation_id}/results", {
      params: { path: one(id, calculationId), query: { ...(year ? { year } : {}), ...(companyId ? { company_id: companyId } : {}) } },
    }).then(unwrap),
  addField: (id: string, body: NewSchemaField) => storing(() => typedApi.POST("/api/argus/projects/{project_id}/schema/fields", { params: { path: at(id) }, body }).then(unwrap)),
};

export const calcKeys = {
  all: (id: string) => ["argus", "projects", id, "calculations"] as const,
  one: (id: string, calculationId: string) => ["argus", "projects", id, "calculations", calculationId] as const,
  tries: (id: string, calculationId: string) => ["argus", "projects", id, "calculations", calculationId, "try"] as const,
  /** Everything about one company's cases: its cases, the values it has stored and the preview of a case being written. */
  company: (id: string, calculationId: string, companyId: string) => ["argus", "projects", id, "calculations", calculationId, "company", companyId] as const,
};

export const calcListQuery = (id: string, running = false) =>
  queryOptions({ queryKey: [...calcKeys.all(id), "list"], queryFn: () => calcApi.list(id), staleTime: 0, refetchInterval: running ? 2000 : false });
export const calcQuery = (id: string, calculationId: string) => queryOptions({ queryKey: calcKeys.one(id, calculationId), queryFn: () => calcApi.get(id, calculationId), staleTime: 0 });

/** The step runs in the worker, after the answer of a release or of `Run calculations`. Once it has ended, what the project's pages hold (Results, the matrix)
 * is stale: it was read while the step was still running. This follows the step without a page, so it also works after the person moved on. */
export function whenStepEnds(queryClient: QueryClient, id: string, tries = 0) {
  void queryClient.fetchQuery({ ...calcListQuery(id), staleTime: 0 }).then(
    (list) => (list.running && tries < 90 ? void setTimeout(() => whenStepEnds(queryClient, id, tries + 1), 2000) : queryClient.invalidateQueries({ queryKey: projectKeys.one(id) })),
    () => queryClient.invalidateQueries({ queryKey: projectKeys.one(id) }),
  );
}

/** `#/argus/projects/<id>/calculations[/<calculation id>[/<company id>]][?year=<y>]` */
export const calcHref = (projectId: string, calculationId?: string, companyId?: string, year?: number | null) =>
  `#/argus/projects/${projectId}/calculations${calculationId ? `/${encodeURIComponent(calculationId)}` : ""}${calculationId && companyId ? `/${encodeURIComponent(companyId)}` : ""}${year ? `?year=${year}` : ""}`;

/** The year in the address, if there is one. */
export const yearOf = (search: string): number | null => {
  const y = Number(new URLSearchParams(search).get("year"));
  return Number.isInteger(y) && y > 0 ? y : null;
};

// --- what a person reads --------------------------------------------------------------------------------------------

const grouped = (v: number, digits: number) => v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** One decimal; an amount of 1,000 or more none. `%` stands after a space like any unit. */
export function numberText(v: number, unit?: string | null): string {
  return `${grouped(v, Math.abs(v) >= 1000 ? 0 : 1)}${unit ? ` ${unit}` : ""}`;
}

/** Any value as a person reads it: a number with its unit, `Yes` or `No`, or a text. */
export const anyText = (v: CalcResult["value"] | undefined, unit?: string | null): string =>
  typeof v === "number" ? numberText(v, unit) : typeof v === "boolean" ? (v ? "Yes" : "No") : v ?? "";

/** The calculated value of a row, or the first shares of a list. */
export function valueText(r: Pick<CalcResult, "value" | "unit" | "parts">): string {
  if (r.parts?.length) return r.parts.slice(0, 2).map((p) => `${p.name} ${numberText(p.share, "%")}`).join(", ") + (r.parts.length > 2 ? ` +${r.parts.length - 2}` : "");
  return anyText(r.value, r.unit);
}

/** The printed value with its own unit where it could not be converted to the field's unit. */
export const printedText = (r: Pick<CalcResult, "printed" | "printed_unit" | "unit">): string => anyText(r.printed, r.printed_unit ?? r.unit);

/** Calculated minus printed, two decimals. */
export const gapText = (gap: number | null | undefined): string => (typeof gap === "number" ? grouped(gap, 2) : "");

type Marker = "calculated" | "waiting" | "none" | "refused";
export const MARKER: Record<CalcResult["state"], Marker> = { calculated: "calculated", check: "waiting", waiting: "waiting", missing: "none", refused: "refused" };

/** Whether a value was read from a row of an object that does not say gross or net, and counted as gross. */
const countedAsGross = (r: Pick<CalcResult, "inputs">): boolean => (r.inputs ?? []).some((i) => i.assumed?.net === "gross");

/** The words of a row's state: what the server says, and for a value the way that gave it when there are several, and what was assumed. */
export function stateText(r: Pick<CalcResult, "state" | "reason" | "way" | "inputs">, ways: number): string {
  if (r.state === "calculated") return `Calculated${ways > 1 && r.way ? `, way ${r.way}` : ""}${countedAsGross(r) ? ", counted as gross" : ""}`;
  return r.reason ?? r.state;
}

/** The object an input was read from, with its answers, in small text: `Alpha SE, group`. */
export const objectText = (i: Pick<CalcInput, "object" | "answers">): string => [i.object, ...Object.values(i.answers ?? {})].filter(Boolean).join(", ");

export const CASE_APPROVED = "Own case, approved";
export const CASE_WAITING = "Own case, waits for approval";
/** What a row says about the case of its company: the approved one counts, else the one that waits. */
export const caseText = (r: Pick<CalcResult, "case_id" | "open_case">): string | null => (r.case_id ? CASE_APPROVED : r.open_case ? CASE_WAITING : null);

/** A way's text for a name the formulas do not know: `No field “Hydro power” in this schema.` */
export const unknownName = (message: string): string | null => /^No field “(.+)” in this schema\.$/.exec(message)?.[1] ?? null;

export const MAX_WAYS = 5;
const some = (x: Record<string, string> | null | undefined) => (x && Object.keys(x).length ? x : null);
export const sameBody = (a: CalculationBody | null | undefined, b: CalculationBody | null | undefined) =>
  JSON.stringify([a?.ways ?? [], a?.scope ?? null, a?.group ?? null, some(a?.figures), some(a?.objects)])
  === JSON.stringify([b?.ways ?? [], b?.scope ?? null, b?.group ?? null, some(b?.figures), some(b?.objects)]);
