/** Theme frameworks of Design Studio (spec design-studio-redesign, slice 2): types, API calls and the pure helpers the
 * list page and the builder share. */
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import type { S, Served } from "../types";

export type Framework = Served<S["FrameworkVersion"]>;
export type FrameworkSummary = Served<S["FrameworkSummary"]>;
export type Scoring = Served<S["FrameworkScoring"]>;
export type ScoringRule = Served<S["ScoringRule"]>;
export type Pillars = Served<S["FrameworkPillars"]>;
export type FrameworkTemplate = Served<S["FrameworkTemplate"]>;

/** The fields a person edits in the builder; the rest of a version is set by the server. `pillars` is read-only: it lists
 * the criteria of the framework's project, which are edited on the Barriers page. */
export type Fields = Pick<Framework, "name" | "description" | "standards" | "sectors" | "regions" | "unit" | "schema_id" | "scoring" | "rule_ids" | "pillar_map"> & {
  theme: S["FrameworkTheme"];
  esma_disclosures?: Framework["esma_disclosures"];
};

export const PILLARS: [keyof Pillars, string][] = [["regulation", "Regulation"], ["technology", "Technology"], ["demand", "Demand"], ["economics", "Economics"]];
export const STATUS_LABEL: Record<Framework["status"], string> = { draft: "Draft", to_ratify: "To ratify", live: "Live", retired: "Retired" };
export const BARRIER_VALUES = ["supports", "partly", "blocks"] as const;

// The generated response types mark every field the backend defaults as optional; a response always carries them.
const served = <T>(x: T) => x as Served<T>;

export const frameworksApi = {
  list: async () => served(unwrap(await typedApi.GET("/api/design-studio/frameworks"))).frameworks,
  get: async (id: string, version?: number) =>
    served(unwrap(await typedApi.GET("/api/design-studio/frameworks/{framework_id}", { params: { path: { framework_id: id }, query: version == null ? undefined : { version } } }))),
  create: async (f: Fields) => {
    const { name, theme, description, standards, sectors, regions, unit } = f;
    return served(unwrap(await typedApi.POST("/api/design-studio/frameworks", { body: { name, theme, description, standards, sectors, regions, unit } })));
  },
  save: async (f: Framework, fields: Fields) =>
    served(unwrap(await typedApi.PUT("/api/design-studio/frameworks/{framework_id}/versions/{version}", { params: { path: { framework_id: f.framework_id, version: f.version } }, body: fields }))),
  newVersion: async (id: string) => served(unwrap(await typedApi.POST("/api/design-studio/frameworks/{framework_id}/versions", { params: { path: { framework_id: id } } }))),
  submit: async (f: Framework) => served(unwrap(await typedApi.POST("/api/design-studio/frameworks/{framework_id}/versions/{version}/submit", { params: { path: { framework_id: f.framework_id, version: f.version } } }))),
  ratify: async (f: Framework) => served(unwrap(await typedApi.POST("/api/design-studio/frameworks/{framework_id}/versions/{version}/ratify", { params: { path: { framework_id: f.framework_id, version: f.version } } }))),
  sendBack: async (f: Framework) => served(unwrap(await typedApi.POST("/api/design-studio/frameworks/{framework_id}/versions/{version}/return", { params: { path: { framework_id: f.framework_id, version: f.version } } }))),
};

export const templatesApi = {
  list: async () => served(unwrap(await typedApi.GET("/api/design-studio/framework-templates"))).templates,
};

/** The criteria a template creates: its texts per pillar, all in the template's first sector. */
export const templateCriteria = (t: FrameworkTemplate) =>
  PILLARS.flatMap(([pillar]) => t.pillars[pillar].map((criterion) => ({ pillar, sector: t.sectors[0], criterion })));

/** A framework nobody has saved yet. Its scoring is empty on purpose: the first save sends only step 1 and the server
 * answers with the default scoring. */
