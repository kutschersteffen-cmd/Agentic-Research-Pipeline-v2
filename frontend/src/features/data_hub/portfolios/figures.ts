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

/** The key figures of a group of positions. Financed emissions are PCAF, Scope 1 + 2, in tCO2e. */
export function totals(positions: Position[]) {
  const covered = positions.filter((p) => p.financed_12 != null);
  const financed = covered.length ? sum(covered.map((p) => (p.market_value_eur / EUR_M) * (p.financed_12 ?? 0))) : null;
  return {
    market_value_eur: volume(positions),
    holdings: positions.length,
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
export type GroupRow = { key: string; label: string; positions: Position[]; figures: Record<Measure, number | null> };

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
const ESG_CRITERIA: { label: string; meets: (p: Position) => boolean }[] = [
  { label: "Severe controversies (level 4 or 5)", meets: (p) => (p.controversy ?? 0) >= 4 },
  { label: "Norms violations", meets: (p) => p.norms_violation === true },
  { label: "Controversial weapons", meets: (p) => p.controversial_weapons === true },
  { label: "Coal revenue above 5%", meets: (p) => above(p.coal, 0.05) },
  { label: "Oil and gas revenue above 5%", meets: (p) => above(p.oil_gas, 0.05) },
  { label: "Tobacco revenue above 5%", meets: (p) => above(p.tobacco, 0.05) },
  { label: "Weapons revenue above 5%", meets: (p) => above(p.weapons, 0.05) },
  { label: "Green revenue above 20%", meets: (p) => above(p.green, 0.2) },
];
const ESG_SCORES = [
  { fact: "esg", label: "ESG score" }, { fact: "esg_e", label: "Environment" }, { fact: "esg_s", label: "Social" }, { fact: "esg_g", label: "Governance" },
] as const;

/** Every criterion with its exposure: the share, by market value, of the companies with an ESG score that meet it. */
function criteriaRows(positions: Position[]): GroupRow[] {
  const rated = positions.filter((p) => p.esg != null);
  return ESG_CRITERIA.map(({ label, meets }) => {
    const hit = rated.filter(meets);
    return { key: label, label, positions: hit, figures: { ...NO_FIGURES, weight: ratio(volume(hit), volume(rated)), holdings: hit.length } };
  });
}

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
