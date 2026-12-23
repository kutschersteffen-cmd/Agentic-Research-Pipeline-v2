import { DOC_KINDS } from "../../../lib/argusProjects";
import { ruleInputs } from "../../../lib/ruleSentence";
import { fieldPrefix, newSchemaId } from "../../data_hub/definitions/schemaEdit";
import type { DataPointSchema, DocType, FieldDataType, FieldDefinition } from "../../../types";

// The field editor of the Schema Workbench without React: what the form holds, how it becomes a field again, and which
// other fields read a field (spec schema-workbench-a, "Editing").

/** The names of the field types, in the order the editor offers them. */
export const TYPE_NAMES: Record<FieldDataType, string> = {
  number: "Number", currency_amount: "Amount", percentage: "Percent", boolean: "Yes or no", string: "Text", enum: "Choice", date: "Date",
};

export interface FieldForm {
  name: string;
  data_type: FieldDataType | "";
  unit: string;
  description: string;
  extraction_instructions: string;
  choices: string[];
  seed_keywords: string[];
  exclusion_keywords: string[];
  sections: string[];
  doc_types: DocType[];
}

export const EMPTY_FORM: FieldForm = {
  name: "", data_type: "", unit: "", description: "", extraction_instructions: "", choices: [], seed_keywords: [], exclusion_keywords: [], sections: [], doc_types: [],
};

/** The document types a field is read from; an empty list means all documents. */
export const docTypesOf = (field: FieldDefinition): DocType[] =>
  field.document_routing?.doc_types?.length ? field.document_routing.doc_types : field.source_doc_types;

export const docTypesText = (types: DocType[]) => types.map((t) => DOC_KINDS.find(([value]) => value === t)?.[1] ?? t).join(", ") || "All documents";

export const formOf = (field: FieldDefinition): FieldForm => ({
  name: field.name,
  data_type: field.data_type,
  unit: field.unit ?? "",
  description: field.description,
  extraction_instructions: field.extraction_instructions,
  choices: field.allowed_values ?? [],
  seed_keywords: field.seed_keywords,
  exclusion_keywords: field.exclusion_keywords ?? [],
  sections: field.document_routing?.sections ?? [],
  doc_types: docTypesOf(field),
});

export const sameForm = (a: FieldForm, b: FieldForm) => JSON.stringify(a) === JSON.stringify(b);

/** The label of the first input that must be filled and is not. */
export function missingLabel(form: FieldForm): string | null {
  if (!form.name.trim()) return "Field name";
  if (!form.data_type) return "Type";
  if (form.data_type === "enum" && !form.choices.length) return "Choices";
  if (!form.description.trim()) return "What it asks";
  return form.extraction_instructions.trim() ? null : "Extraction instructions";
}

const sameList = (a: string[], b: string[]) => a.length === b.length && a.every((x, i) => x === b[i]);

/** Where the document types and section headings of the form are stored. Untouched ones leave both attributes as they are; with headings
 * they belong to the routing, because only the routing can hold headings. */
function sources(field: FieldDefinition, form: FieldForm): Partial<FieldDefinition> {
  const before = docTypesOf(field);
  const routing = field.document_routing;
  const kept = before.filter((t) => form.doc_types.includes(t));
  const doc_types = [...kept, ...form.doc_types.filter((t) => !before.includes(t))];
  if (sameList(doc_types, before) && sameList(form.sections, routing?.sections ?? [])) return {};
  if (form.sections.length) return { document_routing: { ...routing, doc_types, sections: form.sections, fallback: routing?.fallback ?? true } };
  return { source_doc_types: doc_types, ...(routing && { document_routing: { ...routing, doc_types, sections: [] } }) };
}

/** `field` with what the form holds; every setting the form does not show stays as it is. */
export function applyForm(field: FieldDefinition, form: FieldForm): FieldDefinition {
  const changed: FieldDefinition = {
    ...field,
    name: form.name.trim(),
    data_type: form.data_type || field.data_type,
    description: form.description.trim(),
    extraction_instructions: form.extraction_instructions.trim(),
    seed_keywords: form.seed_keywords,
    ...sources(field, form),
  };
  if (form.unit.trim() !== (field.unit ?? "")) changed.unit = form.unit.trim() || null;
  if (form.data_type === "enum") changed.allowed_values = form.choices;
  else if (field.data_type === "enum") changed.allowed_values = null;
  if (form.exclusion_keywords.length || field.exclusion_keywords) changed.exclusion_keywords = form.exclusion_keywords;
  if (field.graph_keywords) changed.graph_keywords = field.graph_keywords.filter((k) => form.seed_keywords.includes(k));
  return changed;
}

/** `<schema id without sch_>_<name>`, with `_2`, `_3`, … when the schema has that id already. */
function fieldIdFor(schema: DataPointSchema, name: string): string {
  const id = `${fieldPrefix(schema.schema_id)}_${newSchemaId(name).replace(/^sch_/, "")}`;
  const taken = new Set(schema.fields.map((f) => f.field_id));
  let free = id;
  for (let n = 2; taken.has(free); n += 1) free = `${id}_${n}`;
  return free;
}

/** The fields of `schema` after the form is taken over: `field` changed, or without one a new field at the end. */
export function withField(schema: DataPointSchema, field: FieldDefinition | null, form: FieldForm): FieldDefinition[] {
  if (field) return schema.fields.map((f) => (f === field ? applyForm(f, form) : f));
  const blank: FieldDefinition = {
    field_id: fieldIdFor(schema, form.name), name: "", description: "", data_type: "string", unit: null, extraction_instructions: "",
    required: false, source_doc_types: [], seed_keywords: [],
  };
  return [...schema.fields, applyForm(blank, form)];
}

/** The ids of the fields that the rules, checks and formulas of `field` read. */
function readsOf(field: FieldDefinition): Set<string> {
  const { check_config: check, derived_rule: derived } = field;
  const ids = [
    check?.part_of, check?.sum_target_field, ...(check?.sum_of ?? []), ...(check?.le_of ?? []), ...(check?.ratio_of ?? []),
    ...(field.rules ?? []).flatMap(ruleInputs), ...(field.computed_from?.inputs ?? []), ...(derived?.all_of ?? []), ...(derived?.any_of ?? []),
    field.planned_field_id,
  ];
  return new Set(ids.filter((id): id is string => !!id));
}

/** Why `field` cannot be deleted from `fields`, or null when it can. */
export function deletionBlocked(field: FieldDefinition, fields: FieldDefinition[]): string | null {
  if (fields.length === 1) return "A schema needs at least one field.";
  const reader = fields.find((f) => f.field_id !== field.field_id && readsOf(f).has(field.field_id));
  return reader ? `${reader.name} uses this field in a rule. Change that rule first.` : null;
}
