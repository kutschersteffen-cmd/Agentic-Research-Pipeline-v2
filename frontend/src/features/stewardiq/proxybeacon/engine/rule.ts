import { ruleName } from "../reviews";
import type { Condition, Guidelines, Leaf, Position, Responsible, Rule } from "../votes";
import { criterionName, OP_WORDS, rangeOf, valueText, type CriterionRow, type GroupId } from "./labels";

// The rule model of the Voting Policy Engine: a stored rule read as a sentence, as the parts the editor shows, and written back.
// An untouched rule is never rewritten: only the part a person changes is built again.

type All = { all: Condition[] };
type Any = { any: Condition[] };
type Join = "all" | "any";
export type Content = Guidelines;

export const boolOn = (l: Leaf): boolean => (l.op === "is_not_true" ? false : (l.op === "==") === (l.value === true));
const isLeaf = (c: Condition): c is Leaf => "fact" in c;
const children = (g: All | Any): Condition[] => ("all" in g ? g.all : g.any);
const joinOf = (g: All | Any): Join => ("all" in g ? "all" : "any");
const plain = (v: unknown): v is Record<string, unknown> => v != null && typeof v === "object" && !Array.isArray(v);
export const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x)) as T;

// --- Criteria and positions -------------------------------------------------------------------------------------------

export type Ctx = { rows: Map<string, CriterionRow>; positions: Position[] };

export const rowOf = (ctx: Ctx, key: string) => ctx.rows.get(key);
export const kindOf = (ctx: Ctx, key: string): string => ctx.rows.get(key)?.type ?? "number";
const nameOf = (ctx: Ctx, key: string) => criterionName(key, ctx.rows.get(key));

/** A parameter of a position by its dotted name (`markets_with_higher_threshold.EU`). */
const paramValue = (parameters: Record<string, unknown>, path: string): unknown =>
  path.split(".").reduce<unknown>((v, k) => (plain(v) ? v[k] : undefined), parameters);

/** The parameters of a position with one changed (the position is copied). */
export function withParam(position: Position, path: string, value: number): Position {
  const parameters = clone(position.parameters);
  const keys = path.split(".");
  let at: Record<string, unknown> = parameters;
  for (const k of keys.slice(0, -1)) at = (plain(at[k]) ? at[k] : (at[k] = {})) as Record<string, unknown>;
  at[keys[keys.length - 1]] = value;
  return { ...position, parameters };
}

const positionOf = (ctx: Ctx, rule: Rule) => ctx.positions.find((p) => p.issue_id === rule.issue_id);

/** The value a leaf compares with, as a number when it is one (a `{param}` is looked up in the position of the rule). */
function limitValue(ctx: Ctx, rule: Rule, v: unknown): number | null {
  if (typeof v === "number") return v;
  if (plain(v) && typeof v.param === "string") { const n = paramValue(positionOf(ctx, rule)?.parameters ?? {}, v.param); return typeof n === "number" ? n : null; }
  return null;
}

/** The parameter a leaf compares with, by its dotted name; null when it compares with a number or a criterion. */
export const paramPath = (l: Leaf): string | null => (plain(l.value) && typeof l.value.param === "string" ? l.value.param : null);
/** The number a leaf compares with. */
export const limitValueOf = (ctx: Ctx, rule: Rule, l: Leaf): number | null => limitValue(ctx, rule, l.value);

// --- Conditions as sentences ---------------------------------------------------------------------------------------------

function leafText(l: Leaf, ctx: Ctx, rule: Rule): string {
  const name = nameOf(ctx, l.fact);
  const row = rowOf(ctx, l.fact);
  if (l.op === "is_not_true") return `${name} (no)`;
  if (l.op === "contains_any") return `${name} contains any of ${Array.isArray(l.value) ? l.value.join(", ") : String(l.value)}`;
  if (typeof l.value === "boolean") return `${name} ${(l.op === "==") === l.value ? "(yes)" : "(no)"}`;
  if (plain(l.value) && typeof l.value.fact === "string") return `${name} ${OP_WORDS[l.op] ?? l.op} ${nameOf(ctx, l.value.fact)}`;
  const v = limitValue(ctx, rule, l.value);
  return `${name} ${OP_WORDS[l.op] ?? l.op}${v === null ? "" : ` ${valueText(v, row?.unit)}`}${v === null && typeof l.value === "string" ? ` ${l.value}` : ""}`;
}

