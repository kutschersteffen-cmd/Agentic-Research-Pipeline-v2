/**
 * Pure-logic helpers for StewardIQ Workspace 5: Policy Simulator (Feature F27).
 * Enforces deterministic EUR simulation (R2/R5), ZEN 2.0.2 tier validation, and Four-Eyes activation (R1).
 */

export type PolicyControls = {
  bilateral_aum_threshold_eur: number;
  stalled_sla_days: number;
  walk_talk_gap_trigger: number;
  auto_flag_chair_vote_step_3: boolean;
  hard_capex_alignment_gate: boolean;
};

export const DEFAULT_POLICY_CONTROLS: PolicyControls = {
  bilateral_aum_threshold_eur: 105_000_000,
  stalled_sla_days: 90,
  walk_talk_gap_trigger: 15,
  auto_flag_chair_vote_step_3: true,
  hard_capex_alignment_gate: false,
};

export const RETIRED_TIER_KEYS: readonly string[] = [
  "priority_bilateral",
  "scaled_baseline",
  "systemic",
  "thematic_collaborative",
];

export type PolicySimIssuer = {
  company_uuid: string;
  issuer_name: string;
  exposure_eur: number;
  financed_emissions_ktco2e: number;
  walk_talk_gap: number;
  days_since_activity?: number;
  capex_aligned?: boolean;
};

export type PolicySimulationResult = {
  currency: "EUR";
  bilateral_count: number;
  covered_aum_eur: number;
  covered_emissions_ktco2e: number;
  escalation_flags: number;
};

export function resetPolicyControls(): PolicyControls {
  return { ...DEFAULT_POLICY_CONTROLS };
}

export function clampPolicyControls(input: Partial<PolicyControls>): PolicyControls {
  const num = (v: number | undefined, fallback: number, min: number, max: number): number => {
    const raw = typeof v === "number" && Number.isFinite(v) ? v : fallback;
    return Math.min(max, Math.max(min, raw));
  };
  return {
    bilateral_aum_threshold_eur: num(
      input.bilateral_aum_threshold_eur,
      DEFAULT_POLICY_CONTROLS.bilateral_aum_threshold_eur,
      1_000_000,
      5_000_000_000,
    ),
    stalled_sla_days: Math.round(num(input.stalled_sla_days, DEFAULT_POLICY_CONTROLS.stalled_sla_days, 15, 365)),
    walk_talk_gap_trigger: num(input.walk_talk_gap_trigger, DEFAULT_POLICY_CONTROLS.walk_talk_gap_trigger, 0, 100),
    auto_flag_chair_vote_step_3: Boolean(
      input.auto_flag_chair_vote_step_3 ?? DEFAULT_POLICY_CONTROLS.auto_flag_chair_vote_step_3,
    ),
    hard_capex_alignment_gate: Boolean(
      input.hard_capex_alignment_gate ?? DEFAULT_POLICY_CONTROLS.hard_capex_alignment_gate,
    ),
  };
}

export function simulatePolicyImpact(
  issuers: PolicySimIssuer[],
  rawControls: Partial<PolicyControls>,
): PolicySimulationResult {
  const controls = clampPolicyControls(rawControls);
  let bilateralCount = 0;
  let coveredAum = 0;
  let coveredEmissions = 0;
  let escalationFlags = 0;

  for (const row of issuers) {
    const eur = Number.isFinite(row.exposure_eur) ? row.exposure_eur : 0;
    const em = Number.isFinite(row.financed_emissions_ktco2e) ? row.financed_emissions_ktco2e : 0;
    const gap = Number.isFinite(row.walk_talk_gap) ? row.walk_talk_gap : 0;
    const days = Number.isFinite(row.days_since_activity ?? 0) ? (row.days_since_activity ?? 0) : 0;

    const qualifiesBilateral =
      eur >= controls.bilateral_aum_threshold_eur ||
      (controls.hard_capex_alignment_gate && row.capex_aligned === false && eur >= 25_000_000);

    if (qualifiesBilateral) {
      bilateralCount += 1;
      coveredAum += eur;
      coveredEmissions += em;
    }

    const stalled = days > controls.stalled_sla_days;
    const gapTriggered = gap >= controls.walk_talk_gap_trigger;
    if (stalled || gapTriggered || (controls.auto_flag_chair_vote_step_3 && qualifiesBilateral && gapTriggered)) {
      escalationFlags += 1;
    }
  }

  return {
    currency: "EUR",
    bilateral_count: bilateralCount,
    covered_aum_eur: Math.round(coveredAum * 100) / 100,
    covered_emissions_ktco2e: Math.round(coveredEmissions * 100) / 100,
    escalation_flags: escalationFlags,
  };
}

export function validatePolicyGraphTiers(graph: unknown): { valid: boolean; ok: boolean; retiredFound: string[] } {
  const serialized = JSON.stringify(graph ?? {});
  const retiredFound = RETIRED_TIER_KEYS.filter((k) => serialized.includes(k));
  const valid = retiredFound.length === 0;
  return { valid, ok: valid, retiredFound };
}

export const validatePolicyGraph = validatePolicyGraphTiers;

export type SimulatorParams = {
  aum: number;
  sla: number;
  gap: number;
  chairRule: boolean;
  capexRule: boolean;
};

export function resetSimulator(): SimulatorParams {
  return { aum: 105, sla: 90, gap: 15, chairRule: true, capexRule: false };
}

