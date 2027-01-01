import type { FieldDefinition } from "../types";
import { NUMERIC } from "./fieldRules.ts";
import { fractionToPercent } from "./monitoringLabels.ts";

// Mirrors backend/arp/schemas/schema_template.py: what the one template of every schema still misses in a field; both are tested on
// backend/tests/fixtures/schema_template_gaps.json. And the names its entries have on the screens.

export type Whose = NonNullable<FieldDefinition["whose"]>;
export type Kind = NonNullable<FieldDefinition["value_kind"]>;
export const WHOSE_NAMES: Record<Whose, string> = { company: "Whole company", part: "A part", either: "Either" };
export const KIND_NAMES: Record<Kind, string> = { actual: "Actual", base_year: "Base year", target: "Target", change: "Change", either: "Either" };

const MIN_WORDS = 3;
const blank = (text: string | null | undefined) => !text?.trim();
export const isNumber = (field: Pick<FieldDefinition, "data_type">) => NUMERIC.includes(field.data_type);

/** A percentage, a change and a rate mean nothing without what they are measured against. */
export const needsMeasure = (f: Pick<FieldDefinition, "data_type" | "unit" | "value_kind">) =>
  isNumber(f) && (f.data_type === "percentage" || f.value_kind === "change" || /\/|\bper\b/.test(f.unit ?? ""));

/** The names of the entries the template still misses in `field`, in its order; none for a field made from others. */
export function openEntries(field: FieldDefinition): string[] {
  if (field.derived_rule || field.computed_from) return [];
  const number = isNumber(field);
  const part = field.whose === "part";
  const { min_value, max_value, non_negative } = field.check_config ?? {};
  const open: [string, boolean][] = [
    ["Field name", blank(field.name)],
    ["What it asks", blank(field.description)],
    ["Unit", field.data_type === "number" && blank(field.unit) && !field.unit_as_printed],
    ["Whose value", !field.object_type && !field.whose],
    ["Which part", part && blank(field.part)],
    ["Words for the part", part && !field.part_words?.length],
    ["Which value", number && !field.value_kind],
    ["Measured against", needsMeasure(field) && blank(field.measured_against)],
    ["What counts", blank(field.extraction_instructions)],
    ["What does not count", (number || field.data_type === "boolean") && blank(field.does_not_count)],
    ["Words for the value", (field.seed_keywords?.length ?? 0) < MIN_WORDS],
    ["Limits of the value", number && min_value == null && max_value == null && !non_negative],
  ];
  return open.filter(([, missing]) => missing).map(([name]) => name);
}

/** The fields of a schema that miss something, with what they miss. */
export const incompleteFields = (fields: FieldDefinition[]) =>
  fields.map((field) => ({ field, gaps: openEntries(field) })).filter(({ gaps }) => gaps.length > 0);

const STANDARD = { prior: 0.5, cross: 0.01 };
/** The limits of level 3 every number has without anybody setting them. */
export const STANDARD_LIMITS = `Every other number is flagged when it moves by more than ${fractionToPercent(STANDARD.prior)} % from the year before or differs by more than ${fractionToPercent(STANDARD.cross)} % from another source.`;

/** The fields with limits of level 3 that are not the standard, each with what its own limits say. */
export function plausibilityOf(fields: FieldDefinition[]): { field_id: string; name: string; sentences: string[] }[] {
  return fields.filter(isNumber).map(({ field_id, name, check_config }) => {
    const { prior_change_max: prior = STANDARD.prior, cross_source_tolerance: cross = STANDARD.cross } = check_config ?? {};
    const sentences = [
      prior === null && `${name} may move by any amount from the year before`,
      prior !== null && prior !== STANDARD.prior && `${name} moves by at most ${fractionToPercent(prior)} % from the year before`,
      cross !== STANDARD.cross && `${name} differs by at most ${fractionToPercent(cross)} % from another source`,
    ].filter((s) => s !== false);
    return { field_id, name, sentences };
  }).filter(({ sentences }) => sentences.length > 0);
}
