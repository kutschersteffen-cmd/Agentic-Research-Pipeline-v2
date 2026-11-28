/**
 * Pure-logic helpers for StewardIQ Workspace 3: Selection Workbench (Feature F23).
 * Enforces Tiered Four-Eyes (R1), deterministic EUR capacity math (R2/R5),
 * Client Overlay conflict detection (R6), and mandatory Exit Reason Codes (R7).
 */

import type { ProgrammeId } from "./portfolioMonitor.ts";

export type SelectionQueue =
  | "hotspots"
  | "new_triggers"
  | "annual_renewal"
  | "stalled_escalations"
  | "client_overlays"
  | "terminations";

export type SelectionActionType = "INCLUDE" | "CONTINUE" | "TERMINATE" | "DECLINE_MONITOR";

export type ExitReasonCode =
  | "objectives_met"
  | "below_threshold_divested"
  | "unresponsive_exhausted"
  | "exclusion_referral"
  | "consolidated";

export const VALID_EXIT_REASON_CODES: readonly ExitReasonCode[] = [
  "objectives_met",
  "below_threshold_divested",
  "unresponsive_exhausted",
  "exclusion_referral",
  "consolidated",
];

export type CoverageTier = "bilateral" | "collaborative" | "letter" | "routine" | "monitor";

export type CoalitionRole =
  | "N/A (Individual)"
  | "Lead Engager"
  | "Co-Lead"
  | "Active Participant"
  | "Passive Signatory";

export type SelectionProgrammeAction = {
  programme_id: ProgrammeId | string;
  action: SelectionActionType;
  exit_reason_code?: ExitReasonCode | null;
  rationale?: string;
};

export type SelectionCandidate = {
  company_uuid: string;
  issuer_name: string;
  sector: string;
  region: string;
  queue: SelectionQueue;
  exposure_eur: number;
  financed_emissions_ktco2e: number;
  composite_risk_score: number;
  max_programme_gap: number;
  norm_severity: number;
  current_tier?: CoverageTier | null;
  active_programmes: string[];
  client_overlay_severity?: number;
  client_overlay_mandates?: string[];
  gorules_recommended_tier?: CoverageTier;
  gorules_recommended_programmes?: string[];
};

export type StagedDecision = {
  company_uuid: string;
  proposed_tier: CoverageTier;
  interaction_class: "Engagement" | "Dialogue";
  coalition_role: CoalitionRole;
  actions: SelectionProgrammeAction[];
  rationale_memo: string;
  memo_dirty?: boolean;
  analyst_id?: string;
};

export type CapacityBudget = {
  max_bilateral_slots: number;
  current_bilateral_slots: number;
  current_covered_aum_eur: number;
  current_covered_emissions_ktco2e: number;
};

export type CandidateFilter = {
  queue?: SelectionQueue | "all";
  minExposureEur?: number;
  minGapScore?: number;
  search?: string;
};

export function filterCandidates(
  candidates: SelectionCandidate[],
  filter: CandidateFilter,
): SelectionCandidate[] {
  const needle = (filter.search ?? "").trim().toLowerCase();
  const minEur = Number.isFinite(filter.minExposureEur ?? 0) ? (filter.minExposureEur ?? 0) : 0;
  const minGap = Number.isFinite(filter.minGapScore ?? 0) ? (filter.minGapScore ?? 0) : 0;

  return candidates.filter((c) => {
    if (filter.queue && filter.queue !== "all" && c.queue !== filter.queue) return false;
    if (c.exposure_eur < minEur) return false;
    if (c.max_programme_gap < minGap) return false;
    if (needle) {
      const hay = `${c.issuer_name} ${c.sector} ${c.region} ${c.company_uuid}`.toLowerCase();
      if (!hay.includes(needle)) return false;
    }
    return true;
  });
}

