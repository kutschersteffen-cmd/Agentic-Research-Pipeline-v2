import type { S } from "../../../types";
import { THEME_IDS, type ThemeId } from "./engagementList.ts";

/** What the Standards pages of the Engagement Desk (spec engagement-desk, slice 4) say about guidelines and themes. Nothing here reads or draws. */

export type Guidelines = S["GuidelinesOut"];
export type Expectation = S["ExpectationOut"];
export type Voting = S["VotingGuideline"];
export type Fact = S["FactOut"];
export type Rule = S["FactRule"];
export type Manual = S["ManualCheck"];
export type Theme = S["ThemeOut"];
export type CompanyResult = S["CompanyOut"];
export type Result = CompanyResult["result"];

export const GUIDELINES = "#/stewardiq/standards/guidelines";
export const THEMES_PAGE = "#/stewardiq/standards/themes";
export const guidelinePath = (id: string): string => `${GUIDELINES}?open=${encodeURIComponent(id)}`;
export const expectationPath = (id: string, view: "edit" | "companies"): string => `${GUIDELINES}/${encodeURIComponent(id)}/${view}`;

export const PILLARS: Record<NonNullable<Theme["pillar"]>, string> = { E: "Environment", S: "Social", G: "Governance" };
export const RESULTS: Record<Result, string> = { met: "Met", not_met: "Not met", not_checked: "Not checked" };
export const EVERY: Record<Manual["every"], string> = { year: "Once a year", half_year: "Every six months" };
export const OPS: Record<Rule["op"], string> = { at_least: "At least", at_most: "At most", is: "Is", exists: "A value exists" };
export const BY_PERSON = "Checked by a person";

export const SECTORS = [
  "Communication Services", "Consumer Discretionary", "Consumer Staples", "Energy", "Financials", "Health Care", "Industrials", "Information Technology", "Materials",
  "Real Estate", "Utilities",
];

export type Row = { id: string; kind: "voting" | "expectation"; text: string; theme: ThemeId | null; checkedWith: string | null; notMet: number | null };
export type Kinds = "all" | "unlinked" | Row["kind"];
export const KIND: Record<Row["kind"], string> = { voting: "Voting guideline", expectation: "Engagement expectation" };

/** Both kinds in one list, theme by theme and those without a theme last; `factName` has the words for the facts of the Proxy Desk. */
export function rowsOf({ voting, expectations }: Pick<Guidelines, "voting" | "expectations">, factName: (key: string) => string): Row[] {
  const place = (theme: ThemeId | null) => (theme ? THEME_IDS.indexOf(theme) : THEME_IDS.length);
  const rows: Row[] = [
    ...voting.map((g): Row => ({ id: g.id, kind: "voting", text: g.text, theme: g.theme_id, checkedWith: votingCheck(g, factName), notMet: g.not_met })),
    ...expectations.map((e): Row => ({ id: e.id, kind: "expectation", text: e.text, theme: e.theme_id ?? null, checkedWith: e.checked_with, notMet: e.not_met })),
  ];
  return rows.sort((a, b) => place(a.theme) - place(b.theme));
}

export const votingCheck = (g: Voting, factName: (key: string) => string): string | null =>
  g.checked_with ? factName(g.checked_with) : g.by_person ? BY_PERSON : null;

export function valueText(value: boolean | number | string | null | undefined, unit?: string | null): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return `${value.toLocaleString("en", { maximumFractionDigits: 2 })}${unit ? ` ${unit}` : ""}`;
}

/** `At least 50 %`. */
export const metWhen = (rule: Rule): string => (rule.op === "exists" ? OPS.exists : `${OPS[rule.op]} ${valueText(rule.value, rule.unit)}`);

/** The conditions that make sense for a fact. */
export const opsFor = (type: Fact["type"]): Rule["op"][] => (type === "number" ? ["at_least", "at_most", "is", "exists"] : ["is", "exists"]);

/** The rule a person put together, or null while something is missing. */
export function ruleOf(fact: Fact | null, op: Rule["op"], typed: string, unit: string | null = null): Rule | null {
  if (!fact) return null;
  if (op === "exists") return { fact: fact.fact, op };
  if (!typed.trim()) return null;
  if (fact.type === "yes_no") return { fact: fact.fact, op, value: typed === "yes" };
  if (fact.type === "text") return { fact: fact.fact, op, value: typed.trim() };
  if (fact.units.length > 1 && !unit) return null;
  return Number.isFinite(Number(typed)) ? { fact: fact.fact, op, value: Number(typed), unit: unit ?? fact.unit } : null;
}

/** The limit of a stored rule as its field shows it. */
export const typedLimit = (rule: Rule | null | undefined): string =>
  rule?.value === null || rule?.value === undefined ? "" : typeof rule.value === "boolean" ? (rule.value ? "yes" : "no") : String(rule.value);

/** What an edit sends: everything the expectation has, since the answer replaces it as a whole. */
export function editBody(e: Expectation, change: Partial<S["ExpectationIn"]>): S["EditExpectation"] {
  const { text, theme_id, sectors, objective, measured_by, rule, manual, version } = e;
  return { text, theme_id, sectors, objective, measured_by, rule, manual, ...change, version };
}

/** People who lead: with the number of open engagements and of companies on this year's list; the busiest first. */
export function teamOf(open: { lead: string | null }[], listed: { lead: string | null }[]): { name: string; open: number; listed: number }[] {
  const count = (rows: { lead: string | null }[], name: string) => rows.filter((r) => r.lead === name).length;
  const names = [...new Set([...open, ...listed].flatMap((r) => r.lead || []))];
  return names.map((name) => ({ name, open: count(open, name), listed: count(listed, name) })).sort((a, b) => b.open - a.open || b.listed - a.listed || a.name.localeCompare(b.name));
}
