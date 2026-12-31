import type { FieldDefinition, FormulaRule } from "../types";
import { ruleInputs, ruleSentence } from "./ruleSentence.ts";

// Mirrors backend/arp/checks/field_rules.py: the rules of a schema as one list; both are tested on
// backend/tests/fixtures/field_rules.json.

export interface SchemaRule {
  /** Unique within its field: `le_of:<field id>`, `sum_of`, `range`, …, `rule:<rule id>`. */
  key: string;
  /** The field that holds the rule. */
  field_id: string;
  sentence: string;
  /** The other fields it reads. */
  reads: string[];
  /** It already applies while the field is extracted. */
  during: boolean;
  /** The level of the template's check rules it belongs to. */
  level: Level;
}

/** The three levels of check rules, in the order of the template. The third only leaves a note. */
export const LEVELS = [[1, "Each value"], [2, "Values against each other"], [3, "Plausibility"]] as const;
export type Level = (typeof LEVELS)[number][0];

/** Names one rule within a schema. */
export const ruleIdOf = (rule: Pick<SchemaRule, "field_id" | "key">) => `${rule.field_id}/${rule.key}`;

/** The typed rule a key names; none for a check. */
export const typedRule = (field: FieldDefinition | undefined, key: string) => field?.rules?.find((r) => key === `rule:${r.rule_id}`);

/** The formula rule that `rule` names; undefined for a rule of another kind. */
export function formulaOf(rule: Pick<SchemaRule, "field_id" | "key">, fields: FieldDefinition[]): FormulaRule | undefined {
  const typed = typedRule(fields.find((f) => f.field_id === rule.field_id), rule.key);
  return typed?.kind === "formula" ? typed : undefined;
}

/** Whether a broken rule only leaves a note at the value; only a formula rule can. */
export const isNoteOnly = (rule: Pick<SchemaRule, "field_id" | "key">, fields: FieldDefinition[]) => formulaOf(rule, fields)?.if_broken === "note";

/** The field types a rule can calculate with. */
export const NUMERIC = ["number", "currency_amount", "percentage"];

export const unitOf = (field: FieldDefinition) => field.unit || (field.data_type === "percentage" ? "%" : "");
const withUnit = (value: number, field: FieldDefinition) => `${value} ${unitOf(field)}`.trimEnd();

function rangeSentence(field: FieldDefinition): string {
  const { min_value: low, max_value: high } = field.check_config!;
  if (low == null) return `${field.name} is at most ${withUnit(high!, field)}`;
  if (high == null) return `${field.name} is at least ${withUnit(low, field)}`;
  return `${field.name} is between ${low} and ${withUnit(high, field)}`;
}

/** The checks a person can set on `field`, each with the fields it reads and its sentence. */
function checksOf(field: FieldDefinition, name: (id: string) => string): [key: string, reads: string[], sentence: string][] {
  const c = field.check_config;
  if (!c) return [];
  const parts = c.sum_of ?? [];
  const notLarger = (id: string) => `${field.name} is not larger than ${name(id)}`;
  const out = (c.le_of ?? []).map((id): [string, string[], string] => [`le_of:${id}`, [id], notLarger(id)]);
  const toTarget = c.sum_target != null || !!c.sum_target_field;
  if (parts.length && !toTarget) out.push(["sum_of", parts, `${parts.map(name).join(" + ")} add up to ${field.name}`]);
  if (c.min_value != null || c.max_value != null) out.push(["range", [], rangeSentence(field)]);
  if (c.non_negative) out.push(["non_negative", [], `${field.name} is not negative`]);
  if (c.part_of) out.push(["part_of", [c.part_of], notLarger(c.part_of)]);
  if (c.ratio_of?.length === 2) out.push(["ratio_of", c.ratio_of, `${field.name} is ${name(c.ratio_of[0])} as a share of ${name(c.ratio_of[1])}`]);
  if (parts.length && toTarget) {
    const target = c.sum_target_field ? name(c.sum_target_field) : withUnit(c.sum_target!, field);
    out.push(["sum_target", [...parts, ...(c.sum_target_field ? [c.sum_target_field] : [])], `${parts.map(name).join(", ")} and ${field.name} add up to ${target}`]);
  }
  return out;
}

/** Every rule of a schema's fields, in the order of the field that holds it. */
export function schemaRules(fields: FieldDefinition[]): SchemaRule[] {
  const name = (id: string) => fields.find((f) => f.field_id === id)?.name ?? id;
  return fields.flatMap((field) => {
    const notes = (field.rules ?? []).filter((r) => r.kind === "formula" && r.if_broken === "note").map((r) => `rule:${r.rule_id}`);
    const levelOf = (key: string): Level => (key === "range" || key === "non_negative" ? 1 : notes.includes(key) ? 3 : 2);
    const typed = (field.rules ?? []).map((r): [string, string[], string] => [`rule:${r.rule_id}`, ruleInputs(r).filter((id) => id !== field.field_id), ruleSentence(r, field.field_id, fields)]);
    return [...checksOf(field, name), ...typed].map(([key, reads, sentence]) =>
      ({ key, field_id: field.field_id, sentence, reads, during: !!field.during_extraction?.includes(key), level: levelOf(key) }));
  });
}
