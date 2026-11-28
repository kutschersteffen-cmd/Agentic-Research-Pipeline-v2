/**
 * Pure-logic helpers for StewardIQ Workspace 4: 360° Issuer War-Room (Features F24 & F25).
 * Enforces Rule R1 (Four-Eyes), Rule R7 (Role Caps & Zero-Leakage), Rule R8 (Barrier Polarity), and E6 Gate.
 */

export type WarRoomTab = "watchdog" | "voice" | "voting" | "sparring" | "brief";

export const WAR_ROOM_TABS: readonly { id: WarRoomTab; label: string }[] = [
  { id: "watchdog", label: "3-Part Watchdog" },
  { id: "voice", label: "VOICE Influence & Gate" },
  { id: "voting", label: "AGM Conflict Shield" },
  { id: "sparring", label: "Red-Team Sparring" },
  { id: "brief", label: "PM 90s Brief" },
];

export type CanonicalCoalitionRole =
  | "N/A (Individual)"
  | "Lead Engager"
  | "Co-Lead"
  | "Active Participant"
  | "Passive Signatory";

export const COALITION_ROLE_CAPS: Record<CanonicalCoalitionRole, number> = {
  "N/A (Individual)": 5,
  "Lead Engager": 5,
  "Co-Lead": 5,
  "Active Participant": 4,
  "Passive Signatory": 2,
};

export const ESCALATION_LADDER_STEPS: readonly { step: number; label: string }[] = [
  { step: 1, label: "Private Dialogue" },
  { step: 2, label: "Formal Board Letter" },
  { step: 3, label: "Chair / Lead Director Meeting" },
  { step: 4, label: "Vote Against Management" },
  { step: 5, label: "File / Co-File Resolution" },
  { step: 6, label: "Public Statement / Divestment Review" },
];

export function normalizeCoalitionRole(raw: string): CanonicalCoalitionRole {
  const cleaned = raw.trim();
  const aliases: Record<string, CanonicalCoalitionRole> = {
    solo: "N/A (Individual)",
    individual: "N/A (Individual)",
    "n/a (individual)": "N/A (Individual)",
    lead: "Lead Engager",
    "lead engager": "Lead Engager",
    "co-lead": "Co-Lead",
    supporting: "Active Participant",
    "active participant": "Active Participant",
    "passive signatory": "Passive Signatory",
  };
  const found = aliases[cleaned.toLowerCase()];
  if (!found) {
    throw new Error(`Invalid coalition role: ${raw}`);
  }
  return found;
}

export function getCoalitionRoleCap(role: string): number {
  const canonical = normalizeCoalitionRole(role);
  return COALITION_ROLE_CAPS[canonical];
}

export function canRemoveProgramme(
  activeProgrammes: string[],
  programmeId: string,
): { ok: boolean; reason?: string } {
  if (!activeProgrammes.includes(programmeId)) {
    return { ok: false, reason: `Programme '${programmeId}' is not active on this issuer` };
  }
  if (activeProgrammes.length <= 1) {
    return { ok: false, reason: "Cannot remove the last active programme from an open engagement case" };
  }
  return { ok: true };
}

export function formatEscalationLadder(currentStep: number) {
  const clamped = Math.max(1, Math.min(6, Math.round(Number.isFinite(currentStep) ? currentStep : 1)));
  return ESCALATION_LADDER_STEPS.map((s) => ({
    ...s,
    state: s.step < clamped ? "completed" : s.step === clamped ? "active" : "upcoming",
  }));
}

/**
 * Rule R8 Transition Barrier Polarity Lock + separate staleness vs confidence tracking (>548 days).
 * H = High feasibility (low structural barrier), L = Low feasibility (high structural barrier).
 */
