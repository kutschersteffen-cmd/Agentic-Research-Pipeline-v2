import type { FieldDefinition, FormulaRule, FormulaTree, RuleScalar } from "../types";

// Mirrors `rule_sentence` and `reads` of backend/arp/core/rule_formula; both are tested on
// backend/tests/fixtures/rule_formulas.json.

const partsOf = (node: FormulaTree): FormulaTree[] =>
  node.op ? [node.left!, node.right!] : node.not ? [node.not] : (node.all ?? node.any ?? node.args ?? []);

/** Field ids a formula reads, each once, in the order of the text. */
export function formulaInputs({ test, only_if }: FormulaRule): string[] {
  const idsOf = (node: FormulaTree): string[] => [...(node.field === undefined ? [] : [node.field]), ...partsOf(node).flatMap(idsOf)];
  return [...new Set([only_if, test].flatMap((tree) => (tree ? idsOf(tree) : [])))];
}

/** Whether the formula or its condition puts a question to the report. */
export function asksReport({ test, only_if }: FormulaRule): boolean {
  const asks = (node: FormulaTree): boolean => node.question !== undefined || partsOf(node).some(asks);
  return asks(test) || (!!only_if && asks(only_if));
}

/** The key of an example value, as `Read.key` of the backend writes it: `s1` is a field, `s1@-1` a year earlier, `s1@all` all its rows;
 * `?Is it firm?` is a question to the report and has no `rest`. */
export const isQuestion = (key: string) => key.startsWith("?");
export function splitKey(key: string): [base: string, rest: string] {
  const base = isQuestion(key) ? key : key.split("@")[0];
  return [base, key.slice(base.length)];
}
export function renameKey(key: string, rename: (id: string) => string): string {
  const [base, rest] = splitKey(key);
  return isQuestion(key) ? key : rename(base) + rest;
}

/** The rule with other field ids, in its trees and in the keys of its examples. */
export function renameFormula(rule: FormulaRule, rename: (id: string) => string): FormulaRule {
  const renamed = (tree: FormulaTree): FormulaTree =>
    JSON.parse(JSON.stringify(tree), (key, value: unknown) => (key === "field" ? rename(value as string) : value)) as FormulaTree;
  return {
    ...rule, test: renamed(rule.test), ...(rule.only_if && { only_if: renamed(rule.only_if) }),
    ...(rule.examples && { examples: rule.examples.map((e) => ({ ...e, values: Object.fromEntries(Object.entries(e.values).map(([k, v]) => [renameKey(k, rename), v])) })) }),
  };
}

const RELATIONS: Record<string, string> = {
  "<=": "is not larger than", "<": "is smaller than", ">=": "is not smaller than", ">": "is larger than", "=": "is", "!=": "is not",
};
const SIGNS: Record<string, string> = { "+": "+", "-": "−", "*": "×", "/": "÷", "^": "^" };
const LEVEL: Record<string, number> = { "+": 1, "-": 1, "*": 2, "/": 2, neg: 3, "^": 4 };
const ALONE = 5;

/** How tightly a part holds together; 0: always in parentheses inside a calculation. */
function levelOf(node: FormulaTree): number {
  if (node.calc) return LEVEL[node.calc];
  const isStatement = node.all || node.any || node.not || node.op || ["about", "falls", "rises", "found", "abs", "answer", "at_least", "contains", "if"].includes(node.call ?? "");
  return isStatement ? 0 : ALONE;
}

/** `20 <= [X] <= 300`: two comparisons that share the middle part. */
const isBetween = ({ all }: FormulaTree) =>
  all?.length === 2 && all.every((p) => p.op === "<=") && JSON.stringify(all[0].right) === JSON.stringify(all[1].left);

function shown(value: RuleScalar): string {
  if (typeof value === "boolean") return value ? "yes" : "no";
  return typeof value === "number" ? value.toLocaleString("en-US", { useGrouping: false, maximumSignificantDigits: 15 }) : value;
}

export function formulaSentence({ test, only_if, sectors }: FormulaRule, fields: FieldDefinition[]): string {
  const name = (id: string | undefined) => fields.find((f) => f.field_id === id)?.name ?? id ?? "";
  const inside = (node: FormulaTree, least: number) => (levelOf(node) >= least ? say(node) : `(${say(node)})`);
  const compared = (node: FormulaTree) => (node.call === "abs" ? say(node) : inside(node, 1));
  const statement = (node: FormulaTree) => (((node.all || node.any) && !isBetween(node)) || node.call === "if" ? `(${say(node)})` : say(node));

  function calculation(sign: string, args: FormulaTree[]): string {
    if (sign === "neg") return `−${inside(args[0], LEVEL.neg)}`;
    if (sign === "^") return `${inside(args[0], ALONE)} ^ ${inside(args[1], LEVEL.neg)}`;
    return args.map((part, i) => inside(part, LEVEL[sign] + (i ? 1 : 0))).join(` ${SIGNS[sign]} `);
  }

  function choice([condition, result, otherwise]: FormulaTree[]): string {
    const last = !otherwise ? "nothing" : otherwise.call === "if" ? say(otherwise) : statement(otherwise);
    return `${statement(result)} if ${statement(condition)}, otherwise ${last}`;
  }

  function call(node: FormulaTree): string {
    const args = node.args ?? [];
    switch (node.call) {
      case "about": return `${compared(args[0])} equals ${compared(args[1])}, give or take ${node.pct == null ? shown(node.abs!) : `${shown(node.pct)} %`}`;
      case "sum_found": return `the sum of the reported parts (${args.map(compared).join(", ")})`;
      case "abs": {
        const [part] = args;
        return part.calc === "-" && part.args?.length === 2 ? `the gap between ${part.args.map(compared).join(" and ")}` : `the size of ${inside(part, ALONE)}`;
      }
      case "if": return choice(args);
      case "at_least": return `at least ${node.n} of these hold: ${args.map((part) => `(${say(part)})`).join(", ")}`;
      case "min": return `the smallest of (${args.map(compared).join(", ")})`;
      case "max": return `the largest of (${args.map(compared).join(", ")})`;
      case "contains": return `${name(node.field)} contains ${node.words!.length > 1 ? "one of " : ""}${node.words!.map((word) => `“${word}”`).join(", ")}`;
      case "year": return `the year of ${name(node.field)}`;
      case "year_before": return `${name(node.field)} a year earlier`;
      case "total": return `the total of all ${name(node.field)} rows`;
      case "found": return `${name(node.field)} is reported`;
      case "answer": return `the report says yes to “${node.question}”`;
      default: return `${name(node.field)} ${node.call} over ${node.years} years`; // falls, rises
    }
  }

  function say(node: FormulaTree): string {
    if (isBetween(node)) return `${compared(node.all![0].right!)} is between ${compared(node.all![0].left!)} and ${compared(node.all![1].right!)}`;
    if (node.all) return node.all.map(statement).join(" and ");
    if (node.any) return node.any.map(statement).join(", or ");
    if (node.not) return `it is not so that ${statement(node.not)}`;
    if (node.op) return `${compared(node.left!)} ${RELATIONS[node.op]} ${compared(node.right!)}`;
    if (node.calc) return calculation(node.calc, node.args ?? []);
    if (node.call) return call(node);
    return node.field === undefined ? shown(node.value!) : name(node.field);
  }

  const text = `${only_if ? `if ${say(only_if)}: ` : ""}${say(test)}`;
  return text[0].toUpperCase() + text.slice(1) + (sectors?.length ? ` (only sectors ${sectors.join(", ")})` : "");
}