export function simulatePolicy(
  issuers: readonly Record<string, unknown>[],
  rawParams: Record<string, unknown> = {},
): Record<string, unknown> {
  const base = resetSimulator();
  const aumM = Number.isFinite(Number(rawParams.aum))
    ? Number(rawParams.aum)
    : Number.isFinite(Number(rawParams.bilateral_aum_threshold_eur))
      ? Number(rawParams.bilateral_aum_threshold_eur) / 1_000_000
      : base.aum;
  const sla = Number.isFinite(Number(rawParams.sla ?? rawParams.stalled_sla_days))
    ? Number(rawParams.sla ?? rawParams.stalled_sla_days)
    : base.sla;
  const gapThresh = Number.isFinite(Number(rawParams.gap ?? rawParams.walk_talk_gap_trigger))
    ? Number(rawParams.gap ?? rawParams.walk_talk_gap_trigger)
    : base.gap;
  const chairRule = Boolean(rawParams.chairRule ?? rawParams.auto_flag_chair_vote_step_3 ?? base.chairRule);
  const capexRule = Boolean(rawParams.capexRule ?? rawParams.hard_capex_alignment_gate ?? base.capexRule);

  const isBaseline =
    aumM === base.aum && sla === base.sla && gapThresh === base.gap && chairRule === base.chairRule && capexRule === base.capexRule;

  const thresholdEur = Math.max(0, aumM) * 1_000_000;
  const letterThresholdEur = Math.max(0, thresholdEur * 0.35);

  const dist = { bilateral: 0, letter: 0, monitor: 0 };
  let tiersFlipped = 0;
  let coveredAumEur = 0;
  let coveredEmissionsKt = 0;
  let escalationFlags = 0;
  let chairVoteFlags = 0;
  const affectedIssuers: Record<string, unknown>[] = [];

  for (const row of issuers) {
    const eur = Number(row.aggregatedEur ?? row.exposure_eur ?? row.exposureEur ?? 0) || 0;
    const em = Number(row.financedEmissionsKt ?? row.financed_emissions_ktco2e ?? 0) || 0;
    const gap = Number(row.walkTalkGap ?? row.walk_talk_gap ?? 0) || 0;
    const stalledDays = Number(row.stalledDays ?? row.days_since_activity ?? 0) || 0;
    const greenCapex = Number(row.greenCapexPct ?? (row.capex_aligned === false ? 10 : 50));
    const escStep = Number(row.escalationStep ?? row.current_escalation_step ?? 1) || 1;
    const baseTierRaw = String(row.tier ?? row.coverage_tier ?? "monitor").toLowerCase();
    const baseTier: "bilateral" | "letter" | "monitor" =
      baseTierRaw === "bilateral" || baseTierRaw === "letter" || baseTierRaw === "monitor" ? baseTierRaw : "monitor";

    let simTier: "bilateral" | "letter" | "monitor" = baseTier;
    if (!isBaseline) {
      if (eur >= thresholdEur || (capexRule && greenCapex < 30 && eur >= 25_000_000)) {
        simTier = "bilateral";
      } else if (eur >= letterThresholdEur || gap >= gapThresh) {
        simTier = "letter";
      } else {
        simTier = "monitor";
      }
    }

    dist[simTier] += 1;
    if (simTier === "bilateral") {
      coveredAumEur += eur;
      coveredEmissionsKt += em;
    }
    const stalled = stalledDays > sla;
    const gapTripped = gap >= gapThresh;
    const chairTripped = chairRule && escStep >= 3;
    if (stalled || gapTripped) escalationFlags += 1;
    if (chairTripped) chairVoteFlags += 1;

    if (simTier !== baseTier) {
      tiersFlipped += 1;
      affectedIssuers.push({
        companyUuid: row.companyUuid ?? row.company_uuid ?? "",
        issuerName: row.issuerName ?? row.issuer_name ?? "",
        fromTier: baseTier,
        toTier: simTier,
        exposureEur: eur,
      });
    }
  }

  return {
    currency: "EUR",
    tiersFlipped,
    tiers_flipped: tiersFlipped,
    simDistribution: dist,
    distribution: dist,
    bilateral: dist.bilateral,
    letter: dist.letter,
    monitor: dist.monitor,
    bilateral_count: dist.bilateral,
    covered_aum_eur: Math.round(coveredAumEur * 100) / 100,
    coveredAumEur: Math.round(coveredAumEur * 100) / 100,
    covered_emissions_ktco2e: Math.round(coveredEmissionsKt * 100) / 100,
    escalation_flags: escalationFlags,
    chairVoteFlags,
    affectedIssuers,
  };
}

export function canActivatePolicy(
  savedBy: string,
  actorUserId: string,
  actorRole: "viewer" | "analyst" | "approver",
): { allowed: boolean; reason?: string } {
  const actor = actorUserId.trim().toLowerCase();
  if (!actor || actor === "model") {
    return { allowed: false, reason: "Rule R1: human approver identity required" };
  }
  if (actorRole !== "approver") {
    return { allowed: false, reason: "Only approvers may activate a GoRules policy version" };
  }
  if (actor === savedBy.trim().toLowerCase()) {
    return { allowed: false, reason: "Four-Eyes violation: policy activator must differ from author" };
  }
  return { allowed: true };
}
