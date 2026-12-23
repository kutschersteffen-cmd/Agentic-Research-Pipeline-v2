import { NUMERIC, ruleIdOf, schemaRules, typedRule, unitOf, type SchemaRule } from "../../../lib/fieldRules";
import { asksReport } from "../../../lib/formulaSentence";
import { fractionToPercent, percentToFraction } from "../../../lib/monitoringLabels";
import type { FieldDefinition, FieldRule, RuleSuggestion } from "../../../types";
import type { FormulaInput } from "./formulaForm";

// The rule editor of the Schema Workbench without React: what the form holds, which fields it offers, and how a rule is stored
// (spec schema-workbench-a, "Rules").

export type RuleKind = "compare" | "sum" | "range" | "needs" | "formula";
export const KIND_NAMES: Record<RuleKind, string> = {
  compare: "Compare two fields", sum: "Parts add up", range: "Value in a range", needs: "Needs another field", formula: "Formula",
};

export interface RuleForm {
  kind: RuleKind;
  /** Compare: the first field. Parts: the total. Range: the field. Needs: the field that needs another. */
  field: string;
  /** Compare: the second field. Needs: the needed field. */
  other: string;
  /** Compare: `field` must not be smaller than `other`, instead of not larger. */
  notSmaller: boolean;
  parts: string[];
  /** Per cent of the total. */
  tolerance: string;
  min: string;
  max: string;
  during: boolean;
  /** Formula: what was changed so far; missing while it still is what it started with (`useFormula`). */
  formula?: FormulaInput;
}

export const newRuleForm = (kind: RuleKind): RuleForm =>
  ({ kind, field: "", other: "", notSmaller: false, parts: [], tolerance: "1", min: "", max: "", during: false });

/** The form a stored rule is changed in, or null for a rule that has none. */
export function formOfRule(rule: SchemaRule, fields: FieldDefinition[]): RuleForm | null {
  const field = fields.find((f) => f.field_id === rule.field_id)!;
  const form = (kind: RuleKind, patch: Partial<RuleForm>): RuleForm => ({ ...newRuleForm(kind), field: rule.field_id, during: rule.during, ...patch });
  const { min_value, max_value, sum_tolerance = 0.01 } = field.check_config ?? {};
  if (rule.key.startsWith("le_of:")) return form("compare", { other: rule.reads[0] });
  if (rule.key === "sum_of") return form("sum", { parts: rule.reads, tolerance: String(fractionToPercent(sum_tolerance)) });
  if (rule.key === "range") return form("range", { min: String(min_value ?? ""), max: String(max_value ?? "") });
  const typed = typedRule(field, rule.key);
  if (typed?.kind === "formula") return form("formula", {});
  return typed?.kind === "requires" && typed.equals == null && typed.when == null ? form("needs", { other: typed.field }) : null;
}

/** The form `Edit rule` starts with. A rule without a form only has its `during`. */
export const formToChange = (rule: SchemaRule, fields: FieldDefinition[]): RuleForm => formOfRule(rule, fields) ?? { ...newRuleForm("compare"), during: rule.during };

// --- which fields can be chosen ----------------------------------------------------------------------------------

export const isMade = (f: FieldDefinition) => !!f.computed_from || !!f.derived_rule;
const sameUnit = (a: FieldDefinition, b: FieldDefinition) => a.data_type === b.data_type && (!unitOf(a) || !unitOf(b) || unitOf(a) === unitOf(b));

/** One field in a picker; `note` is its unit, or why it cannot be chosen. */
export interface Choice { id: string; name: string; note: string; disabled: boolean }

