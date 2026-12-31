// Every figure of the Portfolios workspace, computed from the positions of GET /api/portfolio/positions (spec
// portfolios-workspace, "Figures"). The server computes the list page with the same formulas (backend
// arp/domains/data_hub/portfolios/summary.py); tests/portfolioFigures.test.ts keeps the two equal.
import type { S } from "../../../types";

export type Position = S["PortfolioPosition"];

const EUR_M = 1_000_000;

function sum(values: number[]): number {
  return values.reduce((total, value) => total + value, 0);
}

function ratio(part: number, whole: number): number | null {
  return whole ? part / whole : null;
}

function volume(positions: Position[]): number {
  return sum(positions.map((p) => p.market_value_eur));
}

/** The market-value-weighted mean over the positions that have the fact; null when none has. */
function weightedMean(positions: Position[], fact: "esg" | "esg_e" | "esg_s" | "esg_g" | "intensity"): number | null {
  const known = positions.filter((p) => p[fact] != null);
  return ratio(sum(known.map((p) => (p[fact] ?? 0) * p.market_value_eur)), volume(known));
}

/** A company is a position that is not the cash line; cash has no facts and is not "checked". */
export const isCompany = (p: Position) => p.key !== "cash";

/** How many companies have an ESG score, and how much of the market value they are. */
export function esgCoverage(positions: Position[]) {
  const companies = positions.filter(isCompany);
  const rated = companies.filter((p) => p.esg != null);
  return { companies: companies.length, rated: rated.length, share: ratio(volume(rated), volume(companies)) };
}

/** The companies that have this fact. */
export const withFact = (positions: Position[], fact: keyof Position): number => positions.filter((p) => isCompany(p) && p[fact] != null).length;

/** The key figures of a group of positions. Financed emissions are PCAF, Scope 1 + 2, in tCO2e. */
export function totals(positions: Position[]) {
  const covered = positions.filter((p) => p.financed_12 != null);
  const financed = covered.length ? sum(covered.map((p) => (p.market_value_eur / EUR_M) * (p.financed_12 ?? 0))) : null;
  return {
    market_value_eur: volume(positions),
    holdings: positions.filter(isCompany).length, // cash is not a holding
    esg: weightedMean(positions, "esg"),
    waci: weightedMean(positions, "intensity"),
    financed_emissions_tco2e: financed,
    financed_per_eur_m: financed == null ? null : ratio(financed, volume(covered) / EUR_M),
    coverage: ratio(volume(covered), volume(positions)),
  };
}

export type Group = S["PortfolioWidget"]["group"];
export type Measure = S["PortfolioWidget"]["measure"];
/** One row of a widget: a group of positions, or one company, with every measure it has. */
export type GroupRow = {
  key: string; label: string; positions: Position[]; figures: Record<Measure, number | null>;
  /** An ESG criterion: `hit` of the `known` companies with its fact meet it. `gap`: some company lacks an ESG score or this fact. */
  of?: { hit: number; known: number; gap: boolean };
};

function measured(positions: Position[], portfolioVolume: number): GroupRow["figures"] {
  const t = totals(positions);
  return {
    weight: ratio(t.market_value_eur, portfolioVolume),
    market_value: t.market_value_eur,
    financed_emissions: t.financed_emissions_tco2e,
    per_eur_m: t.financed_per_eur_m,
    esg: t.esg,
    waci: t.waci,
    holdings: t.holdings,
  };
}

/** The figures of a row that has none of its own. */
export const NO_FIGURES: GroupRow["figures"] = { weight: null, market_value: null, financed_emissions: null, per_eur_m: null, esg: null, waci: null, holdings: null };