export function formatBarrierCell(
  rating: string,
  confidence: string,
  updatedAtIso?: string | null,
  nowIso = new Date().toISOString(),
): {
  rating: "H" | "M" | "L" | "N/A";
  feasibilityLabel: string;
  isLowFeasibility: boolean;
  tone: "emerald" | "amber" | "rose" | "slate";
  confidence: string;
  isStale: boolean;
  ageDays: number | null;
} {
  const code = rating.trim().toUpperCase();
  let ageDays: number | null = null;
  let isStale = false;
  if (updatedAtIso) {
    const diffMs = Date.parse(nowIso) - Date.parse(updatedAtIso);
    if (Number.isFinite(diffMs)) {
      ageDays = Math.max(0, Math.floor(diffMs / 86_400_000));
      isStale = ageDays > 548;
    }
  }
  if (code === "H") {
    return {
      rating: "H",
      feasibilityLabel: "High feasibility (low structural barrier)",
      isLowFeasibility: false,
      tone: "emerald",
      confidence,
      isStale,
      ageDays,
    };
  }
  if (code === "M") {
    return {
      rating: "M",
      feasibilityLabel: "Moderate feasibility",
      isLowFeasibility: false,
      tone: "amber",
      confidence,
      isStale,
      ageDays,
    };
  }
  if (code === "L") {
    return {
      rating: "L",
      feasibilityLabel: "Low feasibility (high structural barrier)",
      isLowFeasibility: true,
      tone: "rose",
      confidence,
      isStale,
      ageDays,
    };
  }
  return {
    rating: "N/A",
    feasibilityLabel: "Unrated",
    isLowFeasibility: false,
    tone: "slate",
    confidence,
    isStale,
    ageDays,
  };
}

export type VoiceAssessmentDraft = {
  influence_level: number;
  investor_described_outputs: string;
  verifiable_outcomes: string;
  external_confounders: string;
  influence_rationale: string;
  supporting_artifact_ref: string;
  validation_status?: string;
  assessed_by?: string;
  validator_name?: string | null;
};

export function validateVoiceAssessment(
  draft: VoiceAssessmentDraft,
  coalitionRole: string,
): { valid: boolean; errors: string[] } {
  const errors: string[] = [];
  const cap = getCoalitionRoleCap(coalitionRole);
  if (draft.influence_level < 1 || draft.influence_level > 5) {
    errors.push("influence_level must be between 1 and 5");
  }
  if (draft.influence_level > cap) {
    errors.push(`influence_level ${draft.influence_level} exceeds role cap L${cap} for ${coalitionRole}`);
  }
  if (!draft.investor_described_outputs.trim()) errors.push("investor_described_outputs is required");
  if (!draft.verifiable_outcomes.trim()) errors.push("verifiable_outcomes is required");
  if (!draft.supporting_artifact_ref.trim()) errors.push("supporting_artifact_ref is required");
  if (draft.influence_level >= 3) {
    if (!draft.external_confounders.trim()) {
      errors.push("external_confounders is mandatory for L3+ VOICE claims");
    }
    if (draft.validation_status === "Not Required") {
      errors.push("L3+ VOICE claims cannot have validation_status='Not Required'");
    }
  }
  if (draft.assessed_by && draft.validator_name) {
    if (draft.assessed_by.trim().toLowerCase() === draft.validator_name.trim().toLowerCase()) {
      errors.push("Four-Eyes violation: validator must differ from assessor");
    }
  }
  return { valid: errors.length === 0, errors };
}

export function validateOutreachEmailGate(
  e6Type: "informational" | "advocacy_pressure" | "other",
  targetStatus: "draft" | "approved" | "sent",
  actorRole: "viewer" | "analyst" | "approver",
  approvedBy?: string | null,
): { allowed: boolean; reason?: string } {
  if (actorRole === "viewer") {
    return { allowed: false, reason: "Viewers cannot send or approve outreach emails" };
  }
  if (e6Type === "advocacy_pressure" && targetStatus !== "draft") {
    if (actorRole !== "approver" || !approvedBy || !approvedBy.trim()) {
      return { allowed: false, reason: "E6 gate: advocacy_pressure outreach requires approver ratification" };
    }
  }
  return { allowed: true };
}

export function normalizeZeroFormCapture(input: {
  interaction_class: "Engagement" | "Dialogue";
  commitment_text?: string | null;
  e6_interaction_type: "informational" | "advocacy_pressure" | "other";
}): {
  interaction_class: "Engagement" | "Dialogue";
  voice_eligible: boolean;
  commitments_created: string[];
} {
  if (input.interaction_class === "Dialogue") {
    return {
      interaction_class: "Dialogue",
      voice_eligible: false,
      commitments_created: [],
    };
  }
  const text = (input.commitment_text ?? "").trim();
  return {
    interaction_class: "Engagement",
    voice_eligible: true,
    commitments_created: text ? [text] : [],
  };
}