export function conditionText(c: Condition, ctx: Ctx, rule: Rule): string {
  if (isLeaf(c)) return leafText(c, ctx, rule);
  return children(c).map((x) => (isLeaf(x) ? leafText(x, ctx, rule) : `(${conditionText(x, ctx, rule)})`)).join(joinOf(c) === "all" ? " and " : " or ");
}

/** The sentence of a rule: `If … , only if …, unless …`. What the editor shows as "for whom" and "applies to" is left out. */
export function ruleSentence(rule: Rule, ctx: Ctx): string {
  const when = slotCondition(restOfWhen(rule));
  const parts = [rule.fires_if ? `If ${conditionText(rule.fires_if, ctx, rule)}` : "Always"];
  if (when) parts.push(`only if ${conditionText(when, ctx, rule)}`);
  if (rule.unless) parts.push(`unless ${conditionText(rule.unless, ctx, rule)}`);
  return parts.join(", ");
}

// --- Condition slots: what the editor edits ----------------------------------------------------------------------------

/** One condition of the rule as a list the form edits: leaves, groups of leaves, and anything deeper, which is kept as it is. */
export type SlotItem = Leaf | { join: Join; leaves: Leaf[] } | { deep: Condition };
export type Slot = { join: Join; items: SlotItem[] };
export const isSub = (i: SlotItem): i is { join: Join; leaves: Leaf[] } => "leaves" in i;
export const isDeep = (i: SlotItem): i is { deep: Condition } => "deep" in i;

export function toSlot(c: Condition | null | undefined): Slot {
  if (!c) return { join: "all", items: [] };
  if (isLeaf(c)) return { join: "all", items: [c] };
  const items = children(c).map((x): SlotItem => (isLeaf(x) ? x : children(x).every(isLeaf) ? { join: joinOf(x), leaves: children(x).filter(isLeaf) } : { deep: x }));
  return { join: joinOf(c), items };
}

const fromItem = (i: SlotItem): Condition | null => {
  if (isDeep(i)) return i.deep;
  if (!isSub(i)) return i;
  if (i.leaves.length === 0) return null;
  return i.leaves.length === 1 ? i.leaves[0] : ({ [i.join]: i.leaves } as All | Any);
};

export function slotCondition(slot: Slot): Condition | null {
  const list = slot.items.map(fromItem).filter((x): x is Condition => x !== null);
  if (list.length === 0) return null;
  return list.length === 1 ? list[0] : ({ [slot.join]: list } as All | Any);
}

// --- The parts of `when` the form shows as "For whom" and "Applies to" ----------------------------------------------------

const execLeaf = (i: SlotItem): i is Leaf => !isSub(i) && !isDeep(i) && i.fact === "is_executive";
const emitterLeaf = (i: SlotItem): i is Leaf => !isSub(i) && !isDeep(i) && i.fact === "high_emitter" && i.op === "==" && i.value === true;

/** The `when` of a rule without the leaves the form shows elsewhere (only when they stand in an `all`, where they mean "and"). */
export function restOfWhen(rule: Rule): Slot {
  const slot = toSlot(rule.when);
  return slot.join === "all" ? { ...slot, items: slot.items.filter((i) => !execLeaf(i) && !emitterLeaf(i)) } : slot;
}

/** `when` with its form parts put back: the executive leaf and the high-emitter leaf. */
function whenWith(rest: Slot, exec: Leaf | null, emitter: boolean): Condition | null {
  const extra: SlotItem[] = [...(exec ? [exec] : []), ...(emitter ? [highEmitter] : [])];
  if (rest.join === "any" && extra.length) {
    const c = slotCondition(rest);
    return slotCondition({ join: "all", items: [...extra, ...(c ? [{ deep: c }] : [])] });
  }
  return slotCondition({ join: rest.join, items: [...extra, ...rest.items] });
}

const highEmitter: Leaf = { fact: "high_emitter", op: "==", value: true };

/** The rule with a new `when` (null removes it). */
function setWhen(rule: Rule, when: Condition | null): Rule {
  const { when: _old, ...rest } = rule;
  return when ? { ...rest, when } : rest;
}

const topItems = (rule: Rule): SlotItem[] => { const s = toSlot(rule.when); return s.join === "all" ? s.items : []; };
const execOf = (rule: Rule): Leaf | null => topItems(rule).find(execLeaf) ?? null;

