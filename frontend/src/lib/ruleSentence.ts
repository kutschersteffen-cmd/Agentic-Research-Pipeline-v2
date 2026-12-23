import { formulaInputs, formulaSentence } from "./formulaSentence.ts";
import type { FieldDefinition, FieldRule, RuleScalar, RuleSuggestion, RuleSuggestions } from "../types";

// Mirrors backend/arp/checks/rules.py (rule_sentence, rule_inputs); both are tested on
// backend/tests/fixtures/rule_sentences.json.

// Booleans as YES/NO; numbers and strings as stored (String(50) is already "50").
const show = (v: RuleScalar) => (typeof v === "boolean" ? (v ? "YES" : "NO") : String(v));

export function ruleSentence(rule: FieldRule, fieldId: string, fields: FieldDefinition[]): string {
  if (rule.kind === "formula") return formulaSentence(rule, fields);
  const n = (id: string) => fields.find((f) => f.field_id === id)?.name ?? id; // unknown ids fall back to the id
  let body: string;
  if (rule.kind === "requires") {
    if (rule.equals == null && rule.when == null) return `${n(fieldId)} needs ${n(rule.field)}`;
    body = `needs ${n(rule.field)}${rule.equals == null ? "" : ` to be ${show(rule.equals)}`}.`;
  } else if (rule.kind === "threshold") body = `needs ${rule.conditions.map((c) => `${n(c.field)} ${c.op} ${show(c.value)}`).join(" and ")}.`;
  else if (rule.kind === "series") {
    const trend = rule.trend === "down" ? ", falling" : rule.trend === "up" ? ", rising" : "";
    body = `needs ${n(rule.field)} for ${rule.years} years up to the report year${trend}.`;
  } else if (rule.kind === "label") body = `${n(rule.field)} must not be ${rule.not_in.join(" or ")}.`;
  else {
    const ins = rule.inputs.map(n);
    const expr =
      {
        ratio_pct: `${ins[0]} ÷ ${ins[1]} × 100`,
        sum: ins.join(" + "),
        difference: `${ins[0]} − ${ins[1]}`,
        quotient: `${ins[0]} ÷ ${ins[1]}`,
        roll_forward: `its value a year earlier + ${ins[0]} − ${ins[1]}`,
      }[rule.formula as string] ?? `${rule.formula}(${ins.join(", ")})`;
    const within = rule.tolerance_pct == null ? show(rule.tolerance ?? 0) : `${show(rule.tolerance_pct)} %`;
    body = `${n(fieldId)} should equal ${expr}, within ${within}.`;
  }
  if (rule.when == null) return body[0].toUpperCase() + body.slice(1);
  return `When ${n(fieldId)} is ${show(rule.when)}: ${body}`;
}

/** Field ids the rule reads, in the order it names them; a formula may name the field that holds it. */
export function ruleInputs(rule: FieldRule): string[] {
  if (rule.kind === "formula") return formulaInputs(rule);
  const ids = rule.kind === "threshold" ? rule.conditions.map((c) => c.field) : rule.kind === "computed" ? rule.inputs : [rule.field];
  return [...new Set(ids)];
}

// Key order is irrelevant; array order is not.
const canon = (v: unknown): string => JSON.stringify(v, (_, x) => (x && typeof x === "object" && !Array.isArray(x) ? Object.fromEntries(Object.entries(x).sort(([a], [b]) => (a < b ? -1 : 1))) : x));

type Placed = { fieldId: string; rule: FieldRule };

/** Same checked field, kind, `when` and parameters; `rule_id` is ignored. */
export function sameRule(a: Placed, b: Placed): boolean {
  const bare = ({ rule_id: _id, when, ...rest }: FieldRule) => ({ ...rest, when: when ?? null });
  return a.fieldId === b.fieldId && canon(bare(a.rule)) === canon(bare(b.rule));
}

/** The suggested rules that `fields` do not hold yet and nobody dropped, each with the helper fields it names. */
export function openSuggestions(found: RuleSuggestions, fields: FieldDefinition[], dropped: RuleSuggestion[]): RuleSuggestion[] {
  const known: Placed[] = [
    ...fields.flatMap((f) => (f.rules ?? []).map((rule) => ({ fieldId: f.field_id, rule }))),
    ...dropped.map((d) => ({ fieldId: d.field_id, rule: d.rule })),
  ];
  return (found.rules ?? [])
    .filter((r) => !known.some((k) => sameRule(k, { fieldId: r.field_id, rule: r.rule })))
    .map((r) => ({ ...r, helper_fields: (found.helper_fields ?? []).filter((h) => h.field_id === r.field_id || ruleInputs(r.rule).includes(h.field_id)) }));
}
