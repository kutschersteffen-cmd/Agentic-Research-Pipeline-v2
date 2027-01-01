import { queryOptions, type QueryClient } from "@tanstack/react-query";
import { API_BASE, downloadFile } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import { MODES, OCR, PARSERS, READINGS, RERANKERS, SEARCHES } from "./argusProfiles";
import { storing } from "./storing";
import type {
  ArgusProfileOverrides, ArgusProfileSettings, Bond, Calibration, CalibrationStarted, CalibrationStatus, DataPointSchema, DatasetInfo, DecisionCounts, DryRunRequest, FieldRule, FinalCheck, FindingsBook, Gain, HeldBond, Measured, Project, ProjectMatrix,
  ProjectPatch, ProjectReadiness, ProjectResults, ProjectSetupPatch, ProjectSource, ProjectSummary, ProjectTheme, ResolvedCompanies, ReviewRules, RunCompanyResult, RunManifest, RunPlan, RunStart, S, SchemaComparison, SchemaRef, SetupPreview, Try,
} from "../types";

// Argus projects (spec argus-projects, slice 3): teams run the standard Argus process with their own companies, settings and schema.

/** The projects ARP comes with; people add more (`#/argus/projects/new`). */
export const PROJECT_IDS = ["proxy-usa", "esg", "green-bonds", "themes"] as const;
export const PROJECT_NAMES: Record<string, string> = { "proxy-usa": "Proxy USA", esg: "ESG", "green-bonds": "Green Bonds", themes: "Themes" };

/** One cell of a dry run: what the variant would store and where it would route it. */
export interface DryCell { value: string | number | boolean | null; route: string | null; failed_checks: string[] }
export interface DryRow {
  company_id: string; company: string; field_id: string; field: string; a: DryCell; b: DryCell; differs: boolean;
  reference: { value: unknown; a_matches: boolean; b_matches: boolean } | null;
}
interface DryRunVariant { run_id: string; cost_usd: number; counts: { values: number; review: number; failed: number } | null; measured?: Measured | null }
export interface DryRun { workbench_id: string; status: "running" | "done" | "failed"; variants: { A: DryRunVariant; B: DryRunVariant }; rows: DryRow[]; gain?: Gain | null; review_only?: boolean }
/** What the candidate changes; a null part keeps the project's own. */
export type DryRunVariantBody = DryRunRequest["variant"];
/** What a proposal's `change` carries (the generated type leaves it open): a workbench variant. */
export type ProposalChange = {
  rules?: {
    fields?: Record<string, { check_config?: Record<string, number | boolean | null | Record<string, string>>; description?: string; extraction_instructions?: string }>;
    object_types?: Record<string, { description?: string; search_queries?: string[]; max_pages?: number }>;
  };
  review?: ReviewRules;
  settings?: Partial<ArgusProfileOverrides>;
};
/** What a dry run starts from: the candidate's own change, or a proposal of the latest calibration. */
export type DryRunStart = DryRunVariantBody | { from_proposal: string };

/** `PUT .../schema/rules`: per field the keys to change; a key left out keeps the field's value. */
export type RulesChange = Record<string, { check_config?: Record<string, number | boolean | null>; auto_accept_min?: number; rules?: FieldRule[] }>;

export const MAX_ADDONS = 5;

const at = (id: string) => ({ params: { path: { project_id: id } } });