/** The `when` of the rule after a person edited the part the form shows (`only if`). */
export function withOnlyIf(rule: Rule, slot: Slot): Rule {
  const exec = execOf(rule);
  const emitter = topItems(rule).some(emitterLeaf);
  return setWhen(rule, whenWith(slot, exec, emitter));
}

// --- For whom ------------------------------------------------------------------------------------------------------------

export type Who = { id: string; label: string; group: string };

const TOPICS: [string, string][] = [["environment", "the environment"], ["social", "social matters"], ["audit", "audit matters"]];
const ROLE_WHO: [string, string][] = [["board_chair", "Board chair"], ["nomination_committee_chair", "Nominating committee chair"], ["compensation_committee_chair", "Compensation committee chair"], ["audit_committee_member", "Audit committee members"]];
const SH_KINDS = ["shareholder_proposal_environmental", "shareholder_proposal_social", "shareholder_proposal_governance"];

export const WHO: Who[] = [
  ...TOPICS.flatMap(([t, w]) => [
    { id: `resp:${t}:chair`, label: `Person responsible for ${w}`, group: "By responsibility" },
    { id: `resp:${t}:all`, label: `Whole committee for ${w}`, group: "By responsibility" },
  ]),
  ...ROLE_WHO.map(([r, label]) => ({ id: `role:${r}`, label, group: "By role" })),
  { id: "every", label: "Every director", group: "By person" }, { id: "exec", label: "Executive directors", group: "By person" }, { id: "nonexec", label: "Non-executive directors", group: "By person" },
  { id: "sop", label: "Say-on-pay", group: "Other ballot item" }, { id: "aud", label: "Auditor ratification", group: "Other ballot item" }, { id: "sh", label: "Shareholder proposals", group: "Other ballot item" },
];

const same = (a: string[] | undefined, b: string[]) => (a ?? []).length === b.length && b.every((x) => a?.includes(x));

/** Who a rule is for, as an entry of `WHO`; null when its kinds and roles are not one of them (it keeps what it has). */
export function whoOf(rule: Rule): string | null {
  const r = rule.responsible;
  if (r) return `resp:${r.topic}:${r.members ?? "chair"}`;
  if (same(rule.kinds, ["director_election"])) {
    if ((rule.roles ?? []).length > 1) return null;
    if (rule.roles?.length) return ROLE_WHO.some(([x]) => x === rule.roles?.[0]) ? `role:${rule.roles[0]}` : null;
    const exec = execOf(rule);
    return !exec ? "every" : exec.op === "==" && exec.value === true ? "exec" : "nonexec";
  }
  if (same(rule.kinds, ["say_on_pay"]) || same(rule.kinds, ["say_on_pay", "remuneration_policy"])) return "sop";
  if (same(rule.kinds, ["auditor_ratification"])) return "aud";
  if (same(rule.kinds, SH_KINDS)) return "sh";
  return null;
}

const DEFAULT_RESPONSIBLE = { members: "chair", if_unknown: "refer", if_not_up: "nomination_committee_chair" } as const;

/** The rule for another "for whom": writes `responsible`, `roles`, `kinds` and the executive leaf of `when`. */
export function withWho(rule: Rule, id: string): Rule {
  const { responsible: _r, roles: _roles, ...rest } = rule;
  let next: Rule = rest;
  const [type, a, b] = id.split(":");
  if (type === "resp") {
    const old = rule.responsible;
    next = { ...next, kinds: ["director_election"], responsible: { topic: a, members: b as "chair" | "all", if_unknown: old?.if_unknown ?? "refer", if_not_up: old?.if_not_up ?? "nomination_committee_chair" } };
    if (next.result === "for") next = { ...next, result: "against" };
  } else if (type === "role") next = { ...next, kinds: ["director_election"], roles: [a] };
  else if (["every", "exec", "nonexec"].includes(type)) next = { ...next, kinds: ["director_election"] };
  else if (type === "sop") next = { ...next, kinds: ["say_on_pay"] };
  else if (type === "aud") next = { ...next, kinds: ["auditor_ratification"] };
  else if (type === "sh") next = { ...next, kinds: [...SH_KINDS] };
  const exec: Leaf | null = type === "exec" ? { fact: "is_executive", op: "==", value: true } : type === "nonexec" ? { fact: "is_executive", op: "is_not_true" } : null;
  return setWhen(next, whenWith(restOfWhen(rule), exec, topItems(rule).some(emitterLeaf)));
}