function _extractActionEntries(actions: unknown): { programme_id: string; action: string; exit_reason_code?: string | null }[] {
  if (Array.isArray(actions)) {
    return actions.map((a) => ({
      programme_id: String((a as Record<string, unknown>).programme_id ?? (a as Record<string, unknown>).programmeId ?? ""),
      action: String((a as Record<string, unknown>).action ?? ""),
      exit_reason_code: ((a as Record<string, unknown>).exit_reason_code ?? (a as Record<string, unknown>).exitReason ?? null) as string | null,
    }));
  }
  if (actions && typeof actions === "object") {
    return Object.entries(actions as Record<string, unknown>).map(([pid, act]) => ({
      programme_id: pid,
      action: String(act ?? ""),
    }));
  }
  return [];
}

function _issuerEur(row: Record<string, unknown>): number {
  const v = Number(row.aggregatedEur ?? row.exposure_eur ?? row.exposureEur ?? 0);
  return Number.isFinite(v) ? v : 0;
}

function _issuerEmissions(row: Record<string, unknown>): number {
  const v = Number(row.financedEmissionsKt ?? row.financed_emissions_ktco2e ?? 0);
  return Number.isFinite(v) ? v : 0;
}

export function filterSelectionQueue<T extends Record<string, unknown>>(
  issuers: readonly T[],
  opts: Record<string, unknown> = {},
): T[] {
  const queue = String(opts.queue ?? "all").toLowerCase();
  const rawMinEur = Number(opts.minEur ?? opts.minExposureEur ?? 0) || 0;
  const minEur = rawMinEur > 0 && rawMinEur < 10_000 ? rawMinEur * 1_000_000 : rawMinEur;
  const minGap = Number(opts.minGap ?? opts.minGapScore ?? 0) || 0;
  const search = String(opts.search ?? "").trim().toLowerCase();

  return issuers.filter((row) => {
    const eur = _issuerEur(row);
    if (eur < minEur) return false;
    const gapsObj = (row.programmeGaps ?? row.programme_gaps) as Record<string, number> | undefined;
    const maxGap = Math.max(
      Number(row.max_programme_gap ?? 0) || 0,
      Number(row.walkTalkGap ?? row.walk_talk_gap ?? 0) || 0,
      ...(gapsObj ? Object.values(gapsObj).filter((v) => Number.isFinite(v)) : [0]),
    );
    if (maxGap < minGap) return false;

    const progs = Array.isArray(row.programmes ?? row.active_programmes)
      ? ((row.programmes ?? row.active_programmes) as string[])
      : [];
    const tier = String(row.tier ?? row.current_tier ?? "monitor").toLowerCase();
    const escStep = Number(row.escalationStep ?? row.current_escalation_step ?? 1) || 1;
    const stalled = Number(row.stalledDays ?? 0) || 0;

    if (queue === "inclusion" && !(progs.length === 0 || tier === "monitor")) return false;
    if (queue === "continuation" && !(progs.length > 0 && tier !== "monitor")) return false;
    if (queue === "termination" && !(escStep >= 4 || stalled >= 90 || row.queue === "terminations")) return false;
    if (queue === "drifted") {
      if ("isDrifted" in row || "drifted" in row) {
        if (!(row.isDrifted ?? row.drifted)) return false;
      } else if ("recommendedTier" in row) {
        if (String(row.recommendedTier ?? "").toLowerCase() === tier) return false;
      } else if (!(row.queue === "drifted" || Number(row.walkTalkGap ?? 0) >= 20)) {
        return false;
      }
    }
    if (queue === "staged" && !(row.staged === true || row.queue === "staged")) return false;

    if (search) {
      const hay = `${row.issuerName ?? row.issuer_name ?? ""} ${row.sector ?? ""} ${row.region ?? ""}`.toLowerCase();
      if (!hay.includes(search)) return false;
    }
    return true;
  });
}