export const projectApi = {
  list: () => typedApi.GET("/api/argus/projects").then((r) => unwrap(r).projects as ProjectSummary[]),
  create: (name: string) => typedApi.POST("/api/argus/projects", { body: { name } }).then((r) => unwrap(r) as Project),
  get: (id: string) => typedApi.GET("/api/argus/projects/{project_id}", at(id)).then((r) => unwrap(r) as Project),
  patch: (id: string, body: ProjectPatch) => storing(() => typedApi.PATCH("/api/argus/projects/{project_id}", { ...at(id), body }).then((r) => unwrap(r) as Project)),
  results: (id: string, addon?: string, sector?: string) =>
    typedApi.GET("/api/argus/projects/{project_id}/results", { params: { path: { project_id: id }, query: { addon, sector } } }).then((r) => unwrap(r) as ProjectResults),
  /** The results as a CSV file: the main schema's, or an add-on's, and one sector's fields when a sector is chosen. */
  downloadCsv: (id: string, addon?: string, sector?: string) => {
    const query = new URLSearchParams();
    if (addon) query.set("addon", addon);
    if (sector) query.set("sector", sector);
    return downloadFile(`${API_BASE}/api/argus/projects/${encodeURIComponent(id)}/results.csv${query.size ? `?${query}` : ""}`, `${id}${addon ? `-${addon}` : ""}-results.csv`);
  },
  addAddon: (id: string, label: string, from: SchemaRef) => storing(() => typedApi.POST("/api/argus/projects/{project_id}/addons", { ...at(id), body: { label, from } }).then((r) => unwrap(r) as Project)),
  saveAddonRules: (id: string, addonId: string, fields: RulesChange) =>
    storing(() => typedApi.PUT("/api/argus/projects/{project_id}/addons/{addon_id}/rules", { params: { path: { project_id: id, addon_id: addonId } }, body: { fields } as S["RulesBody"] }).then((r) => unwrap(r) as Project)),
  removeAddon: (id: string, addonId: string) =>
    storing(() => typedApi.DELETE("/api/argus/projects/{project_id}/addons/{addon_id}", { params: { path: { project_id: id, addon_id: addonId } } }).then((r) => unwrap(r) as Project)),
  startDryRun: (id: string, companies: string[], start: DryRunStart) =>
    typedApi.POST("/api/argus/projects/{project_id}/workbench", { ...at(id), body: start && "from_proposal" in start ? { companies, ...start } : { companies, variant: start } }).then((r) => unwrap(r) as { workbench_id: string; status: string }),
  dryRun: (id: string, wid: string) =>
    typedApi.GET("/api/argus/projects/{project_id}/workbench/{workbench_id}", { params: { path: { project_id: id, workbench_id: wid } } }).then((r) => unwrap(r) as unknown as DryRun),
  adopt: (id: string, wid: string) =>
    storing(() => typedApi.POST("/api/argus/projects/{project_id}/workbench/{workbench_id}/adopt", { params: { path: { project_id: id, workbench_id: wid } }, body: { variant: "B" } }).then((r) => unwrap(r) as Project)),
  copySchema: (id: string, from: SchemaRef) => storing(() => typedApi.POST("/api/argus/projects/{project_id}/schema", { ...at(id), body: { from } }).then((r) => unwrap(r) as Project)),
  saveRules: (id: string, fields: RulesChange) => storing(() => typedApi.PUT("/api/argus/projects/{project_id}/schema/rules", { ...at(id), body: { fields } as S["RulesBody"] }).then((r) => unwrap(r) as Project)),
  readiness: (id: string, addon?: string) =>
    typedApi.GET("/api/argus/projects/{project_id}/readiness", { params: { path: { project_id: id }, query: addon ? { addon } : {} } }).then((r) => unwrap(r) as ProjectReadiness),
  saveReview: (id: string, review: ReviewRules) => storing(() => typedApi.PUT("/api/argus/projects/{project_id}/review-rules", { ...at(id), body: review as S["ReviewRules"] }).then((r) => unwrap(r) as Project)),
  /** `wording`: also ask a model for better instructions and search terms, which costs money. */
  startCalibration: (id: string, wording: boolean) => typedApi.POST("/api/argus/projects/{project_id}/calibration", { ...at(id), body: { wording } as S["CalibrationStart"] }).then((r) => unwrap(r) as CalibrationStarted),
  calibration: (id: string, cid: string) =>
    typedApi.GET("/api/argus/projects/{project_id}/calibration/{calibration_id}", { params: { path: { project_id: id, calibration_id: cid } } }).then((r) => unwrap(r) as Calibration),
  /** The newest finished analysis, or `null` when there is none. */
  latestCalibration: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/calibration/latest", at(id)).then((r) => (r.response.status === 404 ? null : (unwrap(r) as Calibration))),
  /** Asks a model about the schema's field texts, which costs money; its result is read like an analysis. */
  startSchemaCheck: (id: string) => typedApi.POST("/api/argus/projects/{project_id}/calibration", { ...at(id), body: { wording: false, schema_check: true } }).then((r) => unwrap(r) as CalibrationStarted),
  /** The newest finished check of the schema, or `null` when there is none. */
  latestSchemaCheck: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/calibration/schema-check", at(id)).then((r) => (r.response.status === 404 ? null : (unwrap(r) as Calibration))),
  calibrationStatus: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/calibration/status", at(id)).then((r) => unwrap(r) as CalibrationStatus),
  findings: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/findings", at(id)).then((r) => unwrap(r) as FindingsBook),
  switchLearnedRule: (id: string, ruleId: string, active: boolean) =>
    storing(() => typedApi.PUT("/api/argus/projects/{project_id}/findings/rules/{rule_id}", { params: { path: { project_id: id, rule_id: ruleId } }, body: { active } }).then((r) => unwrap(r) as FindingsBook)),
  /** Every dry run with its result, newest first. */
  tries: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/tries", at(id)).then((r) => unwrap(r).tries as Try[]),
  finalCheck: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/final-check", at(id)).then((r) => unwrap(r) as FinalCheck),
  openFinalCheck: (id: string) => typedApi.POST("/api/argus/projects/{project_id}/final-check", at(id)).then((r) => unwrap(r) as FinalCheck),
  saveSetup: (id: string, body: Partial<ProjectSetupPatch>) => storing(() => typedApi.PUT("/api/argus/projects/{project_id}/setup", { ...at(id), body: body as ProjectSetupPatch }).then((r) => unwrap(r) as Project)),
  previewSetup: (id: string, sources: ProjectSource[]) => typedApi.POST("/api/argus/projects/{project_id}/setup/preview", { ...at(id), body: { sources } }).then((r) => unwrap(r) as SetupPreview),
  /** The companies a CSV or text file names; nothing is stored. */
  resolveFile: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return typedApi.POST("/api/argus/projects/{project_id}/setup/resolve", { ...at(id), body: { file: "" }, bodySerializer: () => form }).then((r) => unwrap(r) as ResolvedCompanies);
  },
  runPlan: (id: string, addon?: string) => typedApi.GET("/api/argus/projects/{project_id}/run-plan", { params: { path: { project_id: id }, query: { addon } } }).then((r) => unwrap(r) as RunPlan),
  startRun: (id: string, body: RunStart) => typedApi.POST("/api/argus/projects/{project_id}/runs", { ...at(id), body }).then((r) => unwrap(r).run_id),
  runCompanies: (id: string, runId: string) =>
    typedApi.GET("/api/argus/projects/{project_id}/runs/{run_id}/companies", { params: { path: { project_id: id, run_id: runId } } }).then((r) => unwrap(r).companies as RunCompanyResult[]),
  decisions: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/decisions", at(id)).then((r) => unwrap(r) as DecisionCounts),
  compareSchema: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/schema/compare", at(id)).then((r) => unwrap(r) as SchemaComparison),
  takeSchema: (id: string, version: number, fields: string[]) =>
    storing(() => typedApi.POST("/api/argus/projects/{project_id}/schema/take", { ...at(id), body: { version, source_field_ids: fields } }).then((r) => unwrap(r) as Project)),
  useSchemaVersion: (id: string, version: number) =>
    storing(() => typedApi.POST("/api/argus/projects/{project_id}/schema/version", { ...at(id), body: { version } }).then((r) => unwrap(r) as Project)),
  matrix: (id: string, addon?: string) => typedApi.GET("/api/argus/projects/{project_id}/matrix", { params: { path: { project_id: id }, query: { years: 5, addon } } }).then((r) => unwrap(r) as ProjectMatrix),
  /** Stores a report of one of the project's companies; the next run reads it. */
  uploadDocument: (id: string, companyId: string, kind: Project["document_kinds"][number], file: File) => {
    const form = new FormData();
    form.append("company_id", companyId);
    form.append("doc_type", kind);
    form.append("file", file);
    return typedApi.POST("/api/argus/projects/{project_id}/documents", { ...at(id), body: { company_id: companyId, doc_type: kind, file: "" }, bodySerializer: () => form }).then((r) => unwrap(r));
  },
  bonds: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/bonds", at(id)).then((r) => unwrap(r).bonds as Bond[]),
  bondsOnOffer: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/bonds/on-offer", at(id)).then((r) => unwrap(r).bonds as HeldBond[]),
  acceptWithoutReport: (id: string, securityId: string, fiscalYear: number) =>
    storing(() => typedApi.PUT("/api/argus/projects/{project_id}/bonds/{security_id}/accepted", { params: { path: { project_id: id, security_id: securityId } }, body: { fiscal_year: fiscalYear } }).then((r) => unwrap(r) as Project)),
  themes: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/themes", at(id)).then((r) => unwrap(r).themes as ProjectTheme[]),
  takeTheme: (id: string, theme: string) => storing(() => typedApi.POST("/api/argus/projects/{project_id}/themes/{theme_id}/take", { params: { path: { project_id: id, theme_id: theme } } }).then((r) => unwrap(r) as Project)),
  /** Removes a version that waits; the one taken before stays. */
  dropTheme: (id: string, theme: string) => storing(() => typedApi.POST("/api/argus/projects/{project_id}/themes/{theme_id}/drop", { params: { path: { project_id: id, theme_id: theme } } }).then((r) => unwrap(r) as Project)),
  datasets: (id: string) => typedApi.GET("/api/argus/projects/{project_id}/datasets", at(id)).then((r) => unwrap(r).datasets as DatasetInfo[]),
  createDataset: (id: string, year: number, addon?: string) => storing(() => typedApi.POST("/api/argus/projects/{project_id}/datasets", { ...at(id), body: { year, addon_id: addon } }).then((r) => unwrap(r))),
  downloadDataset: (id: string, version: number) => downloadFile(`${API_BASE}/api/argus/projects/${encodeURIComponent(id)}/datasets/${version}.csv`, `${id}-dataset-${version}.csv`),
};

