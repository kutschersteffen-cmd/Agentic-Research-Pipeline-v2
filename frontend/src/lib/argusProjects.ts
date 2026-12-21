import { queryOptions } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import type { ArgusFlow, ArgusProfileOverrides, ArgusProfileSettings, DataPointSchema, FieldRule, RunManifest } from "../types";

// Argus projects (spec argus-projects, slice 3): four teams run the standard Argus process with their own companies, settings and schema.
// The project API is slice 1's; its response models are written out here until `gen:api` carries them.

export const PROJECT_IDS = ["proxy-usa", "esg", "green-bonds", "themes"] as const;
export const PROJECT_NAMES: Record<string, string> = { "proxy-usa": "Proxy USA", esg: "ESG", "green-bonds": "Green Bonds", themes: "Themes" };

export interface ProjectSummary { project_id: string; name: string; runs: number; open_review: number; companies: number; covered: number; rev: number }
export interface SchemaRef { schema_id: string; version: number }
export interface ReviewRules { sample_pct: number; always_review_fields: string[] }
export interface Project {
  project_id: string;
  name: string;
  universe: string[];
  document_kinds: string[];
  settings: ArgusProfileOverrides;
  schema_ref: SchemaRef | null;
  source_schema_ref: SchemaRef | null;
  review: ReviewRules;
  rev: number;
}
export interface ResultCell { value: string | number | boolean | null; unit: string | null; status: string; needs_review: boolean; schema_version: number }
export interface ProjectResults {
  year: number | null;
  fields: { field_id: string; name: string; unit: string | null }[];
  rows: { company_id: string; name: string; values: Record<string, ResultCell> }[];
}
/** `PUT .../schema/rules`: per field the keys to change; a key left out keeps the field's value. */
export type RulesChange = Record<string, { check_config?: Record<string, number | boolean | null>; auto_accept_min?: number; rules?: FieldRule[] }>;
export type ProjectPatch = Partial<Pick<Project, "name" | "universe" | "document_kinds" | "settings">>;

// The generated client has no `/api/argus/projects` paths yet, so the calls go through a loosely typed view of it.
type Call = (path: string, init?: { body?: unknown; params?: { path: Record<string, string> } }) => Promise<{ data?: unknown; error?: unknown; response: Response }>;
const http = typedApi as unknown as { GET: Call; POST: Call; PATCH: Call; PUT: Call };
const at = (id: string) => ({ params: { path: { project_id: id } } });

export const projectApi = {
  list: () => http.GET("/api/argus/projects").then((r) => unwrap(r) as { projects: ProjectSummary[] }).then((r) => r.projects),
  get: (id: string) => http.GET("/api/argus/projects/{project_id}", at(id)).then((r) => unwrap(r) as Project),
  patch: (id: string, body: ProjectPatch) => http.PATCH("/api/argus/projects/{project_id}", { ...at(id), body }).then((r) => unwrap(r) as Project),
  results: (id: string) => http.GET("/api/argus/projects/{project_id}/results", at(id)).then((r) => unwrap(r) as ProjectResults),
  copySchema: (id: string, from: SchemaRef) => http.POST("/api/argus/projects/{project_id}/schema", { ...at(id), body: { from } }).then((r) => unwrap(r) as Project),
  saveRules: (id: string, fields: RulesChange) => http.PUT("/api/argus/projects/{project_id}/schema/rules", { ...at(id), body: { fields } }).then((r) => unwrap(r) as Project),
  saveReview: (id: string, review: ReviewRules) => http.PUT("/api/argus/projects/{project_id}/review-rules", { ...at(id), body: review }).then((r) => unwrap(r) as Project),
  startFlow: (id: string) => http.POST("/api/argus/projects/{project_id}/flows", at(id)).then((r) => unwrap(r) as ArgusFlow),
};

export const projectKeys = {
  all: ["argus", "projects"] as const,
  one: (id: string) => ["argus", "projects", id] as const,
  results: (id: string) => ["argus", "projects", id, "results"] as const,
};

export const projectsQuery = queryOptions({ queryKey: projectKeys.all, queryFn: projectApi.list, staleTime: 30_000 });
export const projectQuery = (id: string) => queryOptions({ queryKey: projectKeys.one(id), queryFn: () => projectApi.get(id), staleTime: 0 });
export const projectResultsQuery = (id: string) => queryOptions({ queryKey: projectKeys.results(id), queryFn: () => projectApi.results(id), staleTime: 0 });

export const projectHref = (id: string, tab = "") => `#/argus/projects/${id}${tab ? `/${tab}` : ""}`;

/** The tabs of a project's head, in order; slice 6 adds Workbench. */
export const PROJECT_TABS: [tab: string, label: string][] = [["", "Overview"], ["results", "Results"], ["settings", "Settings"], ["rules", "Rules"], ["runs", "Runs"], ["review", "Review"]];

/** A run started from the project; a dry run of its workbench is not one of them. */
export const isProjectRun = (r: Pick<RunManifest, "params">, id: string): boolean => r.params?.project_id === id && !r.params?.workbench_id;

// --- Settings: the project's deviations from the default profile ---

type Choices = readonly (readonly [string, string])[];
export type SettingRow = { key: keyof ArgusProfileSettings; label: string; kind: "choice" | "number" | "text" | "flag"; choices?: Choices; min?: number; max?: number; step?: number };