const above = (share: number | null | undefined, limit: number) => (share ?? 0) > limit;
const ESG_CRITERIA: { label: string; fact: keyof Position; meets: (p: Position) => boolean }[] = [
  { label: "Severe controversies (level 4 or 5)", fact: "controversy", meets: (p) => (p.controversy ?? 0) >= 4 },
  { label: "Norms violations", fact: "norms_violation", meets: (p) => p.norms_violation === true },
  { label: "Controversial weapons", fact: "controversial_weapons", meets: (p) => p.controversial_weapons === true },
  { label: "Coal revenue above 5%", fact: "coal", meets: (p) => above(p.coal, 0.05) },
  { label: "Oil and gas revenue above 5%", fact: "oil_gas", meets: (p) => above(p.oil_gas, 0.05) },
  { label: "Tobacco revenue above 5%", fact: "tobacco", meets: (p) => above(p.tobacco, 0.05) },
  { label: "Weapons revenue above 5%", fact: "weapons", meets: (p) => above(p.weapons, 0.05) },
  { label: "Green revenue above 20%", fact: "green", meets: (p) => above(p.green, 0.2) },
];
const ESG_SCORES = [
  { fact: "esg", label: "ESG score" }, { fact: "esg_e", label: "Environment" }, { fact: "esg_s", label: "Social" }, { fact: "esg_g", label: "Governance" },
] as const;

/** Every criterion with its exposure: the share, by market value, of the companies with an ESG score and this fact that meet it.
 * A company without the fact is not counted as "no": it is left out of both numbers. */
function criteriaRows(positions: Position[]): GroupRow[] {
  const companies = positions.filter(isCompany);
  const rated = companies.filter((p) => p.esg != null);
  return ESG_CRITERIA.map(({ label, fact, meets }) => {
    const known = rated.filter((p) => p[fact] != null);
    const hit = known.filter(meets);
    return {
      key: label, label, positions: hit, figures: { ...NO_FIGURES, weight: ratio(volume(hit), volume(known)), holdings: hit.length },
      of: { hit: hit.length, known: known.length, gap: known.length < companies.length },
    };
  });
}

/** Whether a widget over these positions has to say that some companies are not behind its numbers. */
export const criteriaGap = (positions: Position[]): boolean => criteriaRows(positions).some((row) => row.of?.gap);

function rowsBy(positions: Position[], keyOf: (p: Position) => string, labelOf = keyOf): GroupRow[] {
  const whole = volume(positions);
  return [...groupedBy(positions, keyOf)].map(([key, members]) => ({ key, label: labelOf(members[0]), positions: members, figures: measured(members, whole) }));
}

function groupedBy(positions: Position[], keyOf: (p: Position) => string): Map<string, Position[]> {
  const groups = new Map<string, Position[]>();
  for (const p of positions) {
    const members = groups.get(keyOf(p));
    if (members) members.push(p);
    else groups.set(keyOf(p), [p]);
  }
  return groups;
}

/** The rows of a widget over all `positions` of a portfolio. Weights are shares of the whole portfolio. */
export function groupRows(positions: Position[], group: Group): GroupRow[] {
  switch (group) {
    case "company":
      return rowsBy(positions, (p) => p.key, (p) => p.name);
    case "transition_grade":
      return rowsBy(positions, (p) => p.transition_grade ?? "").filter((r) => r.key)
        .map((r) => ({ ...r, label: `Grade ${r.key}` })).sort((a, b) => a.key.localeCompare(b.key));
    case "esg_criterion":
      return criteriaRows(positions);
    case "esg_score":
      return ESG_SCORES.map(({ fact, label }) => ({ key: fact, label, positions, figures: { ...NO_FIGURES, esg: weightedMean(positions, fact) } }));
    default:
      return rowsBy(positions, (p) => p[group]);
  }
}

/** The positions with Scope 3 in every emission figure. */
export const withScope3 = (positions: Position[]): Position[] =>
  positions.map((p) => (p.financed_12 == null ? p : { ...p, financed_12: p.financed_12 + (p.financed_3 ?? 0) }));

export type Rule = S["ExclusionRule"];
export type Redistribute = S["ExclusionRuleSet"]["redistribute"];

