import { formulaInputs } from "../../../lib/formulaSentence";
import { unitOf } from "../../../lib/fieldRules";
import type { FieldDefinition, FormulaRule, FormulaTree, RuleScalar, S } from "../../../types";
import { countOf } from "./tables";
import type { ReadyRule } from "./readyRules";
import { isMade } from "./ruleForm";

// The tab `Formula` of the rule editor without React (spec rule-formulas, "The editor"): what it holds, how a ready-made rule and a
// chosen field get into it, and the rule it becomes. The server reads the formula; nothing here does.

export type Checked = S["FormulaChecked"];
export type Problem = S["FormulaProblem"];
export type Expect = NonNullable<FormulaRule["examples"]>[number]["expect"];
export const OUTCOMES: Record<Checked["results"][number]["outcome"], string> =
  { kept: "Kept", broken: "Broken", not_checked: "Not checked", does_not_apply: "Does not apply" };

/** One example as it is typed; the keys are those of `FormulaReads`. */
export interface Example { values: Record<string, string>; expect: Expect }
export interface FormulaInput {
  formula: string;
  onlyIf: string;
  sectors: string;
  missing: NonNullable<FormulaRule["if_missing"]>;
  broken: NonNullable<FormulaRule["if_broken"]>;
  /** The field that was chosen under `Checked at field`; empty takes the first one the formula reads. */
  holder: string;
  examples: Example[];
}
export const NEW_FORMULA: FormulaInput = { formula: "", onlyIf: "", sectors: "", missing: "not_checked", broken: "review", holder: "", examples: [] };

// --- fields ------------------------------------------------------------------------------------------------------

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();
const named = (name: string, fields: FieldDefinition[]) => fields.filter((f) => same(f.name, name));

/** The fields a formula can read. */
export const readable = (fields: FieldDefinition[]) => fields.filter((f) => !isMade(f) && f.data_type !== "date");

/** A field as the formula names it: by its name, by its id when the name is not enough. */
export const inFormula = (field: FieldDefinition, fields: FieldDefinition[]) =>
  `[${named(field.name, fields).length > 1 || /[[\]]/.test(field.name) ? field.field_id : field.name}]`;

/** What a list of fields says beside a name. */
export function kindOf(field: FieldDefinition): string {
  if (field.data_type === "boolean") return "Yes or no";
  if (field.data_type === "enum") return "Choice";
  return unitOf(field) || (field.data_type === "string" ? "Text" : "Number");
}

/** The fields whose name holds `typed`: names that start with it first, then the order of the schema. */
export function matching(typed: string, fields: FieldDefinition[]): FieldDefinition[] {
  const at = (f: FieldDefinition) => f.name.toLowerCase().indexOf(typed.trim().toLowerCase());
  const found = readable(fields).filter((f) => at(f) >= 0);
  return [...found.filter((f) => at(f) === 0), ...found.filter((f) => at(f) > 0)];
}

// --- examples ----------------------------------------------------------------------------------------------------

/** `?Is it firm?` is a question to the report, any other key a field. */
const isQuestion = (key: string) => key.startsWith("?");
/** `s1@-1` is the field `s1`, a year earlier; a question has no such part. */
const splitKey = (key: string): [base: string, rest: string] => { const base = isQuestion(key) ? key : key.split("@")[0]; return [base, key.slice(base.length)]; };
const renameKeys = (values: Example["values"], rename: (base: string) => string) =>
  Object.fromEntries(Object.entries(values).map(([key, v]) => { const [base, rest] = splitKey(key); return [rename(base) + rest, v]; }));

const typed = (value: RuleScalar | number[]): string => (Array.isArray(value) ? value.join(" + ") : typeof value === "boolean" ? (value ? "yes" : "no") : String(value));

/** `1200000`, `1,200,000` or `0.4`; anything else is NaN. */
const numberOf = (text: string) => (/^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$/.test(text) ? Number(text.replace(/,/g, "")) : text ? Number(text) : NaN);

