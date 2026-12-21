import { queryOptions } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import type { ArgusFlow, ArgusProfileOverrides, ArgusProfileSettings, RunManifest } from "../types";

// Argus projects (spec argus-projects, slice 3): four teams run the standard Argus process with their own companies, settings and schema.
// The project API is slice 1's; its response models are written out here until `gen:api` carries them.

export const PROJECT_IDS = ["proxy-usa", "esg", "green-bonds", "themes"] as const;
export const PROJECT_NAMES: Record<string, string> = { "proxy-usa": "Proxy USA", esg: "ESG", "green-bonds": "Green Bonds", themes: "Themes" };

export interface ProjectSummary { project_id: string; name: string; runs: number; open_review: number; companies: number; covered: number; rev: number }
interface SchemaRef { schema_id: string; version: number }
interface ReviewRules { sample_pct: number; always_review_fields: string[] }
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
/** One cell of a dry run: what the variant would store and where it would route it. */
export interface DryCell { value: string | number | boolean | null; route: string | null; failed_checks: string[] }
export interface DryRow {
  company_id: string; company: string; field_id: string; field: string; a: DryCell; b: DryCell; differs: boolean;
  reference: { value: unknown; a_matches: boolean; b_matches: boolean } | null;
}
interface DryRunVariant { run_id: string; cost_usd: number; counts: { values: number; review: number; failed: number } | null }
export interface DryRun { workbench_id: string; status: "running" | "done" | "failed"; variants: { A: DryRunVariant; B: DryRunVariant }; rows: DryRow[] }
/** What the candidate changes; a null part keeps the project's own. */
export interface DryRunVariantBody { settings: ArgusProfileOverrides | null; review: ReviewRules | null; rules: null }
export type ProjectPatch = Partial<Pick<Project, "name" | "universe" | "document_kinds" | "settings">>;

// The generated client has no `/api/argus/projects` paths yet, so the calls go through a loosely typed view of it.
type Call = (path: string, init?: { body?: unknown; params?: { path: Record<string, string> } }) => Promise<{ data?: unknown; error?: unknown; response: Response }>;
const http = typedApi as unknown as { GET: Call; POST: Call; PATCH: Call };
const at = (id: string) => ({ params: { path: { project_id: id } } });

export const projectApi = {
  list: () => http.GET("/api/argus/projects").then((r) => unwrap(r) as { projects: ProjectSummary[] }).then((r) => r.projects),
  get: (id: string) => http.GET("/api/argus/projects/{project_id}", at(id)).then((r) => unwrap(r) as Project),
  patch: (id: string, body: ProjectPatch) => http.PATCH("/api/argus/projects/{project_id}", { ...at(id), body }).then((r) => unwrap(r) as Project),
  results: (id: string) => http.GET("/api/argus/projects/{project_id}/results", at(id)).then((r) => unwrap(r) as ProjectResults),
  startDryRun: (id: string, companies: string[], variant: DryRunVariantBody) =>
    http.POST("/api/argus/projects/{project_id}/workbench", { ...at(id), body: { companies, variant } }).then((r) => unwrap(r) as { workbench_id: string; status: string }),
  dryRun: (id: string, wid: string) =>
    http.GET("/api/argus/projects/{project_id}/workbench/{workbench_id}", { params: { path: { project_id: id, workbench_id: wid } } }).then((r) => unwrap(r) as DryRun),
  adopt: (id: string, wid: string) =>
    http.POST("/api/argus/projects/{project_id}/workbench/{workbench_id}/adopt", { params: { path: { project_id: id, workbench_id: wid } }, body: { variant: "B" } }).then((r) => unwrap(r) as Project),
  startFlow: (id: string) => http.POST("/api/argus/projects/{project_id}/flows", at(id)).then((r) => unwrap(r) as ArgusFlow),
};

export const projectKeys = {
  all: ["argus", "projects"] as const,
  one: (id: string) => ["argus", "projects", id] as const,
  results: (id: string) => ["argus", "projects", id, "results"] as const,
  dryRun: (id: string, wid: string) => ["argus", "projects", id, "workbench", wid] as const,
};

export const projectsQuery = queryOptions({ queryKey: projectKeys.all, queryFn: projectApi.list, staleTime: 30_000 });
export const projectQuery = (id: string) => queryOptions({ queryKey: projectKeys.one(id), queryFn: () => projectApi.get(id), staleTime: 0 });
export const projectResultsQuery = (id: string) => queryOptions({ queryKey: projectKeys.results(id), queryFn: () => projectApi.results(id), staleTime: 0 });

export const projectHref = (id: string, tab = "") => `#/argus/projects/${id}${tab ? `/${tab}` : ""}`;

/** The tabs of a project's head, in order; slice 4 adds Rules. */
export const PROJECT_TABS: [tab: string, label: string][] = [["", "Overview"], ["results", "Results"], ["settings", "Settings"], ["runs", "Runs"], ["review", "Review"], ["workbench", "Workbench"]];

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