export const whoLabel = (rule: Rule): string => {
  const id = whoOf(rule);
  return WHO.find((w) => w.id === id)?.label ?? (rule.kinds.join(", ").replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase()) || "Everything");
};

// --- Applies to ---------------------------------------------------------------------------------------------------------

export type Scope = "all" | "high" | "markets" | "sectors";
export const SCOPES: [Scope, string][] = [["all", "All companies"], ["high", "High-emitting sectors only"], ["markets", "Chosen markets"], ["sectors", "Chosen sectors"]];

export function scopeOf(rule: Rule): Scope {
  if (rule.markets?.length) return "markets";
  if (rule.sectors?.length) return "sectors";
  return topItems(rule).some(emitterLeaf) ? "high" : "all";
}

export function withScope(rule: Rule, scope: Scope, list: string[] = []): Rule {
  const { markets: _m, sectors: _s, ...rest } = rule;
  const next: Rule = scope === "markets" && list.length ? { ...rest, markets: list } : scope === "sectors" && list.length ? { ...rest, sectors: list } : rest;
  return setWhen(next, whenWith(restOfWhen(rule), execOf(rule), scope === "high"));
}

export const scopeLabel = (rule: Rule): string => {
  const s = scopeOf(rule);
  return s === "markets" ? `Markets: ${(rule.markets ?? []).join(", ")}` : s === "sectors" ? `Sectors: ${(rule.sectors ?? []).join(", ")}` : SCOPES.find(([k]) => k === s)?.[1] ?? "";
};

// --- Name, group, own, switch --------------------------------------------------------------------------------------------

export const nameOfRule = (r: Rule): string => r.name ?? ruleName(r.rule_id);
export const isOwn = (r: Rule): boolean => r.rule_id.startsWith("own.");
export const isOn = (r: Rule): boolean => r.enabled !== false;

const ACCOUNTABILITY = ["climate.", "nature.", "stewardship.", "gov.controversy_accountability"];

/** The group a rule stands in: that of its position. */
export function groupOf(r: Rule, positions: Position[]): GroupId {
  const g = positions.find((p) => p.issue_id === r.issue_id)?.group;
  if (g === "board" || g === "pay" || g === "accountability") return g;
  const id = r.issue_id;
  if (id.startsWith("board.")) return "board";
  return ACCOUNTABILITY.some((p) => id.startsWith(p)) ? "accountability" : "pay";
}

/** `own.` and a slug of the name, made unique among `taken`. */
export function ownId(name: string, taken: Iterable<string>): string {
  const used = new Set(taken);
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40) || "rule";
  let id = `own.${slug}`;
  for (let n = 2; used.has(id); n++) id = `own.${slug}_${n}`;
  return id;
}

// --- The limit of a rule (the slider) --------------------------------------------------------------------------------------

export type Limit = { fact: string; value: number; param: string | null; min: number; max: number; step: number };

/** The one number a rule compares a criterion with, a literal or a parameter of its position; null when there is not exactly one. */
export function limitOf(rule: Rule, ctx: Ctx): Limit | null {
  const found: Leaf[] = [];
  const isLimit = (l: Leaf) => (plain(l.value) ? typeof l.value.param === "string" : typeof l.value === "number" && kindOf(ctx, l.fact) === "number" && !["==", "!="].includes(l.op));
  const walk = (c: Condition | null | undefined) => {
    if (!c) return;
    if (!isLeaf(c)) children(c).forEach(walk);
    else if (isLimit(c)) found.push(c);
  };
  walk(rule.fires_if);
  if (found.length !== 1) return null;
  const leaf = found[0];
  const value = limitValue(ctx, rule, leaf.value);
  if (value === null) return null;
  const [min, max, step] = rangeOf(rowOf(ctx, leaf.fact), value);
  return { fact: leaf.fact, value, param: plain(leaf.value) ? String(leaf.value.param) : null, min, max, step };
}

function mapLeaves(c: Condition, f: (l: Leaf) => Leaf): Condition {
  return isLeaf(c) ? f(c) : ({ [joinOf(c)]: children(c).map((x) => mapLeaves(x, f)) } as All | Any);
}