/** The value a typed example stands for: undefined for an empty one, null for one that is no number where a number belongs. */
export function valueOf(key: string, text: string, fields: FieldDefinition[]): RuleScalar | number[] | null | undefined {
  const [base, rest] = splitKey(key);
  const field = fields.find((f) => f.field_id === base);
  if (!text.trim() || !(field || isQuestion(key))) return undefined;
  if (!field || field.data_type === "boolean") return text === "yes";
  if (field.data_type === "string" || field.data_type === "enum") return text;
  const numbers = (rest === "@all" ? text.split(/(?<![eE])\+/) : [text]).map((t) => numberOf(t.trim()));
  if (!numbers.every(Number.isFinite)) return null;
  return rest === "@all" ? numbers : numbers[0];
}

/** The values of an example as the server takes them, those in `keys` only when it is given. */
export function valuesOf({ values }: Example, fields: FieldDefinition[], keys?: string[]) {
  const read = Object.entries(values).filter(([key]) => !keys || keys.includes(key)).map(([key, text]) => [key, valueOf(key, text, fields)] as const);
  return Object.fromEntries(read.filter((e): e is [string, RuleScalar | number[]] => e[1] !== undefined && e[1] !== null));
}

/** `example 1 gives broken, not kept.` for the first example with another result than expected. */
export function wrongExample(expects: Expect[], results: Checked["results"]): string | null {
  const n = results.findIndex((r, i) => expects[i] && r.outcome !== expects[i]);
  return n < 0 ? null : `example ${n + 1} gives ${OUTCOMES[results[n].outcome].toLowerCase()}, not ${OUTCOMES[expects[n]].toLowerCase()}.`;
}
export const hasPair = (expects: Expect[]) => expects.includes("kept") && expects.includes("broken");

/** What follows `Rule “…”` when its examples keep a version from being released, as the server says it (`release_problem` in
 * backend/arp/schemas/rules.py). */
export function releaseProblem(expects: Expect[], results: Checked["results"]): string | null {
  const wrong = wrongExample(expects, results);
  if (wrong) return `: ${wrong}`;
  return hasPair(expects) ? null : " needs one example that is kept and one that is broken.";
}

// --- what fills the form -----------------------------------------------------------------------------------------

/** The input of a stored rule; `text` is what the server writes for it. */
export function inputOfRule(rule: FormulaRule, holder: string, text: Checked): FormulaInput {
  return {
    formula: text.formula ?? "", onlyIf: text.only_if_text ?? "", sectors: (rule.sectors ?? []).join(", "), missing: rule.if_missing ?? "not_checked", broken: rule.if_broken ?? "review",
    holder, examples: (rule.examples ?? []).map((e) => ({ expect: e.expect, values: Object.fromEntries(Object.entries(e.values).map(([k, v]) => [k, typed(v)])) })),
  };
}

/** `input` with a ready-made rule in it. A field the schema lacks stays as a name, until `withField` puts another one there. */
export function withReady(input: FormulaInput, ready: ReadyRule, fields: FieldDefinition[]): FormulaInput {
  const idOf = (name: string) => named(name, fields)[0]?.field_id ?? name;
  return {
    ...input, formula: ready.formula, onlyIf: ready.onlyIf ?? "", sectors: ready.sectors ?? "", missing: ready.missingToReview ? "review" : "not_checked", holder: idOf(ready.at),
    examples: ready.examples.map(([expect, values]) => ({ expect, values: renameKeys(Object.fromEntries(Object.entries(values).map(([k, v]) => [k, typed(v)])), idOf) })),
  };
}

/** `input` with `field` in the place of the name `problem` is about: everywhere for a name no field has, only there for a shared one. */
export function withField(input: FormulaInput, problem: Problem, field: FieldDefinition, fields: FieldDefinition[]): FormulaInput {
  const name = problem.unknown ?? "";
  const to = inFormula(field, fields);
  if (named(name, fields).length) {
    const part = problem.part === "formula" ? "formula" : "onlyIf";
    const text = [...input[part]]; // the server counts characters, not UTF-16 units
    return { ...input, [part]: [...text.slice(0, problem.start), to, ...text.slice(problem.end)].join("") };
  }
  const put = (text: string) => text.replace(/\[([^[\]\n]*)\]/g, (all, inside: string) => (same(inside, name) ? to : all));
  const rename = (base: string) => (same(base, name) ? field.field_id : base);
  const hasOwn = input.examples.some((e) => Object.keys(e.values).some((key) => splitKey(key)[0] === field.field_id));
  return {
    ...input, formula: put(input.formula), onlyIf: put(input.onlyIf), holder: rename(input.holder),
    examples: hasOwn ? input.examples : input.examples.map((e) => ({ ...e, values: renameKeys(e.values, rename) })),
  };
}