/** What a picker of the form offers: `field`, `other` or one more of the `parts`. */
export function choices(form: RuleForm, slot: "field" | "other" | "parts", fields: FieldDefinition[]): Choice[] {
  const numbersOnly = form.kind !== "needs";
  // A field made from others can hold a rule, but not "A needs B", and no other field's rule reads it.
  const mayBeMade = slot === "field" && numbersOnly && !form.notSmaller;
  const others = { field: form.kind === "sum" ? form.parts : [], other: [form.field], parts: [form.field, ...form.parts] }; // the first field of a pair is free to change
  const taken = others[slot].filter(Boolean);
  const beside = numbersOnly ? fields.filter((f) => taken.includes(f.field_id)) : [];
  return fields.filter((f) => !numbersOnly || NUMERIC.includes(f.data_type)).map((f) => {
    const why = !mayBeMade && isMade(f) ? "made from other fields"
      : taken.includes(f.field_id) ? "chosen above"
      : beside.some((b) => !sameUnit(b, f)) ? "other unit" : "";
    return { id: f.field_id, name: f.name, note: why || unitOf(f), disabled: !!why };
  });
}

// --- whether the form is a rule ----------------------------------------------------------------------------------

const TYPE_WORDS: Partial<Record<string, string>> = { number: "a number", currency_amount: "an amount", percentage: "a percentage" };

function unitProblem(used: FieldDefinition[]): string | null {
  for (const [i, a] of used.entries()) {
    const b = used.slice(i + 1).find((f) => !sameUnit(a, f));
    if (!b) continue;
    const is = (f: FieldDefinition) => (a.data_type === b.data_type ? `in ${unitOf(f)}` : TYPE_WORDS[f.data_type]);
    return `${a.name} is ${is(a)}, ${b.name} is ${is(b)}. Choose two fields with the same unit.`;
  }
  return null;
}

/** An empty input is no limit; text that is no number is NaN. */
const limit = (text: string) => (text.trim() ? Number(text) : null);

function isFilled({ kind, field, other, parts, min, max }: RuleForm): boolean {
  if (!field) return false;
  if (kind === "sum") return parts.length > 0;
  if (kind === "range") return (limit(min) ?? limit(max)) !== null && ![limit(min), limit(max)].some(Number.isNaN);
  return !!other;
}

/** The field that holds the rule and the rule's key in it, for a typed rule without its id. */
function placeOf(form: RuleForm): { holder: string; key: string } {
  if (form.kind === "compare") return form.notSmaller ? { holder: form.other, key: `le_of:${form.field}` } : { holder: form.field, key: `le_of:${form.other}` };
  return { holder: form.field, key: { sum: "sum_of", range: "range", needs: "rule:", formula: "rule:" }[form.kind] };
}

/** Whether `holder` has such a rule already, other than `old`, the one being changed. */
function isDouble(form: RuleForm, fields: FieldDefinition[], old: SchemaRule | null): boolean {
  const { holder, key } = placeOf(form);
  const others = schemaRules(fields).filter((r) => r.field_id === holder && !(old?.field_id === holder && old.key === r.key));
  if (form.kind === "needs") return others.some((r) => formOfRule(r, fields)?.other === form.other && r.key.startsWith("rule:"));
  // A sum to a target is stored with the same parts, so a field has one or the other.
  return others.some((r) => r.key === key || (form.kind === "sum" && r.key === "sum_target"));
}