/** The rule or the position with the limit moved: a literal changes the rule, a parameter the position. */
export function withLimit(rule: Rule, positions: Position[], limit: Limit, value: number): { rule: Rule; positions: Position[] } {
  if (limit.param !== null) return { rule, positions: positions.map((p) => (p.issue_id === rule.issue_id ? withParam(p, limit.param as string, value) : p)) };
  const set = (c: Condition) => mapLeaves(c, (l) => (l.fact === limit.fact && typeof l.value === "number" ? { ...l, value } : l));
  return { rule: { ...rule, fires_if: rule.fires_if ? set(rule.fires_if) : rule.fires_if }, positions };
}

// --- What a person changed ------------------------------------------------------------------------------------------------

/** A rule with its parameters filled in, so that moving a limit counts as changing the rules that read it. */
const resolved = (rule: Rule, positions: Position[]): string => {
  const p = positions.find((x) => x.issue_id === rule.issue_id);
  const fill = (c: unknown): unknown => (Array.isArray(c) ? c.map(fill) : plain(c) ? (typeof c.param === "string" && Object.keys(c).length === 1 ? { param: c.param, value: paramValue(p?.parameters ?? {}, c.param) } : Object.fromEntries(Object.entries(c).map(([k, v]) => [k, fill(v)]))) : c);
  return JSON.stringify(fill(rule));
};

/** The ids of the rules that differ between two contents, are new or are gone. */
export function changedRules(base: Content, now: Content): string[] {
  const before = new Map((base.rules ?? []).map((r) => [r.rule_id, resolved(r, base.positions)]));
  const after = new Map((now.rules ?? []).map((r) => [r.rule_id, resolved(r, now.positions)]));
  return [...new Set([...before.keys(), ...after.keys()])].filter((id) => before.get(id) !== after.get(id));
}

// --- Rules in the content --------------------------------------------------------------------------------------------------

export const rulesOf = (c: Content): Rule[] => c.rules ?? [];

/** The content with a rule replaced (matched by its id) or, when it is new, added. */
export function withRule(c: Content, rule: Rule, positions: Position[] = c.positions): Content {
  const rules = rulesOf(c);
  return { ...c, positions, rules: rules.some((r) => r.rule_id === rule.rule_id) ? rules.map((r) => (r.rule_id === rule.rule_id ? rule : r)) : [...rules, rule] };
}

/** The content without a rule and its tests; a position left without a rule stops being required. */
export function withoutRule(c: Content, id: string): Content {
  const gone = rulesOf(c).find((r) => r.rule_id === id);
  const rules = rulesOf(c).filter((r) => r.rule_id !== id);
  const left = gone && !rules.some((r) => r.issue_id === gone.issue_id);
  return { ...c, rules, tests: (c.tests ?? []).filter((t) => t.rule_id !== id), positions: left ? c.positions.map((p) => (p.issue_id === gone.issue_id ? { ...p, required: false } : p)) : c.positions };
}

/** A deleted rule back at its place with its tests; nothing else of the content changes. */
export function putBack(c: Content, rule: Rule, index: number, tests: NonNullable<Content["tests"]>, required: boolean): Content {
  const rules = rulesOf(c).filter((r) => r.rule_id !== rule.rule_id);
  rules.splice(Math.min(index, rules.length), 0, rule);
  return { ...c, rules, tests: [...(c.tests ?? []).filter((t) => t.rule_id !== rule.rule_id), ...tests], positions: c.positions.map((p) => (p.issue_id === rule.issue_id ? { ...p, required } : p)) };
}

/** The position of an own rule: its own, not required, with the reason of the rule. */
export function ownPosition(rule: Rule, group: GroupId): Position {
  return { issue_id: rule.issue_id, vote_target: rule.kinds[0] ?? "director_election", action: rule.result ?? "against", parameters: {}, required: false, group, rationale: rule.rationale ?? "" };
}

/** The responsible person of a rule with the defaults filled in. */
export const responsibleOf = (r: Rule): Required<Responsible> | null => (r.responsible ? { ...DEFAULT_RESPONSIBLE, ...r.responsible } : null);

/** The criteria a rule reads, in the order they appear, own criteria and calculated parts left to the server. */
export function factsOf(rule: Rule): string[] {
  const keys: string[] = [];
  const walk = (c: Condition | null | undefined) => {
    if (!c) return;
    if (isLeaf(c)) { keys.push(c.fact); if (plain(c.value) && typeof c.value.fact === "string") keys.push(c.value.fact); } else children(c).forEach(walk);
  };
  [rule.when, rule.fires_if, rule.unless].forEach(walk);
  return [...new Set(keys)];
}