export function buildDecisionMemo(
  issuer: Record<string, unknown>,
  draft: Record<string, unknown>,
): string {
  const name = String(issuer.issuerName ?? issuer.issuer_name ?? "Issuer");
  const eurM = (_issuerEur(issuer) / 1_000_000).toFixed(1);
  const em = _issuerEmissions(issuer).toFixed(1);
  const tier = String(draft.tier ?? draft.proposed_tier ?? "bilateral").toLowerCase();
  const entries = _extractActionEntries(draft.actions);
  const summary = entries.map((e) => `${e.action}:${e.programme_id}`).join(", ") || "MONITOR";
  const policyVer = draft.policyVersion ? ` (policy ${String(draft.policyVersion)})` : "";
  return `${name} (EUR ${eurM}M / €${eurM}M exposure, ${em} ktCO2e): proposed tier '${tier}' with actions [${summary}]${policyVer}.`;
}

export function applyGoRulesProposal(
  candidate: SelectionCandidate | Record<string, unknown>,
  proposal?: Record<string, unknown>,
): StagedDecision & Record<string, unknown> {
  const row = candidate as Record<string, unknown>;
  const eur = _issuerEur(row);
  const risk = Number(row.compositeRisk ?? row.composite_risk_score ?? 0) || 0;
  const maxGap = Number(row.max_programme_gap ?? row.walkTalkGap ?? 0) || 0;
  const activeProgs = (row.active_programmes ?? row.programmes ?? []) as string[];

  const rawTier = String(
    proposal?.recommendedTier ??
      proposal?.tier ??
      row.gorules_recommended_tier ??
      (eur >= 105_000_000 && risk >= 72 ? "bilateral" : maxGap >= 50 ? "letter" : "monitor"),
  ).toLowerCase() as CoverageTier;

  const interactionClass = (proposal?.recommendedInteractionClass ??
    (rawTier === "routine" || rawTier === "monitor" ? "Dialogue" : "Engagement")) as "Engagement" | "Dialogue";

  let actions: SelectionProgrammeAction[];
  if (proposal?.recommendedActions && typeof proposal.recommendedActions === "object") {
    actions = _extractActionEntries(proposal.recommendedActions).map((e) => ({
      programme_id: e.programme_id,
      action: e.action as SelectionActionType,
    }));
  } else {
    const progs =
      Array.isArray(row.gorules_recommended_programmes) && (row.gorules_recommended_programmes as string[]).length > 0
        ? (row.gorules_recommended_programmes as string[])
        : activeProgs.length > 0
          ? activeProgs
          : ["climate"];
    actions = progs.map((pid) => ({
      programme_id: pid,
      action: activeProgs.includes(pid) ? "CONTINUE" : "INCLUDE",
    }));
  }

  const memo = buildDecisionMemo(row, { tier: rawTier, actions, policyVersion: proposal?.policyVersion });
  return {
    company_uuid: String(row.company_uuid ?? row.companyUuid ?? ""),
    companyUuid: String(row.companyUuid ?? row.company_uuid ?? ""),
    tier: rawTier,
    proposed_tier: rawTier,
    interaction_class: interactionClass,
    interactionClass,
    coalition_role: rawTier === "collaborative" ? "Active Participant" : "N/A (Individual)",
    actions,
    rationale_memo: memo,
    rationaleMemo: memo,
    memo,
    memo_dirty: false,
    memoDirty: false,
    policyVersion: proposal?.policyVersion ?? "v2.4",
  };
}

export function buildDeterministicMemo(
  candidate: SelectionCandidate,
  tier: CoverageTier,
  actions: SelectionProgrammeAction[],
): string {
  return buildDecisionMemo(candidate as unknown as Record<string, unknown>, { tier, actions });
}

export function regenerateRationaleMemo(
  candidate: SelectionCandidate,
  decision: StagedDecision,
  force = false,
): string {
  if (decision.memo_dirty && !force) {
    return decision.rationale_memo;
  }
  return buildDeterministicMemo(candidate, decision.proposed_tier, decision.actions);
}

