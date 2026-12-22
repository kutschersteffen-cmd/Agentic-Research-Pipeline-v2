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
function weightedMean(positions: Position[], fact: "esg" | "intensity"): number | null {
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