const MODES: Choices = [["cheap", "Cheap"], ["normal", "Normal"], ["max", "Max"]];
const OCR: Choices = [["auto", "Only when a page has no text"], ["always", "Always"], ["off", "Never"]];
const PARSERS: Choices = [["docling", "Docling"], ["hybrid", "Hybrid"], ["text", "Text only"]];
const SEARCHES: Choices = [["words", "Words"], ["words_and_meaning", "Words and meaning"]];
const RERANKERS: Choices = [["off", "Off"], ["cross-encoder", "Cross-encoder"], ["minilm-en", "MiniLM (English)"], ["colbert", "ColBERT"]];

export const SETTING_ROWS: SettingRow[] = [
  { key: "mode", label: "Quality", kind: "choice", choices: MODES },
  { key: "cost_limit_usd", label: "Cost limit", kind: "number", min: 0.01, max: 100000, step: 1 },
  { key: "parser", label: "PDF reader", kind: "choice", choices: PARSERS },
  { key: "ocr", label: "Read scanned pages (OCR)", kind: "choice", choices: OCR },
  { key: "model", label: "Extractor model", kind: "text" },
  { key: "search", label: "Search", kind: "choice", choices: SEARCHES },
  { key: "reranker", label: "Reranker", kind: "choice", choices: RERANKERS },
  { key: "rerank_candidates", label: "Passages the reranker sees", kind: "number", min: 5, max: 200, step: 1 },
  { key: "passages_per_field", label: "Evidence passages", kind: "number", min: 1, max: 50, step: 1 },
  { key: "batch_size", label: "Fields per call", kind: "number", min: 0, max: 20, step: 1 },
  { key: "verifier_model", label: "Verifier model", kind: "text" },
  { key: "adjudicator_model", label: "Adjudicator model", kind: "text" },
  { key: "send_below_score", label: "Send to review below score", kind: "number", min: 0, max: 1, step: 0.05 },
  { key: "run_review", label: "Review the run when it ends", kind: "flag" },
];

/** A setting as one cell shows it: a choice by its label, a flag as Yes or No, nothing as "App setting". */
export function settingText(row: SettingRow, value: unknown): string {
  if (value === null || value === undefined || value === "") return "App setting";
  if (row.kind === "flag") return value ? "Yes" : "No";
  return row.choices?.find(([v]) => v === value)?.[1] ?? String(value);
}

/** The project's overrides after one setting changed: a value equal to the default profile's is no deviation, so it is stored as null. */
export function withSetting(overrides: ArgusProfileOverrides, profile: ArgusProfileSettings, key: SettingRow["key"], value: unknown): ArgusProfileOverrides {
  return { ...overrides, [key]: value === profile[key] ? null : value };
}

/** A setting deviates when the project holds a value and it is not the default profile's. */
export const deviates = (overrides: ArgusProfileOverrides, profile: ArgusProfileSettings, key: SettingRow["key"]): boolean =>
  overrides[key] != null && overrides[key] !== profile[key];

export const DOC_KINDS: [string, string][] = [
  ["10-K", "10-K"], ["DEF-14A", "Proxy statement (DEF 14A)"], ["sustainability_report", "Sustainability report"], ["earnings_transcript", "Earnings transcript"],
  ["investor_presentation", "Investor presentation"], ["product_page", "Product page"], ["research_paper", "Research paper"], ["transition_plan", "Transition plan"], ["other", "Other"],
];

// --- Rules: the checks, thresholds and rules of the project's own schema, and its review rules ---

/** The check keys a project's rules page edits; a `null` clears a key that may be empty. */
export const CHECK_KEYS = [
  { key: "min_value", label: "Minimum", empty: true },
  { key: "max_value", label: "Maximum", empty: true },
  { key: "prior_change_max", label: "Prior-year change", empty: true },
  { key: "cross_source_tolerance", label: "Cross-source tolerance", empty: false },
  { key: "sum_tolerance", label: "Sum tolerance", empty: false },
] as const;
export type CheckKey = (typeof CHECK_KEYS)[number]["key"] | "non_negative";

/** What changed between the stored schema and the page's working copy, as the body of the rules save; empty when nothing did. */
export function rulesChange(stored: DataPointSchema, draft: DataPointSchema): RulesChange {
  const out: RulesChange = {};
  for (const f of draft.fields) {
    const was = stored.fields.find((x) => x.field_id === f.field_id);
    if (!was) continue;
    const change: RulesChange[string] = {};
    const cc: Record<string, number | boolean | null> = {};
    for (const key of [...CHECK_KEYS.map((k) => k.key), "non_negative"] as CheckKey[]) {
      const now = f.check_config?.[key] ?? null;
      if (now !== (was.check_config?.[key] ?? null)) cc[key] = now;
    }
    if (Object.keys(cc).length) change.check_config = cc;
    if (f.auto_accept_min !== was.auto_accept_min) change.auto_accept_min = f.auto_accept_min;
    if (JSON.stringify(f.rules ?? []) !== JSON.stringify(was.rules ?? [])) change.rules = f.rules ?? [];
    if (Object.keys(change).length) out[f.field_id] = change;
  }
  return out;
}