/** Whether the rule can be stored, and what to say when a person has to change something first. */
export function checkForm(form: RuleForm, fields: FieldDefinition[], old: SchemaRule | null): { ok: boolean; problem: string | null } {
  const byId = (id: string) => fields.find((f) => f.field_id === id);
  const used = (form.kind === "sum" ? [form.field, ...form.parts] : form.kind === "compare" ? [form.field, form.other] : []).map(byId).filter((f) => !!f);
  const wrongUnit = unitProblem(used);
  if (wrongUnit) return { ok: false, problem: wrongUnit };
  if (!isFilled(form)) return { ok: false, problem: null };
  if (form.kind === "sum" && form.parts.length < 2) return { ok: false, problem: "Choose at least two parts." };
  if (form.kind === "sum" && !(form.tolerance.trim() && Number(form.tolerance) >= 0 && Number(form.tolerance) <= 100)) return { ok: false, problem: "The allowed difference is a number from 0 to 100." };
  const [low, high] = [limit(form.min), limit(form.max)];
  if (form.kind === "range" && low !== null && high !== null && low > high) return { ok: false, problem: "The lowest value is larger than the highest value." };
  if (isDouble(form, fields, old)) return { ok: false, problem: `${byId(placeOf(form).holder)?.name} already has such a rule. Change that one.` };
  // A field picked before `Must be` or the other field changed may be one this rule cannot use.
  const picked = [...choices(form, "field", fields).filter((c) => c.id === form.field), ...choices(form, "other", fields).filter((c) => c.id === form.other)];
  const barred = picked.find((c) => c.disabled);
  if (barred) return { ok: false, problem: barred.note === "chosen above" ? "Choose two different fields." : `${barred.name} is made from other fields. Choose another field.` };
  return { ok: true, problem: null };
}

/** Why a rule cannot apply during extraction. */
export const NOT_DURING = {
  made: "Not for a field that is made from other fields: ARP does not read it.",
  asks: "Not possible here: a rule with a question to the report applies after extraction.",
};
const asks = (rule: FieldRule | undefined) => rule?.kind === "formula" && asksReport(rule);

/** Whether a rule of the schema could apply during extraction. */
export function mayApplyDuring(rule: Pick<SchemaRule, "field_id" | "key">, fields: FieldDefinition[]): boolean {
  const holder = fields.find((f) => f.field_id === rule.field_id);
  return !!holder && !isMade(holder) && !asks(typedRule(holder, rule.key));
}

/** A field that is made from other fields is never read, so the rules it holds can only apply afterwards. `rule` is one without a form. */
export function onlyAfter(form: RuleForm, fields: FieldDefinition[], rule?: SchemaRule | null): boolean {
  const holder = rule ? rule.field_id : placeOf(form).holder;
  return fields.some((f) => f.field_id === holder && isMade(f));
}

// --- how it is stored --------------------------------------------------------------------------------------------

type Check = NonNullable<FieldDefinition["check_config"]>;

/** What is left of a check when its rule is deleted. */
const CLEARED: Record<string, Partial<Check>> = {
  sum_of: { sum_of: [], sum_partial: false }, sum_target: { sum_of: [], sum_target: null, sum_target_field: null },
  range: { min_value: null, max_value: null }, non_negative: { non_negative: false }, part_of: { part_of: null }, ratio_of: { ratio_of: [] },
};

const change = (fields: FieldDefinition[], id: string, edit: (f: FieldDefinition) => Partial<FieldDefinition>) =>
  fields.map((f) => (f.field_id === id ? { ...f, ...edit(f) } : f));

/** The list with `item` where `old` stood, or at its end. */
const put = <T>(list: T[], old: T | undefined, item: T): T[] =>
  (old !== undefined && list.includes(old) ? list.map((x) => (x === old ? item : x)) : [...list, item]);

/** The marks of `field` when `key` takes the place of `old` (the same key, when only the mark changes). */
const marks = (field: FieldDefinition, old: string | undefined, key: string, during: boolean): string[] => {
  const list = field.during_extraction ?? [];
  return during && !isMade(field) ? put(list, old, key) : list.filter((k) => k !== old);
};

/** `fields` with the mark "during extraction" of `rule` set or taken away. */
export const withApplies = (fields: FieldDefinition[], rule: SchemaRule, during: boolean) =>
  change(fields, rule.field_id, (f) => ({ during_extraction: marks(f, rule.key, rule.key, during) }));

/** `fields` without `rule`. */
export function withoutRule(fields: FieldDefinition[], rule: SchemaRule): FieldDefinition[] {
  return change(withApplies(fields, rule, false), rule.field_id, (f) => {
    if (rule.key.startsWith("rule:")) return { rules: f.rules?.filter((r) => r !== typedRule(f, rule.key)) };
    const cleared = rule.key.startsWith("le_of:") ? { le_of: f.check_config?.le_of?.filter((id) => `le_of:${id}` !== rule.key) } : CLEARED[rule.key];
    return { check_config: { ...f.check_config, ...cleared } as Check };
  });
}