export const getMaxAllowedInfluence = getCoalitionRoleCap;

export function isInfluenceAllowedForRole(role: string, level: number): boolean {
  const cap = getCoalitionRoleCap(role);
  return Number.isInteger(level) && level >= 1 && level <= cap;
}

export function buildWarRoomHeader(issuer: Record<string, unknown>): Record<string, unknown> {
  const interactionClass = String(issuer.interactionClass ?? issuer.interaction_class ?? "Engagement");
  const voiceEligible = interactionClass.toLowerCase() !== "dialogue";
  const coalitionRole = String(issuer.coalitionRole ?? issuer.coalition_role ?? "N/A (Individual)");
  const maxAllowedInfluence = getCoalitionRoleCap(coalitionRole);
  return {
    companyUuid: issuer.companyUuid ?? issuer.company_uuid ?? "",
    issuerName: issuer.issuerName ?? issuer.issuer_name ?? "",
    interactionClass,
    voiceEligible,
    voiceEligibilityBadge: voiceEligible
      ? "VOICE Eligible (Formal Engagement)"
      : "VOICE Excluded (Routine Dialogue)",
    tier: issuer.tier ?? issuer.coverage_tier ?? "monitor",
    coalitionRole,
    maxAllowedInfluence,
  };
}

export function buildEscalationLadder(currentStep: number): Record<string, unknown> {
  const clamped = Math.max(1, Math.min(6, Math.round(Number.isFinite(currentStep) ? currentStep : 1)));
  const isWarning = clamped >= 3;
  return {
    currentStep: clamped,
    step: clamped,
    isWarning,
    warning: isWarning,
    chairVoteFlag: isWarning,
    tone: isWarning ? "amber" : "neutral",
    banner: isWarning ? `Warning: Escalation Step ${clamped} — Chair vote / formal escalation active` : null,
    steps: formatEscalationLadder(clamped),
  };
}

export function formatBarrierRating(
  rating: "H" | "M" | "L" | string,
  region?: string,
  pillar?: string,
): Record<string, unknown> {
  const cell = formatBarrierCell(rating, "high");
  return {
    rating: cell.rating,
    region: region ?? "EU",
    pillar: pillar ?? "Technology",
    label: cell.feasibilityLabel,
    feasibilityLabel: cell.feasibilityLabel,
    isLowFeasibility: cell.isLowFeasibility,
    tone: cell.tone,
  };
}

export function evaluateBarrierStaleness(
  cell: Record<string, unknown>,
  nowIso?: string,
): Record<string, unknown> {
  const formatted = formatBarrierCell(
    String(cell.rating ?? "M"),
    String(cell.confidence ?? "medium"),
    (cell.verifiedAt ?? cell.verified_at ?? null) as string | null,
    nowIso ?? new Date().toISOString(),
  );
  return {
    ...formatted,
    is_stale: formatted.isStale,
  };
}

const CANONICAL_PROGRAMMES = ["climate", "nature", "governance", "ai", "supply_chain", "norm_violations"] as const;

export function buildProgrammeChips(issuer: Record<string, unknown>): Record<string, unknown>[] {
  const active = new Set(
    Array.isArray(issuer.programmes ?? issuer.active_programmes)
      ? ((issuer.programmes ?? issuer.active_programmes) as string[])
      : [],
  );
  const gaps = (issuer.programmeGaps ?? issuer.programme_gaps ?? {}) as Record<string, number>;
  return CANONICAL_PROGRAMMES.map((pid) => {
    const isActive = active.has(pid);
    const gap = gaps[pid];
    return {
      programmeId: pid,
      programme_id: pid,
      id: pid,
      enrolled: isActive,
      status: isActive ? "Active" : typeof gap === "number" ? "Candidate" : "No Data",
      gapScore: typeof gap === "number" ? gap : null,
      sourceBadge: isActive ? "EXTRACTION" : "PROVIDER",
    };
  });
}
