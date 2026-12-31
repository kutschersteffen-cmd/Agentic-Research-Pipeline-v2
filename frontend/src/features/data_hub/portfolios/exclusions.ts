// The exclusion rules in use, and the sets of rules people pick from (spec portfolios-workspace, "Exclusions"). Which company a
// rule takes out is decided in figures.ts.
import { useState } from "react";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import type { Position, Redistribute, Rule } from "./figures";
import { storing } from "../../../lib/storing";

export type RuleSet = S["ExclusionRuleSet"];
type Criterion = Rule["criterion"];

/** `list`: one of the values of the portfolio. `flag`: the fact itself, without a value. A number starts at `usual`. */
type CriterionText = { label: string; list?: true; flag?: true; usual?: number; percent?: true };
export const CRITERIA: Record<Criterion, CriterionText> = {
  sector: { label: "Sector", list: true },
  region: { label: "Region", list: true },
  country: { label: "Country", list: true },
  company: { label: "Single company", list: true },
  esg_below: { label: "ESG score below", usual: 4 },
  controversy_from: { label: "Controversy level from", usual: 4 },
  norms_violation: { label: "Norms violation", flag: true },
  controversial_weapons: { label: "Controversial weapons", flag: true },
  transition_grade: { label: "Transition grade", list: true },
  intensity_above: { label: "Carbon intensity above (tCO2e/EUR m)", usual: 500 },
  coal_above: { label: "Coal revenue above %", usual: 5, percent: true },
  oil_gas_above: { label: "Oil and gas revenue above %", usual: 5, percent: true },
  tobacco_above: { label: "Tobacco revenue above %", usual: 5, percent: true },
  weapons_above: { label: "Weapons revenue above %", usual: 5, percent: true },
};

/** The values a rule of this kind can have in the portfolio, by name. */
export function valuesFor(criterion: Criterion, positions: Position[]): { value: string; label: string }[] {
  if (criterion === "company") return positions.map((p) => ({ value: p.key, label: p.name })).sort((a, b) => a.label.localeCompare(b.label));
  if (criterion !== "sector" && criterion !== "region" && criterion !== "country" && criterion !== "transition_grade") return [];
  return [...new Set(positions.flatMap((p) => p[criterion] ?? []))].sort().map((value) => ({ value, label: value }));
}

/** `Coal revenue above 5%`, `Region: Europe`, or the name of the company. */
export function ruleName({ criterion, value }: Rule, positions: Position[]): string {
  const { label, list, flag, percent } = CRITERIA[criterion];
  if (criterion === "company") return positions.find((p) => p.key === value)?.name ?? "A company that this portfolio does not hold";
  if (flag) return label;
  if (list) return `${label}: ${value}`;
  return percent ? `${label.replace(" %", "")} ${value}%` : `${label.replace(/ \(.*/, "")} ${value}`;
}

export const STANDARD = "Standard exclusions";
export const READY_MADE_SETS: { name: string; rules: Rule[] }[] = [
  { name: STANDARD, rules: [{ criterion: "norms_violation", value: true }, { criterion: "coal_above", value: 5 }, { criterion: "esg_below", value: 4 }] },
  { name: "Fossil fuels", rules: [{ criterion: "coal_above", value: 1 }, { criterion: "oil_gas_above", value: 5 }, { criterion: "intensity_above", value: 500 }] },
  { name: "No rules", rules: [] },
];

const RULE_SETS = { kind: "rule-sets" } as const;
/** Saved by people, for everybody. Not under "portfolios": a new holdings file changes none. */
export const ruleSetsQuery = {
  queryKey: ["portfolio-rule-sets"] as const,
  queryFn: () => typedApi.GET("/api/portfolio/workspace/{kind}", { params: { path: RULE_SETS } }).then((r) => unwrap(r) as RuleSet[]),
};
export const saveRuleSet = ({ id, ...body }: RuleSet) =>
  storing(() => typedApi.PUT("/api/portfolio/workspace/{kind}/{document_id}", { params: { path: { ...RULE_SETS, document_id: id } }, body }).then((r) => unwrap(r)));

export type SwitchedRule = Rule & { on: boolean };
/** `set` is the name of the set the rules come from, or "" once a person has changed them. */
export type RulesInUse = { set: string; rules: SwitchedRule[]; redistribute: Redistribute };

export const fromSet = ({ name, rules, redistribute = "all" }: { name: string; rules: Rule[]; redistribute?: Redistribute }): RulesInUse =>
  ({ set: name, rules: rules.map((rule) => ({ ...rule, on: true })), redistribute });
export const activeRules = ({ rules }: RulesInUse): Rule[] => rules.filter((rule) => rule.on).map(({ criterion, value }) => ({ criterion, value }));

/** The rules with one more. One that is there already is only turned on. */
export function withRule(inUse: RulesInUse, { criterion, value }: Rule): RulesInUse {
  const others = inUse.rules.filter((rule) => rule.criterion !== criterion || rule.value !== value);
  return { ...inUse, set: "", rules: [...others, { criterion, value, on: true }] };
}

const KEY = "arp.portfolios.exclusions";

function stored(): RulesInUse {
  try {
    const kept = JSON.parse(sessionStorage.getItem(KEY) ?? "null") as RulesInUse | null;
    if (kept) return kept;
  } catch {
    /* storage blocked: the standard rules */
  }
  return fromSet(READY_MADE_SETS[0]);
}

/** The rules stay in this browser tab, whatever portfolio or page is opened. */
export function useExclusions() {
  const [inUse, setInUse] = useState(stored);
  const change = (next: RulesInUse) => {
    setInUse(next);
    try {
      sessionStorage.setItem(KEY, JSON.stringify(next));
    } catch {
      /* storage blocked: the rules last until the page is left */
    }
  };
  return [inUse, change] as const;
}