/** The id of a typed rule: a changed one keeps its own. */
export const typedId = (old: SchemaRule | null, newId: string) => (old?.key.startsWith("rule:") ? old.key.slice("rule:".length) : newId);

/** `fields` with the rule `key` at `holder`, in the place of `old` when it changes that one, and the `ruleIdOf` that rule. `edit` puts
 * the rule into the field; `oldKey` is the rule it replaces there. */
function placed(
  fields: FieldDefinition[], { holder, key }: { holder: string; key: string }, during: boolean, old: SchemaRule | null,
  edit: (f: FieldDefinition, oldKey: string | undefined) => Partial<FieldDefinition>,
): { fields: FieldDefinition[]; id: string } {
  const oldKey = old?.field_id === holder ? old.key : undefined;
  const next = change(old && !oldKey ? withoutRule(fields, old) : fields, holder, (f) => ({ during_extraction: marks(f, oldKey, key, during), ...edit(f, oldKey) }));
  return { fields: next, id: ruleIdOf({ field_id: holder, key }) };
}

/** `fields` with a typed rule at `holder`, in the place of `old` when it changes that one, and the `ruleIdOf` that rule. */
export function withTyped(fields: FieldDefinition[], holder: string, rule: FieldRule, during: boolean, old: SchemaRule | null) {
  return placed(fields, { holder, key: `rule:${rule.rule_id}` }, during && !asks(rule), old, (f, oldKey) => ({ rules: put(f.rules ?? [], oldKey ? typedRule(f, oldKey) : undefined, rule) }));
}

/** `fields` with the rule of the form, in the place of `old` when it changes that one, and the `ruleIdOf` that rule.
 * `newId` names a new typed rule. A formula goes in with `withTyped`: only the server can read it. */
export function withRule(fields: FieldDefinition[], form: RuleForm, old: SchemaRule | null, newId: string): { fields: FieldDefinition[]; id: string } {
  if (form.kind === "needs") return withTyped(fields, form.field, { rule_id: typedId(old, newId), kind: "requires", field: form.other }, form.during, old);
  const place = placeOf(form);
  return placed(fields, place, form.during, old, (f, oldKey) => {
    const check = { ...f.check_config } as Check; // the server fills in what a field without checks lacks
    if (form.kind === "compare") check.le_of = put(check.le_of ?? [], oldKey?.slice("le_of:".length), place.key.slice("le_of:".length));
    else if (form.kind === "sum") Object.assign(check, { sum_of: form.parts, sum_tolerance: percentToFraction(Number(form.tolerance)) });
    else Object.assign(check, { min_value: limit(form.min), max_value: limit(form.max) });
    return { check_config: check };
  });
}

/** `fields` with a suggested rule and the helper fields it needs that are still missing, and the `ruleIdOf` that rule. */
export function withSuggestion(fields: FieldDefinition[], { field_id, rule, helper_fields }: RuleSuggestion): { fields: FieldDefinition[]; id: string } {
  const missing = helper_fields.filter((h) => !fields.some((f) => f.field_id === h.field_id));
  return {
    fields: change([...fields, ...missing], field_id, (f) => ({ rules: [...(f.rules ?? []), rule] })),
    id: ruleIdOf({ field_id, key: `rule:${rule.rule_id}` }),
  };
}

/** What the rule of the form will read like, or null while something is missing. */
export function previewOf(form: RuleForm, fields: FieldDefinition[], old: SchemaRule | null): SchemaRule | null {
  if (!checkForm(form, fields, old).ok) return null;
  const next = withRule(fields, form, old, "new");
  return schemaRules(next.fields).find((r) => ruleIdOf(r) === next.id) ?? null;
}