export function updateSelectionDraft(
  draft: Record<string, unknown>,
  patch: Record<string, unknown>,
): Record<string, unknown> {
  const next = { ...draft, ...patch };
  const isDirty = Boolean(draft.memoDirty ?? draft.memo_dirty);
  const explicitMemo = "memo" in patch || "rationaleMemo" in patch || "rationale_memo" in patch;
  if (isDirty && !explicitMemo) {
    const existing = draft.memo ?? draft.rationaleMemo ?? draft.rationale_memo;
    next.memo = existing;
    next.rationaleMemo = existing;
    next.rationale_memo = existing;
    next.memoDirty = true;
    next.memo_dirty = true;
  }
  return next;
}

export function regenerateDecisionMemo(
  draft: Record<string, unknown>,
  issuer: Record<string, unknown>,
): Record<string, unknown> {
  const memo = buildDecisionMemo(issuer, draft);
  return {
    ...draft,
    memo,
    rationaleMemo: memo,
    rationale_memo: memo,
    memoDirty: false,
    memo_dirty: false,
  };
}

/**
 * Tiered Four-Eyes RBAC classifier (Rule R1):
 * - Bilateral INCLUDE -> Four-Eyes Approver required
 * - Any TERMINATE -> Four-Eyes Approver required
 * - Letter/Routine CONTINUE -> Analyst direct ratification permitted
 */
export function requiresFourEyes(decision: StagedDecision | Record<string, unknown>): boolean {
  const rec = decision as Record<string, unknown>;
  const tier = String(rec.proposed_tier ?? rec.tier ?? "").toLowerCase();
  const entries = _extractActionEntries(rec.actions);
  for (const act of entries) {
    const a = act.action.toUpperCase();
    if (a === "TERMINATE") return true;
    if (a === "INCLUDE" && tier === "bilateral") return true;
  }
  return false;
}

export function detectOverlayConflict(candidate: SelectionCandidate): {
  hasConflict: boolean;
  severity: number;
  mandates: string[];
} {
  const severity = Number.isFinite(candidate.client_overlay_severity ?? 0)
    ? (candidate.client_overlay_severity ?? 0)
    : 0;
  const mandates = candidate.client_overlay_mandates ?? [];
  return {
    hasConflict: severity >= 4,
    severity,
    mandates,
  };
}

export function detectOverlayConflicts(
  issuer: Record<string, unknown>,
  draft: Record<string, unknown>,
): Record<string, unknown>[] {
  const conflicts: Record<string, unknown>[] = [];
  const normSev = Number(issuer.normSeverity ?? issuer.norm_severity ?? issuer.client_overlay_severity ?? 0) || 0;
  const entries = _extractActionEntries(draft.actions);
  for (const e of entries) {
    const act = e.action.toUpperCase();
    if (e.programme_id === "norm_violations" && (act === "TERMINATE" || act === "DECLINE_MONITOR") && normSev >= 4) {
      conflicts.push({
        programmeId: "norm_violations",
        severity: normSev,
        reason: `Norm violation severity ${normSev}/5 conflicts with ${act}`,
      });
    }
  }
  const composite = Number(issuer.compositeRisk ?? issuer.composite_risk_score ?? 0) || 0;
  const eur = _issuerEur(issuer);
  const tier = String(draft.tier ?? draft.proposed_tier ?? "").toLowerCase();
  const hasTerminate = entries.some((e) => e.action.toUpperCase() === "TERMINATE");
  if (eur >= 105_000_000 && composite >= 72 && (tier === "monitor" || hasTerminate)) {
    conflicts.push({
      programmeId: "coverage",
      severity: 5,
      reason: "Critical EUR 105M+ Hot-Spot cannot be downgraded or terminated without overlay review",
    });
  }
  return conflicts;
}

