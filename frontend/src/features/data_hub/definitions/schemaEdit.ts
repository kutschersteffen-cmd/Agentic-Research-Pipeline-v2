import { renameFormula } from "../../../lib/formulaSentence.ts";
import type { DataPointSchema, FieldDefinition, FieldRule, SchemaDraftKind } from "../../../types";

/** The transition rule book's mirror in the register: shown, never edited here. */
export const RULEBOOK_SCHEMA_ID = "sch_transition_rulebook";

// Pure helpers of the Schema Workbench: what changed between two versions, and how a new schema is made.

/** The attributes that say where a field is in its life, not what it says (so they never count as a change). */
const LIFECYCLE = new Set(["status", "version", "effective_from"]);

const attributes = (f: FieldDefinition) => f as unknown as Record<string, unknown>;

/** The attribute names whose values differ between two fields, sorted, lifecycle attributes left out. */
function differingAttributes(a: FieldDefinition, b: FieldDefinition): string[] {
  const [x, y] = [attributes(a), attributes(b)];
  return [...new Set([...Object.keys(x), ...Object.keys(y)])]
    .filter((k) => !LIFECYCLE.has(k) && JSON.stringify(x[k]) !== JSON.stringify(y[k]))
    .sort();
}

export interface SchemaChanges {
  added: FieldDefinition[];
  removed: FieldDefinition[];
  changed: { field: FieldDefinition; attributes: string[] }[];
}

/** Each field added, removed or changed from `previous` to `current`, in schema order. */
export function schemaChanges(previous: DataPointSchema, current: DataPointSchema): SchemaChanges {
  const before = new Map(previous.fields.map((f) => [f.field_id, f]));
  const ids = new Set(current.fields.map((f) => f.field_id));
  const changed: SchemaChanges["changed"] = [];
  for (const field of current.fields) {
    const was = before.get(field.field_id);
    const names = was ? differingAttributes(was, field) : [];
    if (names.length) changed.push({ field, attributes: names });
  }
  return {
    added: current.fields.filter((f) => !before.has(f.field_id)),
    removed: previous.fields.filter((f) => !ids.has(f.field_id)),
    changed,
  };
}

/** The tag of every field that is new or changed against the previous version. */
export function fieldTags(changes: SchemaChanges): Map<string, "new" | "changed"> {
  return new Map([
    ...changes.added.map((f) => [f.field_id, "new"] as const),
    ...changes.changed.map(({ field }) => [field.field_id, "changed"] as const),
  ]);
}

/** `sch_` and the name lower-cased, every run of other characters one `_`, trimmed of `_`. */
export const newSchemaId = (name: string) => `sch_${name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "")}`;

/** What the ids of fields built from a schema's name start with: its id without `sch_`, `f_` in front unless that is a letter. */
export function fieldPrefix(schemaId: string): string {
  const name = schemaId.replace(/^sch_/, "");
  return /^[a-z]/i.test(name) ? name : `f_${name}`;
}

/** The taxonomy and version a generated schema id (`sch_<taxonomy>_v<n>`) stands for. */
export function taxonomyOfSchemaId(schemaId: string): { taxonomy_id: string; version: number } | null {
  const match = /^sch_(.+)_v(\d+)$/.exec(schemaId);
  return match ? { taxonomy_id: match[1], version: Number(match[2]) } : null;
}

function renameRule(rule: FieldRule, rename: (id: string) => string): FieldRule {
  if (rule.kind === "formula") return renameFormula(rule, rename);
  if (rule.kind === "threshold") return { ...rule, conditions: rule.conditions.map((c) => ({ ...c, field: rename(c.field) })) };
  if (rule.kind === "computed") return { ...rule, inputs: rule.inputs.map(rename) };
  return { ...rule, field: rename(rule.field) };
}

function renameReferences(field: FieldDefinition, rename: (id: string) => string): FieldDefinition {
  const { check_config: check, derived_rule: derived } = field;
  const renamed: FieldDefinition = { ...field, field_id: rename(field.field_id) };
  if (field.rules) renamed.rules = field.rules.map((r) => renameRule(r, rename));
  if (field.during_extraction) renamed.during_extraction = field.during_extraction.map((key) => key.replace(/^le_of:(.*)$/, (_, id: string) => `le_of:${rename(id)}`));
  if (field.planned_field_id) renamed.planned_field_id = rename(field.planned_field_id);
  if (field.computed_from) renamed.computed_from = { ...field.computed_from, inputs: field.computed_from.inputs.map(rename) };
  if (derived) renamed.derived_rule = { ...derived, all_of: derived.all_of?.map(rename), any_of: derived.any_of?.map(rename) };
  if (check) {
    renamed.check_config = {
      ...check,
      part_of: check.part_of ? rename(check.part_of) : check.part_of,
      sum_target_field: check.sum_target_field ? rename(check.sum_target_field) : check.sum_target_field,
      sum_of: check.sum_of?.map(rename), le_of: check.le_of?.map(rename), ratio_of: check.ratio_of?.map(rename),
    };
  }
  return renamed;
}

/** A copy of `source` as a new schema: new field ids (`<fieldPrefix>_<field id>`, also where rules and checks name
 * them), every field a draft at version 1, so the copy shares no field row with its source. */
export function copySchema(source: DataPointSchema, schemaId: string, name: string): DataPointSchema {
  const prefix = fieldPrefix(schemaId);
  const ids = new Set(source.fields.map((f) => f.field_id));
  const rename = (id: string) => (ids.has(id) ? `${prefix}_${id}` : id);
  return {
    ...source, schema_id: schemaId, name, version: 1, release_flag: false, released_by: null, released_at: null,
    fields: source.fields.map((f) => ({ ...renameReferences(f, rename), version: 1, status: "draft" as const, effective_from: null })),
  };
}

// Schema from a document (spec schema-from-document): where a draft goes back to, and what its form holds.

/** The hash address to go to after a draft is saved: `returnTo` with `schema` and `draft` added to its query, or null when
 * there is no `returnTo` or it is not an address inside this app. */
export function returnAddress(returnTo: string | null, schemaId: string, draftId: string): string | null {
  if (!returnTo || !/^#?\/(?!\/)/.test(returnTo)) return null;
  const address = returnTo.replace(/^#/, "");
  const cut = address.indexOf("?");
  const params = new URLSearchParams(cut < 0 ? "" : address.slice(cut + 1));
  params.set("schema", schemaId);
  params.set("draft", draftId);
  return `${cut < 0 ? address : address.slice(0, cut)}?${params}`;
}

/** The file, kind and focus typed into the `From a document` fields. */
export interface DocumentInput {
  file: File | null;
  kind: SchemaDraftKind;
  focus: string;
}

export const NO_DOCUMENT: DocumentInput = { file: null, kind: "disclosures", focus: "" };
