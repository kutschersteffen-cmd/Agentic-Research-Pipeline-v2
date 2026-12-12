/** Pure 4-pillar feasibility math, criterion pillar matching and portfolio quadrant classification
 * (spec transition-intel-4stage-flow, Decisions 4 & 5). Shared by Plan Analysis, Company Dossier
 * and the Scorecard Feasibility Simulator so every screen computes identical figures. */
import type { CompanyRow, Criterion, Matrix, Rating } from "./transitionWorkbench";

export type BarrierPillar = "regulation" | "technology" | "demand" | "economics";
export const PILLARS: readonly BarrierPillar[] = ["regulation", "technology", "demand", "economics"];
export const PILLAR_LABEL: Record<BarrierPillar, string> = {
  regulation: "Regulation",
  technology: "Technology",
  demand: "Demand",
  economics: "Economics",
};

export interface FeasibilityConfig {
  bindingBlend: number;
  weights: Record<BarrierPillar, number>;
  ratingScores: Record<Rating, number>;
}

export const DEFAULT_FEASIBILITY_CONFIG: FeasibilityConfig = {
  bindingBlend: 40,
  weights: { regulation: 25, technology: 25, demand: 25, economics: 25 },
  ratingScores: { H: 100, M: 55, L: 15 },
};

export interface FeasibilityResult {
  score: number;
  bindingPillar: BarrierPillar | null;
  pillarScores: Partial<Record<BarrierPillar, number>>;
  usedFallback: boolean;
}

export type QuadrantKey = "credible_feasible" | "structural_headwinds" | "laggard_supportive" | "plan_gaps";
export type QuadrantFilter = "all" | "credible_feasible" | "structural_headwinds" | "plan_gaps";

const ECON_WORDS = /\b(cost|parity|capex|price|econom)/i;
const round1 = (n: number) => Math.round(n * 10) / 10;
const clamp = (n: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, n));

/** Decision 5: map a barrier criterion to one or more of the four pillars (`Demand & Economics` maps to both). */
export function matchPillars(c: Pick<Criterion, "code" | "category" | "criterion" | "pillar">): BarrierPillar[] {
  const raw = (c.pillar ?? c.category ?? "").trim().toLowerCase();
  const out: BarrierPillar[] = [];
  if (raw === "regulation" || raw === "regulatory") out.push("regulation");
  if (raw === "technology" || raw === "tech") out.push("technology");
  if (raw === "demand" || raw === "demand & economics") out.push("demand");
  if (raw === "economics" || raw === "demand & economics" || c.code.toUpperCase().includes("-E") || ECON_WORDS.test(c.criterion)) {
    out.push("economics");
  }
  return out;
}

/** Combine numeric pillar scores with binding-constraint penalty; deterministic tie-break order is PILLARS. */
export function aggregatePillarScores(
  pillarScores: Partial<Record<BarrierPillar, number>>,
  config: FeasibilityConfig = DEFAULT_FEASIBILITY_CONFIG,
): FeasibilityResult {
  const present = PILLARS.filter((p) => pillarScores[p] != null);
  if (present.length === 0) return { score: 0, bindingPillar: null, pillarScores, usedFallback: true };
  const weightSum = present.reduce((sum, p) => sum + Math.max(0, config.weights[p] ?? 0), 0);
  const weightedMean =
    weightSum > 0
      ? present.reduce((sum, p) => sum + (pillarScores[p]! * Math.max(0, config.weights[p] ?? 0)) / weightSum, 0)
      : present.reduce((sum, p) => sum + pillarScores[p]!, 0) / present.length;
  let minScore = Infinity;
  let minPillar: BarrierPillar = present[0];
  for (const p of present) {
    const val = pillarScores[p]!;
    if (val < minScore) {
      minScore = val;
      minPillar = p;
    }
  }
  const b = clamp(config.bindingBlend, 0, 100) / 100;
  const allSupportive = present.every((p) => pillarScores[p]! >= config.ratingScores.H);
  return {
    score: round1((1 - b) * weightedMean + b * minScore),
    bindingPillar: allSupportive ? null : minPillar,
    pillarScores,
    usedFallback: false,
  };
}

/** Decision 4 (AC-8): compute 4-pillar feasibility directly from one H/M/L rating per pillar. */
export function computeFeasibilityScore(
  ratings: Partial<Record<BarrierPillar, Rating>>,
  config: FeasibilityConfig = DEFAULT_FEASIBILITY_CONFIG,
): FeasibilityResult {
  const pillarScores: Partial<Record<BarrierPillar, number>> = {};
  for (const p of PILLARS) {
    const r = ratings[p];
    if (r) pillarScores[p] = config.ratingScores[r];
  }
  return aggregatePillarScores(pillarScores, config);
}

/** Decision 4 (AC-19): live matrix feasibility for one company, with L/M tech-exposure fallback when no cells match. */
export function companyFeasibility(
  row: Pick<CompanyRow, "sector" | "region" | "abatement_on_l_or_m_tech_pct">,
  matrix: Matrix | null | undefined,
  config: FeasibilityConfig = DEFAULT_FEASIBILITY_CONFIG,
): FeasibilityResult {
  const fallback = () => ({
    score: round1(clamp(100 - (row.abatement_on_l_or_m_tech_pct ?? 0), 0, 100)),
    bindingPillar: null,
    pillarScores: {},
    usedFallback: true,
  });
  if (!row.sector || !row.region || !matrix) return fallback();
  const buckets: Record<BarrierPillar, number[]> = { regulation: [], technology: [], demand: [], economics: [] };
  for (const c of matrix.criteria) {
    if (c.sector !== row.sector) continue;
    const cell = matrix.cells[c.code]?.[row.region];
    if (!cell || !(cell.rating in config.ratingScores)) continue;
    const num = config.ratingScores[cell.rating];
    for (const p of matchPillars(c)) buckets[p].push(num);
  }
  const pillarScores: Partial<Record<BarrierPillar, number>> = {};
  for (const p of PILLARS) {
    if (buckets[p].length > 0) {
      pillarScores[p] = buckets[p].reduce((a, b) => a + b, 0) / buckets[p].length;
    }
  }
  return Object.keys(pillarScores).length === 0 ? fallback() : aggregatePillarScores(pillarScores, config);
}

/** Classify an issuer into one of the four Credibility × Feasibility quadrants (cutoffs 50 / 50). */
export function quadrantOf(credibility: number, feasibility: number): QuadrantKey {
  if (credibility >= 50 && feasibility >= 50) return "credible_feasible";
  if (credibility >= 50) return "structural_headwinds";
  return feasibility >= 50 ? "laggard_supportive" : "plan_gaps";
}

/** Filter predicate for the 4 quadrant pills (`plan_gaps` covers all `credibility < 50`). */
export function matchesQuadrantFilter(q: QuadrantKey, filter: QuadrantFilter): boolean {
  if (filter === "all") return true;
  if (filter === "plan_gaps") return q === "plan_gaps" || q === "laggard_supportive";
  return q === filter;
}

export function parseQuadrantFilter(v: string | null): QuadrantFilter {
  return v === "credible_feasible" || v === "structural_headwinds" || v === "plan_gaps" ? v : "all";
}