export const projectKeys = {
  all: ["argus", "projects"] as const,
  one: (id: string) => ["argus", "projects", id] as const,
  readiness: (id: string, addon?: string) => ["argus", "projects", id, "readiness", ...(addon ? [addon] : [])] as const,
  results: (id: string, addon?: string, sector?: string) => ["argus", "projects", id, "results", ...(addon ? [addon] : []), ...(sector ? [`sector:${sector}`] : [])] as const,
  dryRun: (id: string, wid: string) => ["argus", "projects", id, "workbench", wid] as const,
  calibration: (id: string) => ["argus", "projects", id, "calibration"] as const,
  schemaCheck: (id: string) => ["argus", "projects", id, "schema-check"] as const,
  calibrationStatus: (id: string) => ["argus", "projects", id, "calibration-status"] as const,
  tries: (id: string) => ["argus", "projects", id, "tries"] as const,
  finalCheck: (id: string) => ["argus", "projects", id, "final-check"] as const,
  findings: (id: string) => ["argus", "projects", id, "findings"] as const,
  runPlan: (id: string, addon?: string) => ["argus", "projects", id, "run-plan", addon ?? ""] as const,
  runCompanies: (id: string, runId: string) => ["argus", "projects", id, "run-companies", runId] as const,
  decisions: (id: string) => ["argus", "projects", id, "decisions"] as const,
  compare: (id: string) => ["argus", "projects", id, "compare"] as const,
  matrix: (id: string, addon?: string) => ["argus", "projects", id, "matrix", addon ?? ""] as const,
  bonds: (id: string) => ["argus", "projects", id, "bonds"] as const,
  themes: (id: string) => ["argus", "projects", id, "themes"] as const,
  datasets: (id: string) => ["argus", "projects", id, "datasets"] as const,
};