// --- the rule ----------------------------------------------------------------------------------------------------

export const sectorsOf = (text: string) => text.split(/[\s,;]+/).filter(Boolean);

/** What to correct in the inputs the server does not look at. */
export function inputProblem(input: FormulaInput, keys: string[], fields: FieldDefinition[]): string | null {
  if (!sectorsOf(input.sectors).every((code) => /^\d{1,4}$/.test(code))) return "Write sectors as ISIC codes, for example 351, 352.";
  const n = input.examples.findIndex((e) => keys.some((key) => valueOf(key, e.values[key] ?? "", fields) === null));
  return n >= 0 ? `Example ${n + 1} has a value that is no number. Write it like 1200000 or 0.4.` : null;
}

/** The fields the rule can be checked at: those the formula reads, then those of the condition; all that can hold a rule when it reads none. */
export function holders(checked: Checked | undefined, fields: FieldDefinition[]): FieldDefinition[] {
  const ids = [checked?.test, checked?.only_if].flatMap((tree) => (tree ? formulaInputs({ rule_id: "", kind: "formula", test: tree as FormulaTree }) : []));
  return ids.length ? [...new Set(ids)].flatMap((id) => fields.filter((f) => f.field_id === id)) : fields.filter((f) => !f.derived_rule);
}

/** The rule as it is stored. Defaults and example values the formula does not read are left out. */
export function ruleOf(input: FormulaInput, checked: Checked, fields: FieldDefinition[], rule_id: string): FormulaRule {
  const keys = checked.reads.map((r) => r.key);
  const sectors = sectorsOf(input.sectors);
  return {
    rule_id, kind: "formula", test: checked.test as FormulaTree,
    ...(checked.only_if && { only_if: checked.only_if as FormulaTree }), ...(sectors.length && { sectors }),
    ...(input.missing !== "not_checked" && { if_missing: input.missing }), ...(input.broken !== "review" && { if_broken: input.broken }),
    ...(input.examples.length && { examples: input.examples.map((e) => ({ values: valuesOf(e, fields, keys), expect: e.expect })) }),
  };
}

/** `Scope 1`, `Scope 1 2 years earlier`, `Segment revenue, all rows`, `“Is it firm?”`: one value a rule reads. */
export function readName(read: Checked["reads"][number], fields: FieldDefinition[]): string {
  if (read.question) return `“${read.question}”`;
  const name = fields.find((f) => f.field_id === read.field_id)?.name ?? read.key;
  if (read.list) return `${name}, all rows`;
  if (!read.years_back) return name;
  return `${name} ${read.years_back === 1 ? "a year" : countOf(read.years_back, "year")} earlier`;
}

/** The formula in pieces for the coloured copy behind the caret: fields, texts, the rest, and what the message is about. */
export function piecesOf(formula: string, problem: Pick<Problem, "start" | "end"> | null): { text: string; kind: "field" | "text" | null; wrong: boolean }[] {
  const at = (characters: number) => [...formula].slice(0, characters).join("").length; // from the server's characters to UTF-16 units
  const to = problem ? at(problem.end) : -1;
  const from = problem ? Math.min(at(problem.start), Math.max(0, to - 1)) : -1; // something is missing at the end: its last character
  return [...formula.matchAll(/\[[^[\]\n]*\]?|"[^"\n]*"?|[^["]+/g)].flatMap(({ 0: token, index }) => {
    const cuts = [index, from, to, index + token.length].filter((n) => n >= index && n <= index + token.length).sort((a, b) => a - b);
    const kind = token[0] === "[" ? "field" as const : token[0] === '"' ? "text" as const : null;
    return cuts.slice(1).map((end, i) => ({ text: formula.slice(cuts[i], end), kind, wrong: cuts[i] >= from && end <= to })).filter((p) => p.text);
  });
}