export function validateSelectionDraft(draft: Record<string, unknown>): {
  valid: boolean;
  ok: boolean;
  canRatify: boolean;
  errors: string[];
} {
  const errors: string[] = [];
  const entries = _extractActionEntries(draft.actions);
  const activeEntries = entries.filter((e) => {
    const a = e.action.toUpperCase();
    return a === "INCLUDE" || a === "CONTINUE" || a === "TERMINATE";
  });
  if (activeEntries.length === 0) {
    errors.push("At least one active engagement action (INCLUDE, CONTINUE, or TERMINATE) is required");
  }
  const draftExit = String(draft.exitReason ?? draft.exit_reason_code ?? "").trim();
  for (const act of entries) {
    if (act.action.toUpperCase() === "TERMINATE") {
      const code = String(act.exit_reason_code ?? draftExit).trim();
      if (!code || !(VALID_EXIT_REASON_CODES as readonly string[]).includes(code)) {
        errors.push(`TERMINATE on programme '${act.programme_id}' requires a valid canonical exitReason`);
      }
    }
  }
  const valid = errors.length === 0;
  return { valid, ok: valid, canRatify: valid, errors };
}

export function validateStagedDecision(decision: StagedDecision): { valid: boolean; errors: string[] } {
  const res = validateSelectionDraft(decision as unknown as Record<string, unknown>);
  return { valid: res.valid, errors: res.errors };
}

export function canCommitStagedBatch(staged: readonly unknown[]): boolean {
  return Array.isArray(staged) && staged.length > 0;
}

export function commitStagedBatch(state: Record<string, unknown>): Record<string, unknown> {
  const staged = Array.isArray(state.staged) ? (state.staged as Record<string, unknown>[]) : [];
  const existingHistory = Array.isArray(state.lifecycleHistory ?? state.history)
    ? ([...(state.lifecycleHistory ?? state.history) as Record<string, unknown>[]])
    : [];
  if (staged.length === 0) {
    return { ...state, staged: [], lifecycleHistory: existingHistory, history: existingHistory };
  }
  const now = new Date().toISOString();
  const appended = staged.map((item, idx) => ({
    eventId: `ple_${Date.now()}_${idx}`,
    companyUuid: item.companyUuid ?? item.company_uuid ?? "",
    tier: item.tier ?? item.proposed_tier ?? "bilateral",
    actions: item.actions ?? {},
    exitReason: item.exitReason ?? item.exit_reason_code ?? null,
    promotedExpectationIds: item.promotedExpectationIds ?? [],
    ratifiedAt: now,
  }));
  const nextHistory = [...existingHistory, ...appended];
  return {
    ...state,
    staged: [],
    lifecycleHistory: nextHistory,
    history: nextHistory,
    promotedObjectivesCount: staged.reduce(
      (s, i) => s + (Array.isArray(i.promotedExpectationIds) ? i.promotedExpectationIds.length : 0),
      0,
    ),
  };
}

export function computeCapacityProjection(
  issuers: readonly Record<string, unknown>[],
  drafts: Record<string, Record<string, unknown>> = {},
  maxSlots = 10,
): Record<string, unknown> {
  let baseBilateral = 0;
  let projBilateral = 0;
  let totalEmissions = 0;
  let baseCoveredEmissions = 0;
  let projCoveredEmissions = 0;

  for (const row of issuers) {
    const id = String(row.companyUuid ?? row.company_uuid ?? "");
    const em = _issuerEmissions(row);
    totalEmissions += em;
    const baseTier = String(row.tier ?? row.current_tier ?? "monitor").toLowerCase();
    const wasBilat = baseTier === "bilateral";
    if (wasBilat) {
      baseBilateral += 1;
      baseCoveredEmissions += em;
    }
    const draft = drafts[id];
    let willBilat = wasBilat;
    if (draft) {
      const entries = _extractActionEntries(draft.actions);
      const allTerminated = entries.length > 0 && entries.every((e) => e.action.toUpperCase() === "TERMINATE");
      const draftTier = String(draft.tier ?? draft.proposed_tier ?? baseTier).toLowerCase();
      willBilat = !allTerminated && draftTier === "bilateral";
    }
    if (willBilat) {
      projBilateral += 1;
      projCoveredEmissions += em;
    }
  }

  const basePct = totalEmissions > 0 ? (baseCoveredEmissions / totalEmissions) * 100 : 0;
  const projPct = totalEmissions > 0 ? (projCoveredEmissions / totalEmissions) * 100 : 0;
  const emissionsDeltaPp = Math.round((projPct - basePct) * 100) / 100;
  const isOverCapacity = projBilateral > maxSlots;
  return {
    maxSlots,
    baseBilateral,
    projBilateral,
    projectedBilateral: projBilateral,
    deltaBilateral: projBilateral - baseBilateral,
    remainingSlots: maxSlots - projBilateral,
    isOverCapacity,
    overCapacity: isOverCapacity,
    emissionsDeltaPp,
    coveredEmissionsDeltaPp: emissionsDeltaPp,
    deltaEmissionsPct: emissionsDeltaPp,
  };
}