export const projectsQuery = queryOptions({ queryKey: projectKeys.all, queryFn: projectApi.list, staleTime: 30_000 });
export const projectQuery = (id: string) => queryOptions({ queryKey: projectKeys.one(id), queryFn: () => projectApi.get(id), staleTime: 0 });
export const latestCalibrationQuery = (id: string) => queryOptions({ queryKey: projectKeys.calibration(id), queryFn: () => projectApi.latestCalibration(id), staleTime: 0 });
export const latestSchemaCheckQuery = (id: string) => queryOptions({ queryKey: projectKeys.schemaCheck(id), queryFn: () => projectApi.latestSchemaCheck(id), staleTime: 0 });
export const projectResultsQuery = (id: string, addon?: string, sector?: string) => queryOptions({ queryKey: projectKeys.results(id, addon, sector), queryFn: () => projectApi.results(id, addon, sector), staleTime: 0 });

export const runPlanQuery = (id: string, addon?: string) => queryOptions({ queryKey: projectKeys.runPlan(id, addon), queryFn: () => projectApi.runPlan(id, addon), staleTime: 0 });
/** The project's values of its newest five years. */
export const matrixQuery = (id: string, addon?: string) => queryOptions({ queryKey: projectKeys.matrix(id, addon), queryFn: () => projectApi.matrix(id, addon), staleTime: 0 });