export const BLANK_FIELDS: Fields = {
  name: "", theme: { source: "blank" }, description: "", standards: [], sectors: [], regions: [], unit: "", schema_id: null,
  scoring: {
    components: [], rules: [], grades: [],
    architecture: "pillar", paradigm: "weighted",
    scale_config: { min: 0, max: 100, unit: "%" },
    flat_config: { mode: "pct", mandatory_policy: "flag", mandatory_cap: 45, mandatory_override_grade: null },
    staged_config: { stages: 4, unlock_pct: 75, require_mandatory_per_stage: true },
    power_mean_p: 1, matrix_config: {}, notching_config: {}, ladder_config: {}, canvas_graph: null,
  },
  rule_ids: [], pillar_map: {},
};

export function fieldsOf(f: Fields): Fields {
  const { name, theme, description, standards, sectors, regions, unit, schema_id, scoring, rule_ids, pillar_map, esma_disclosures } = f;
  return { name, theme, description, standards, sectors, regions, unit, schema_id, scoring, rule_ids, pillar_map, ...(esma_disclosures ? { esma_disclosures } : {}) };
}

export interface SchemaChoice {
  id: string;
  name: string;
}

/** The schemas a framework can use: the Schema Workbench's rows by name, then the bundled presets that are not rows. */
export function useSchemaChoices(): SchemaChoice[] | undefined {
  const overview = useQuery({ queryKey: ["schemas-overview"], queryFn: api.schemasOverview });
  const presets = useQuery({ queryKey: ["presets"], queryFn: api.listPresets });
  if (!overview.data || !presets.data) return undefined;
  const rows = [...overview.data].sort((a, b) => a.name.localeCompare(b.name)).map((r) => ({ id: r.schema_id, name: r.name }));
  const taken = new Set(rows.map((r) => r.id));
  const extra = presets.data.filter((p) => !taken.has(p.preset_id)).sort((a, b) => a.name.localeCompare(b.name)).map((p) => ({ id: p.preset_id, name: p.name }));
  return [...rows, ...extra];
}

/** A comma-separated text field as a list: trimmed, empty parts dropped. */
export const parseList = (text: string): string[] => text.split(",").map((s) => s.trim()).filter(Boolean);

export const weightTotal = (s: Scoring): number => s.components.reduce((sum, c) => sum + (Number(c.weight) || 0), 0);

export const criteriaCount = (p: Pillars): number => PILLARS.reduce((n, [key]) => n + p[key].length, 0);

const SIGN: Record<string, string> = { gt: ">", gte: "≥", lt: "<", lte: "≤", eq: "=" };
export const COMPARATORS: [ScoringRule["comparator"], string][] = [["gt", ">"], ["gte", "≥"], ["lt", "<"], ["lte", "≤"], ["eq", "="], ["missing", "is missing"], ["present", "is present"]];
export const ACTIONS: [ScoringRule["action"], string][] = [["cap", "Cap the score at"], ["floor", "Floor the score at"], ["add", "Add"], ["subtract", "Subtract"], ["set_grade", "Set the grade to"]];

export const FEASIBILITY: [string, string][] = [["score", "Feasibility"], ["blocked_share_pct", "Blocked share"]];

/** Names a rule can read, by `reads`: `names` maps indicator and metric ids to labels. */
function fieldLabel(rule: Pick<ScoringRule, "reads" | "field">, names: Record<string, string>): string {
  if (rule.reads === "barrier") return rule.field === "any_pillar" ? "Any pillar" : PILLARS.find(([key]) => key === rule.field)?.[1] ?? rule.field;
  if (rule.reads === "feasibility") return FEASIBILITY.find(([key]) => key === rule.field)?.[1] ?? rule.field;
  return names[rule.field] ?? rule.field;
}

export function whenText(rule: ScoringRule, names: Record<string, string>): string {
  const label = fieldLabel(rule, names);
  if (rule.comparator === "missing") return `${label} is missing`;
  if (rule.comparator === "present") return `${label} is present`;
  return `${label} ${SIGN[rule.comparator]} ${rule.value}`;
}

export function thenText(rule: ScoringRule): string {
  const word = ACTIONS.find(([key]) => key === rule.action)?.[1] ?? rule.action;
  return `${word} ${rule.amount}`;
}