export function computeCapacityDelta(
  budget: CapacityBudget,
  candidates: SelectionCandidate[],
  staged: StagedDecision[],
): {
  deltaBilateralSlots: number;
  projectedBilateralSlots: number;
  remainingBilateralSlots: number;
  overflowWarning: boolean;
  deltaCoveredAumEur: number;
  deltaCoveredEmissionsKtco2e: number;
} {
  const byId = new Map(candidates.map((c) => [c.company_uuid, c]));
  let deltaSlots = 0;
  let deltaAum = 0;
  let deltaEmissions = 0;

  for (const dec of staged) {
    const cand = byId.get(dec.company_uuid);
    if (!cand) continue;
    const wasBilateral = cand.current_tier === "bilateral";
    const allTerminated = dec.actions.length > 0 && dec.actions.every((a) => a.action === "TERMINATE");
    const willBeBilateral = !allTerminated && dec.proposed_tier === "bilateral";

    if (!wasBilateral && willBeBilateral) {
      deltaSlots += 1;
      deltaAum += cand.exposure_eur;
      deltaEmissions += cand.financed_emissions_ktco2e;
    } else if (wasBilateral && !willBeBilateral) {
      deltaSlots -= 1;
      deltaAum -= cand.exposure_eur;
      deltaEmissions -= cand.financed_emissions_ktco2e;
    }
  }

  const projected = budget.current_bilateral_slots + deltaSlots;
  const remaining = budget.max_bilateral_slots - projected;
  return {
    deltaBilateralSlots: deltaSlots,
    projectedBilateralSlots: projected,
    remainingBilateralSlots: remaining,
    overflowWarning: projected > budget.max_bilateral_slots,
    deltaCoveredAumEur: Math.round(deltaAum * 100) / 100,
    deltaCoveredEmissionsKtco2e: Math.round(deltaEmissions * 100) / 100,
  };
}

export function buildBatchCommitPayload(staged: StagedDecision[]): {
  ok: boolean;
  errors: string[];
  company_uuids: string[];
} {
  if (staged.length === 0) {
    return { ok: false, errors: ["Batch commit requires at least one staged review"], company_uuids: [] };
  }
  const errors: string[] = [];
  for (const dec of staged) {
    const check = validateStagedDecision(dec);
    if (!check.valid) {
      errors.push(...check.errors.map((e) => `${dec.company_uuid}: ${e}`));
    }
  }
  return {
    ok: errors.length === 0,
    errors,
    company_uuids: errors.length === 0 ? staged.map((d) => d.company_uuid) : [],
  };
}

export function promoteToSmartObjective(
  programmeId: string,
  expectationTitle: string,
  targetYear = 2027,
): {
  programme_id: string;
  description: string;
  ambition_level: "Transparency" | "Operational" | "Strategic";
  target_date: string;
} {
  return {
    programme_id: programmeId,
    description: `Achieve verifiable compliance with '${expectationTitle}' by Q4 ${targetYear}`,
    ambition_level: programmeId === "climate" ? "Strategic" : "Operational",
    target_date: `${targetYear}-12-31`,
  };
}