export const themesQuery = (id: string) => queryOptions({ queryKey: projectKeys.themes(id), queryFn: () => projectApi.themes(id), staleTime: 0 });

export const projectHref = (id: string, tab = "") => `#/argus/projects/${id}${tab ? `/${tab}` : ""}`;

/** The tabs of a project's head, in order. */
export const PROJECT_TABS: [tab: string, label: string][] = [["", "Overview"], ["setup", "Setup"], ["workbench", "Workbench"], ["runs", "Runs"], ["review", "Review"], ["calculations", "Calculations"], ["results", "Results"], ["calibration", "Calibration"]];
/** The tabs of a phone; the others need the width of a desk. */
export const PHONE_TABS = ["", "runs", "review", "results"];

/** What a run still lacks, in the words of its place on the Setup page. */
export const missingCompanies = (p: Project) => p.universe.length === 0;
export const missingSchema = (p: Project) => p.schema_ref === null;

/** The schemas a run can read, the first by default. The main schema is not one of them once a newer version of its theme is taken. */
export function runSchemas(p: Project): { addonId: string; label: string }[] {
  const themeOf = (schemaId: string) => schemaId.replace(/_v\d+$/, "");
  const main = p.source_schema_ref?.schema_id ?? "";
  const versions = p.setup.sources.filter((s) => s.kind === "theme" && s.schema_ref && p.setup.themes_taken.includes(s.id ?? "") && themeOf(s.schema_ref.schema_id) === themeOf(main));
  const now = versions.find((s) => s.schema_ref!.schema_id === main);
  const isNewer = (a: Project["addons"][number]) => versions.some((s) => s.schema_ref!.schema_id === a.source_schema_ref.schema_id);
  const newer = versions.length > 0 && !now ? p.addons.filter(isNewer) : [];
  const addons = [...newer, ...p.addons.filter((a) => !newer.includes(a))].map((a) => ({ addonId: a.addon_id, label: a.label }));
  return newer.length ? addons : [{ addonId: "", label: now?.label ?? "Main schema" }, ...addons];
}

/** A project a request answered with takes the place of the stored one everywhere. */
export function putProject(queryClient: QueryClient, next: Project) {
  queryClient.setQueryData(projectKeys.one(next.project_id), next);
  void queryClient.invalidateQueries({ queryKey: projectKeys.all });
}

/** A run started from the project; a dry run of its workbench is not one of them. */
export const isProjectRun = (r: Pick<RunManifest, "params">, id: string): boolean => r.params?.project_id === id && !r.params?.workbench_id;