/** The fact each rule reads. A rule by sector, region, country or company reads a fact that every company has. */
const FACT_OF: Partial<Record<Rule["criterion"], keyof Position>> = {
  esg_below: "esg", controversy_from: "controversy", norms_violation: "norms_violation", controversial_weapons: "controversial_weapons",
  transition_grade: "transition_grade", intensity_above: "intensity", coal_above: "coal", oil_gas_above: "oil_gas", tobacco_above: "tobacco", weapons_above: "weapons",
};
/** The companies that have the fact this rule reads, and how many of them it takes out. `null`: the rule reads no fact that can be missing. */
export function checkedBy(rule: Rule, positions: Position[]): { known: number; hit: number; gap: boolean } | null {
  const fact = FACT_OF[rule.criterion];
  if (!fact) return null;
  const known = positions.filter((p) => isCompany(p) && p[fact] != null);
  return { known: known.length, hit: known.filter((p) => excludes(rule, p)).length, gap: known.length < positions.filter(isCompany).length };
}

const toSixDecimals = (value: number) => Math.round(value * 1e6) / 1e6;

/** Whether the rule takes the position out. A missing fact never does. */
export function excludes({ criterion, value }: Rule, position: Position): boolean {
  const compare = (fact: number | null | undefined, meets: (fact: number, limit: number) => boolean) => fact != null && meets(toSixDecimals(fact), Number(value));
  const percentAbove = (share: number | null | undefined) => share != null && compare(share * 100, (percent, limit) => percent > limit);
  switch (criterion) {
    case "company": return position.key === value;
    case "esg_below": return compare(position.esg, (score, limit) => score < limit);
    case "controversy_from": return compare(position.controversy, (level, limit) => level >= limit);
    case "intensity_above": return compare(position.intensity, (intensity, limit) => intensity > limit);
    case "coal_above": return percentAbove(position.coal);
    case "oil_gas_above": return percentAbove(position.oil_gas);
    case "tobacco_above": return percentAbove(position.tobacco);
    case "weapons_above": return percentAbove(position.weapons);
    case "norms_violation":
    case "controversial_weapons": return position[criterion] === true;
    default: return position[criterion] === value;
  }
}

/** The companies that no rule that is on takes out, while at least one rule that is on needs a fact they do not have. */
export function notChecked(positions: Position[], rules: Rule[]): Position[] {
  const lacks = (rule: Rule, p: Position) => { const fact = FACT_OF[rule.criterion]; return fact !== undefined && p[fact] == null; };
  return positions.filter((p) => isCompany(p) && !rules.some((rule) => excludes(rule, p)) && rules.some((rule) => lacks(rule, p)));
}

/** The portfolio without the companies that a rule takes out, at the same volume. The freed weight goes to all others pro rata, or
 * first to the others of the same sector; what has no such neighbour then goes to all. */
export function simulate(positions: Position[], rules: Rule[], redistribute: Redistribute): { out: Position[]; after: Position[] } {
  const isOut = (p: Position) => rules.some((rule) => excludes(rule, p));
  const kept = positions.filter((p) => !isOut(p));
  const bySector = [...groupedBy(kept, (p) => p.sector)].flatMap(([sector, members]) => scaledTo(volume(positions.filter((p) => p.sector === sector)), members));
  return { out: positions.filter(isOut), after: scaledTo(volume(positions), redistribute === "sector" ? bySector : kept) };
}

function scaledTo(total: number, positions: Position[]): Position[] {
  const factor = ratio(total, volume(positions)) ?? 1;
  return positions.map((p) => ({ ...p, market_value_eur: p.market_value_eur * factor }));
}

/** Half of all changes in weight: 0 when nothing moved, 1 when nothing is left in place. */
export function activeShare(before: Position[], after: Position[]): number {
  const weights = (positions: Position[]) => {
    const whole = volume(positions);
    return new Map(positions.map((p) => [p.key, p.market_value_eur / whole]));
  };
  const [old, now] = [weights(before), weights(after)];
  return sum([...new Set([...old.keys(), ...now.keys()])].map((key) => Math.abs((old.get(key) ?? 0) - (now.get(key) ?? 0)))) / 2;
}
