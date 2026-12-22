/** Transition Intel workbench, slice 6 (spec transition-intel-workbench, Screen 7): API calls, types and pure
 * helpers for the Extraction Schemas studio. */
import { typedApi, unwrap } from "../api/typedClient";
import { PROJECT } from "./transitionWorkbench";

// --- Extraction Schemas (Screen 7) -------------------------------------------------------------------------

export const DATA_TYPES = ["number", "currency_amount", "percentage", "boolean", "enum", "string", "date"] as const;
export const DOC_TYPES = ["10-K", "DEF-14A", "sustainability_report", "earnings_transcript", "investor_presentation", "product_page", "research_paper", "transition_plan", "other"] as const;
const BUNDLED_PRESETS = ["sch_green_lowcarbon", "sch_eu_taxonomy", "transition_plan_indicators", "sch_transition_capex", "sch_transition_plan_actions", "sch_transition_delivery_kpis"];

export interface StudioField {
  field_id: string;
  name: string;
  description: string;
  data_type: (typeof DATA_TYPES)[number];
  unit?: string | null;
  allowed_values?: string[] | null;
  required: boolean;
  extraction_instructions: string;
  seed_keywords: string[];
  source_doc_types: string[];
  document_routing?: { doc_types?: string[]; sections: string[]; fallback: boolean } | null;
  xbrl_tags: string[];
  applicability_rules?: { sector_codes: string[]; countries: string[]; regimes: string[] } | null;
  check_config?: Record<string, unknown>;
  auto_accept_min: number;
  high_risk: boolean;
  status?: string;
  effective_from?: string | null;
  planned_field_id?: string | null;
  rules?: unknown[];
  derived_rule?: { all_of: string[]; any_of: string[]; min_true: number | null } | null;
  [k: string]: unknown;
}
export interface StudioSchema { schema_id: string; name: string; description: string; version: number; release_flag: boolean; fields: StudioField[]; [k: string]: unknown }

/** The invariants of `DataPointSchema` a person can break in the editor, worded as the API words them, keyed by
 * field_id (`""` for the schema itself). Publishing is disabled while any is listed. */
export function schemaErrors(s: StudioSchema): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  const add = (k: string, m: string) => { (out[k] ??= []).push(m); };
  if (!s.schema_id.trim()) add("", "schema_id is required");
  else if (BUNDLED_PRESETS.includes(s.schema_id)) add("", `preset id ${s.schema_id} is bundled`);
  if (!s.name.trim()) add("", "name is required");
  const byId = new Map<string, StudioField>();
  for (const f of s.fields) {
    if (!f.field_id.trim()) add(f.field_id, "field_id is required");
    else if (byId.has(f.field_id)) add(f.field_id, `${f.field_id}: field_id repeats`);
    byId.set(f.field_id, f);
  }
  for (const f of s.fields) {
    if (!f.name.trim()) add(f.field_id, "name is required");
    if (f.data_type === "enum" && !(f.allowed_values ?? []).length) add(f.field_id, "an enum field needs allowed_values");
    if (f.auto_accept_min < 0 || f.auto_accept_min > 1) add(f.field_id, "auto_accept_min must be between 0 and 1");
    const d = f.derived_rule;
    if (!d) continue;
    if (f.data_type !== "boolean") add(f.field_id, "derived_rule needs a boolean field");
    const inputs = [...new Set([...d.all_of, ...d.any_of])];
    if (!inputs.length) add(f.field_id, "derived_rule: list the boolean field_ids it is derived from");
    if (d.min_true != null && (d.min_true < 1 || d.min_true > inputs.length)) add(f.field_id, `min_true must be between 1 and ${inputs.length}`);
    for (const i of inputs) {
      const src = byId.get(i);
      if (!src || i === f.field_id) add(f.field_id, `derived_rule names unknown or self field_id ${i}`);
      else if (src.data_type !== "boolean") add(f.field_id, `derived_rule input ${i} is not a boolean field`);
      else if (src.derived_rule) add(f.field_id, `derived_rule input ${i} is itself derived`);
    }
  }
  return out;
}

export const blankField = (n: number): StudioField => ({
  field_id: `ti_custom_${n}`, name: "", description: "", data_type: "boolean", unit: null, allowed_values: null, required: false,
  extraction_instructions: "", seed_keywords: [], source_doc_types: [], document_routing: null, xbrl_tags: [], applicability_rules: null,
  check_config: {}, auto_accept_min: 0.9, high_risk: false, status: "draft", effective_from: null, planned_field_id: null, rules: [], derived_rule: null,
});

// --- API ---------------------------------------------------------------------------------------------------

const pid = { project_id: PROJECT };
const as = <T>(r: unknown) => unwrap(r as never) as unknown as T;

export const slice6 = {
  compose: () => typedApi.GET("/api/transition-projects/{project_id}/schemas/compose", { params: { path: pid } }).then((r) => as<StudioSchema>(r)),
  publishPreset: (s: StudioSchema) =>
    typedApi.POST("/api/transition-projects/{project_id}/schemas/publish-preset", { params: { path: pid }, body: s as never })
      .then((r) => as<{ preset_id: string; registry_version: number; schema: StudioSchema }>(r)),
};