// --- Settings: the project's deviations from the default profile ---

type Choices = readonly (readonly [string, string])[];
export type SettingRow = { key: keyof ArgusProfileSettings; label: string; kind: "choice" | "number" | "text" | "flag"; choices?: Choices; min?: number; max?: number; step?: number };

export const SETTING_ROWS: SettingRow[] = [
  { key: "mode", label: "Quality", kind: "choice", choices: MODES },
  { key: "cost_limit_usd", label: "Cost limit", kind: "number", min: 0.01, max: 100000, step: 1 },
  { key: "parser", label: "PDF reader", kind: "choice", choices: PARSERS },
  { key: "ocr", label: "Read scanned pages (OCR)", kind: "choice", choices: OCR },
  { key: "vision_model", label: "Page image model", kind: "text" },
  { key: "tagged_first", label: "Tagged SEC values first", kind: "flag" },
  { key: "model", label: "Extractor model", kind: "text" },
  { key: "search", label: "Search", kind: "choice", choices: SEARCHES },
  { key: "reranker", label: "Reranker", kind: "choice", choices: RERANKERS },
  { key: "rerank_candidates", label: "Passages the reranker sees", kind: "number", min: 5, max: 200, step: 1 },
  { key: "reading", label: "What the model reads", kind: "choice", choices: READINGS },
  { key: "passages_per_field", label: "Evidence passages", kind: "number", min: 1, max: 50, step: 1 },
  { key: "pages_per_field", label: "Pages per field", kind: "number", min: 1, max: 20, step: 1 },
  { key: "batch_size", label: "Fields per call", kind: "number", min: 0, max: 20, step: 1 },
  { key: "fields_per_call", label: "Checked fields per call, at most", kind: "number", min: 2, max: 40, step: 1 },
  { key: "second_model", label: "Second model checks", kind: "flag" },
  { key: "critical_review", label: "Critical review", kind: "flag" },
  { key: "verifier_model", label: "Verifier model", kind: "text" },
  { key: "adjudicator_model", label: "Adjudicator model", kind: "text" },
  { key: "quote_match", label: "Quote match, at least", kind: "number", min: 0.5, max: 1, step: 0.01 },
  { key: "send_below_score", label: "Send to review below score", kind: "number", min: 0, max: 1, step: 0.05 },
];

/** A setting as one cell shows it: a choice by its label, a flag as Yes or No, nothing as what the app uses then
 * (`app`), marked as its default. */
export function settingText(row: SettingRow, value: unknown, app: Partial<Record<SettingRow["key"], unknown>> = {}): string {
  if (value === null || value === undefined || value === "") return app[row.key] == null ? "Default" : `${settingText(row, app[row.key])} (default)`;
  if (row.key === "batch_size" && value === 0) return "One call per field";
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

export const DOC_KINDS: [Project["document_kinds"][number], string][] = [
  ["annual_report", "Annual report"], ["10-K", "Annual report (SEC 10-K)"], ["DEF-14A", "Proxy statement (DEF 14A)"], ["sustainability_report", "Sustainability report"], ["earnings_transcript", "Earnings transcript"],
  ["investor_presentation", "Investor presentation"], ["product_page", "Product page"], ["research_paper", "Research paper"], ["transition_plan", "Transition plan"], ["other", "Other"],
];

// --- Rules: the checks, thresholds and rules of the project's own schema, and its review rules ---

/** The check keys a project's rules page edits; a `nullable` key is cleared with an empty box, `min` is the smallest value taken. */
export const CHECK_KEYS = [
  { key: "min_value", label: "Minimum", nullable: true },
  { key: "max_value", label: "Maximum", nullable: true },
  { key: "prior_change_max", label: "Prior-year change", nullable: true, min: 0 },
  { key: "cross_source_tolerance", label: "Cross-source tolerance", nullable: false, min: 0 },
  { key: "sum_tolerance", label: "Sum tolerance", nullable: false, min: 0 },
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
