/**
 * Pure-logic helpers for StewardIQ Workspace 7: Dual-Layer FIR VOICE Reporting (Features F30 & F31).
 * Enforces Rule R7 (Zero-Leakage L3+ masking, Routine Dialogue exclusion) and E8 Deterministic Style Gate.
 */

export type ReportingAudience = "external" | "internal_audit";

export type NarrativeFramework = "fir_voice" | "uksc" | "srd2" | "sfdr";

export const NARRATIVE_FRAMEWORKS: readonly NarrativeFramework[] = ["fir_voice", "uksc", "srd2", "sfdr"];

export type LayerBToggles = {
  engagement: boolean;
  voting: boolean;
  escalation: boolean;
  evidence_triad: boolean;
  peer_benchmark: boolean;
  anonymise: boolean;
};

export const DEFAULT_LAYER_B_TOGGLES: LayerBToggles = {
  engagement: true,
  voting: true,
  escalation: true,
  evidence_triad: true,
  peer_benchmark: false,
  anonymise: false,
};

export type LayerARow = {
  case_id: string;
  issuer_name: string;
  interaction_class: string;
  voice_eligible: boolean;
  coalition_role: string;
  max_allowed_influence_cap: number;
  objective_id: string;
  ambition_level: string | null;
  linked_votes_count: number;
  votes_against_mgmt: number;
  sec_npx_accessions: string | null;
  total_activities: number;
  advocacy_activities: number;
  influence_level?: number | null;
  proposed_influence_level?: number | null;
  reportable_influence_level: number | null;
  validation_status: string | null;
  reporting_gate_status: string;
  derived_voice_category: string;
  voice_derivation_formula: string;
  influence_rationale: string | null;
  triad_investor_outputs?: string | null;
  triad_company_acknowledgment?: string | null;
  triad_verifiable_outcomes?: string | null;
  external_confounders?: string | null;
};

export const HELD_RATIONALE_MASK = "Held pending four-eyes validation";
export const HELD_FORMULA_MASK = "voice_eligible=TRUE & L3+ held pending 4-Eyes -> NULL (MASKED)";

/**
 * Rule R7 External UI Zero-Leakage Guard:
 * Non-approvers OR external audience exports MUST NEVER render inline Four-Eyes approval buttons.
 */
export function canRenderInlineApproval(
  audience: ReportingAudience,
  role: "viewer" | "analyst" | "approver",
): boolean {
  return audience === "internal_audit" && role === "approver";
}

export function maskExternalVoiceRow(row: LayerARow): LayerARow {
  const level = row.proposed_influence_level ?? row.influence_level ?? row.reportable_influence_level;
  const isHeld = level != null && level >= 3 && row.validation_status !== "Approved";
  if (!isHeld) {
    return row;
  }
  return {
    ...row,
    reportable_influence_level: null,
    reporting_gate_status:
      row.validation_status === "Revision Requested" ? "REVISION REQUESTED" : "HELD - PENDING VALIDATION",
    derived_voice_category: "Pending Assessment",
    voice_derivation_formula: HELD_FORMULA_MASK,
    influence_rationale: HELD_RATIONALE_MASK,
  };
}

export function buildDerivationProof(row: LayerARow, audience: ReportingAudience = "external") {
  const safe = audience === "external" ? maskExternalVoiceRow(row) : row;
  return {
    block1_eligibility: {
      interaction_class: safe.interaction_class,
      voice_eligible: safe.voice_eligible,
      coalition_role: safe.coalition_role,
      max_allowed_influence_cap: safe.max_allowed_influence_cap,
    },
    block2_activity_and_votes: {
      total_activities: safe.total_activities,
      advocacy_activities: safe.advocacy_activities,
      linked_votes_count: safe.linked_votes_count,
      votes_against_mgmt: safe.votes_against_mgmt,
      sec_npx_accessions: safe.sec_npx_accessions,
    },
    block3_triad_and_gate: {
      reportable_influence_level: safe.reportable_influence_level,
      validation_status: safe.validation_status,
      reporting_gate_status: safe.reporting_gate_status,
      influence_rationale: safe.influence_rationale,
      external_confounders: safe.external_confounders ?? null,
    },
    block4_voice_derivation: {
      ambition_level: safe.ambition_level,
      derived_voice_category: safe.derived_voice_category,
      voice_derivation_formula: safe.voice_derivation_formula,
    },
  };
}

export type E8Flag = {
  category: "guarantee" | "unverified_causality" | "promotional" | "absolute_claim" | "legal_advice";
  phrase: string;
  message: string;
};

const E8_RULES: readonly { category: E8Flag["category"]; pattern: RegExp; message: string }[] = [
  {
    category: "guarantee",
    pattern: /\b(guaranteed|guarantee|risk-free|certain to achieve|will definitely)\b/gi,
    message: "Remove performance or outcome guarantee language",
  },
  {
    category: "unverified_causality",
    pattern: /\b(solely caused by us|directly forced the board|single-handedly achieved|we made the company)\b/gi,
    message: "FIR VOICE prohibits unverified sole-causality attribution",
  },
  {
    category: "promotional",
    pattern: /\b(world-leading|best-in-class|unmatched impact|revolutionary stewardship)\b/gi,
    message: "Remove promotional superlatives",
  },
  {
    category: "absolute_claim",
    pattern: /\b(100% aligned|zero emissions risk|completely eliminated|always outperforms)\b/gi,
    message: "Replace absolute claims with bounded, evidence-backed statements",
  },
  {
    category: "legal_advice",
    pattern: /\b(legally binding commitment|fiduciary breach proven|guaranteed regulatory compliance)\b/gi,
    message: "Avoid legal conclusions outside verified counsel review",
  },
];

export function runE8StyleCheck(text: string): { status: "clean" | "flagged"; flags: E8Flag[] } {
  const flags: E8Flag[] = [];
  for (const rule of E8_RULES) {
    const matches = text.match(rule.pattern);
    if (matches) {
      for (const m of matches) {
        flags.push({ category: rule.category, phrase: m, message: rule.message });
      }
    }
  }
  return { status: flags.length === 0 ? "clean" : "flagged", flags };
}

export const LAYER_A_EXTERNAL_52_COLS = [
  "case_id",
  "company_id",
  "issuer_name",
  "lei",
  "isin",
  "sector",
  "domicile",
  "coverage_tier",
  "selection_date",
  "selection_rule_ref",
  "interaction_class",
  "voice_eligible",
  "collaboration_mode",
  "coalition_name",
  "coalition_role",
  "max_allowed_influence_cap",
  "role_cap_check_pass",
  "current_escalation_step",
  "case_status",
  "objective_id",
  "library_code",
  "esg_pillar",
  "esg_theme",
  "ambition_level",
  "objective_description",
  "house_expectation",
  "current_performance",
  "milestone_progress_pct",
  "objective_status",
  "total_activities",
  "advocacy_activities",
  "last_activity_date",
  "linked_votes_count",
  "votes_against_mgmt",
  "sec_npx_accessions",
  "assessment_id",
  "assessment_date",
  "assessed_by",
  "triad_investor_outputs",
  "triad_company_acknowledgment",
  "triad_verifiable_outcomes",
  "external_confounders",
  "supporting_artifact_ref",
  "influence_rationale",
  "validation_required_l3_plus",
  "validation_status",
  "validator_name",
  "validation_date",
  "reportable_influence_level",
  "reporting_gate_status",
  "derived_voice_category",
  "voice_derivation_formula",
] as const;

export const LAYER_A_INTERNAL_53_COLS = [...LAYER_A_EXTERNAL_52_COLS, "proposed_influence_level"] as const;

export const LAYER_B_FRAMEWORKS = ["fir_voice", "case_study", "uksc_pdca", "client_brief"] as const;

export const LAYER_B_TOGGLES = [
  "include_engagement",
  "include_voting",
  "include_escalation",
  "include_evidence_triad",
  "include_peer_benchmark",
  "anonymise",
] as const;

export function deriveVoiceCategory(row: Record<string, unknown>): string {
  const eligible = row.voice_eligible !== false && String(row.interaction_class ?? "Engagement").toLowerCase() !== "dialogue";
  if (!eligible) return "N/A (Dialogue)";
  const rawLevel = row.reportable_influence_level ?? row.influence_level ?? row.proposed_influence_level;
  const level = typeof rawLevel === "number" && Number.isFinite(rawLevel) ? rawLevel : null;
  const valStatus = String(row.validation_status ?? "");
  if (level == null) return "Pending Assessment";
  if (level >= 3 && valStatus !== "Approved") return "Pending Assessment";
  const ambition = String(row.ambition_level ?? "Operational");
  if (level >= 4 && (ambition === "Strategic" || ambition === "Operational")) return "Transformation";
  if (level >= 3) return "Contributory";
  return "Signal";
}

export function projectLayerARow(
  row: Record<string, unknown>,
  audience: ReportingAudience = "external",
): Record<string, unknown> {
  const rawLevel = row.proposed_influence_level ?? row.influence_level ?? row.reportable_influence_level;
  const level = typeof rawLevel === "number" && Number.isFinite(rawLevel) ? rawLevel : null;
  const valStatus = String(row.validation_status ?? "");
  const isHeld = level != null && level >= 3 && valStatus !== "Approved";

  const copy: Record<string, unknown> = { ...row };
  if (audience === "external") {
    delete copy.proposed_influence_level;
    delete copy.influence_level;
  } else {
    copy.proposed_influence_level = level;
  }

  if (isHeld) {
    copy.reportable_influence_level = null;
    copy.reporting_gate_status =
      valStatus === "Revision Requested" ? "REVISION REQUESTED" : "HELD - PENDING VALIDATION";
    copy.derived_voice_category = "Pending Assessment";
    copy.voice_derivation_formula = HELD_FORMULA_MASK;
    if (audience === "external") {
      copy.influence_rationale = HELD_RATIONALE_MASK;
    }
  } else {
    copy.reportable_influence_level = level;
    copy.reporting_gate_status = row.reporting_gate_status ?? (level != null ? "REPORTABLE" : "UNSCORED");
    copy.derived_voice_category = row.derived_voice_category ?? deriveVoiceCategory(row);
  }
  return copy;
}

export const maskLayerARow = projectLayerARow;

export function filterLayerARows(
  rows: readonly Record<string, unknown>[],
  opts: Record<string, unknown> = {},
): Record<string, unknown>[] {
  const audience = (opts.audience === "internal_audit" ? "internal_audit" : "external") as ReportingAudience;
  const includeDialogues = Boolean(opts.includeDialogues);
  const mandateId = typeof opts.mandateId === "string" && opts.mandateId && opts.mandateId !== "house" ? opts.mandateId : null;
  return rows
    .filter((row) => {
      const isDialogue =
        row.voice_eligible === false || String(row.interaction_class ?? "").toLowerCase() === "dialogue";
      if (audience === "external" && isDialogue) return false;
      if (audience === "internal_audit" && !includeDialogues && isDialogue) return false;
      if (mandateId) {
        const mids = (row.mandate_ids ?? row.mandateIds) as string[] | undefined;
        if (Array.isArray(mids) && !mids.includes(mandateId)) return false;
      }
      return true;
    })
    .map((row) => projectLayerARow(row, audience));
}

function _csvEsc(v: unknown): string {
  const s = v == null ? "" : String(v);
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function exportLayerACsv(
  rows: readonly Record<string, unknown>[],
  audience: ReportingAudience = "external",
): string {
  const cols = audience === "internal_audit" ? LAYER_A_INTERNAL_53_COLS : LAYER_A_EXTERNAL_52_COLS;
  const safeRows = filterLayerARows(rows, { audience, includeDialogues: audience === "internal_audit" });
  const lines = [cols.join(",")];
  for (const r of safeRows) {
    lines.push(cols.map((c) => _csvEsc(r[c])).join(","));
  }
  return lines.join("\r\n");
}

export function computeVoiceKpis(rows: readonly Record<string, unknown>[]): Record<string, unknown> {
  let reportableSum = 0;
  let reportableCount = 0;
  let heldL3PlusCount = 0;
  let excludedDialoguesCount = 0;
  let transformationCount = 0;

  for (const row of rows) {
    const isDialogue =
      row.voice_eligible === false || String(row.interaction_class ?? "").toLowerCase() === "dialogue";
    if (isDialogue) {
      excludedDialoguesCount += 1;
      continue;
    }
    const rep = row.reportable_influence_level;
    const prop = row.proposed_influence_level ?? row.influence_level;
    const valStatus = String(row.validation_status ?? "");
    const isHeld =
      (typeof prop === "number" && prop >= 3 && valStatus !== "Approved") ||
      (rep == null && (valStatus === "Pending Review" || valStatus === "Revision Requested"));
    if (isHeld) {
      heldL3PlusCount += 1;
      continue;
    }
    if (typeof rep === "number" && Number.isFinite(rep)) {
      reportableSum += rep;
      reportableCount += 1;
      if (String(row.derived_voice_category ?? "") === "Transformation") {
        transformationCount += 1;
      }
    }
  }

  const mean = reportableCount > 0 ? Math.round((reportableSum / reportableCount) * 100) / 100 : 0;
  return {
    meanReportableScore: mean,
    mean_reportable_score: mean,
    reportableCount,
    heldL3PlusCount,
    held_l3_plus_count: heldL3PlusCount,
    excludedDialoguesCount,
    excluded_dialogues_count: excludedDialoguesCount,
    transformationCount,
  };
}

export function canShowInlineApprove(opts: {
  role: string;
  audience: ReportingAudience;
  validationStatus: string;
}): boolean {
  return (
    opts.role === "approver" &&
    opts.audience === "internal_audit" &&
    opts.validationStatus === "Pending Review"
  );
}

export function canRatifyLayerB(
  flagsOrStatus: readonly unknown[] | "clean" | "flagged" | "cleared" | "not_applicable",
  role: string,
): boolean | { allowed: boolean; reason?: string } {
  if (Array.isArray(flagsOrStatus)) {
    return role === "approver" && flagsOrStatus.length === 0;
  }
  if (role !== "approver") {
    return { allowed: false, reason: "Approver role is required to ratify Layer B narratives" };
  }
  if (flagsOrStatus === "flagged") {
    return { allowed: false, reason: "E8 Style Gate blocks ratification while flagged phrases remain" };
  }
  return { allowed: true };
}

export function anonymiseBrief(
  text: string,
  issuer: { issuerName?: string; name?: string; ticker?: string; lei?: string; isin?: string },
  alias = "Issuer A",
): string {
  let out = text;
  const tokens = [issuer.issuerName, issuer.name, issuer.ticker, issuer.lei, issuer.isin]
    .filter((t): t is string => Boolean(t && t.trim()))
    .sort((a, b) => b.length - a.length);
  for (const token of tokens) {
    const escaped = token.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    out = out.replace(new RegExp(escaped, "gi"), alias);
  }
  return out;
}

export function anonymiseNarrative(
  text: string,
  entities: { name?: string; issuerName?: string; ticker?: string; lei?: string; isin?: string }[],
): string {
  let out = text;
  entities.forEach((ent, idx) => {
    const label = `Issuer ${String.fromCharCode(65 + (idx % 26))}`;
    out = anonymiseBrief(out, ent, label);
  });
  return out;
}

export function renderLayerBMarkdown(opts: Record<string, unknown>): string {
  const framework = String(opts.framework ?? "fir_voice");
  const audience = (opts.audience === "internal_audit" ? "internal_audit" : "external") as ReportingAudience;
  const issuer = (opts.issuer ?? {}) as Record<string, unknown>;
  const name = String(issuer.issuerName ?? issuer.issuer_name ?? "Portfolio Issuer");
  const rawEur = Number(opts.exposureEur ?? issuer.aggregatedEur ?? issuer.aggregated_eur ?? 0) || 0;
  const eurM = (rawEur / 1_000_000).toFixed(1);
  const voiceRow = opts.voiceRow as Record<string, unknown> | undefined;

  const lines = [
    `# Stewardship Report (${framework.toUpperCase()}) — ${name}`,
    `Exposure: EUR ${eurM}M (€${eurM}M)`,
  ];

  if (voiceRow) {
    const projected = projectLayerARow(voiceRow, audience);
    const gate = String(projected.reporting_gate_status ?? "");
    const score = projected.reportable_influence_level;
    const category = String(projected.derived_voice_category ?? deriveVoiceCategory(projected));
    if (score == null && audience === "external") {
      lines.push(`VOICE Influence Status: MASKED (HELD) — ${gate}`);
      lines.push(`Rationale: ${String(projected.influence_rationale ?? HELD_RATIONALE_MASK)}`);
    } else {
      lines.push(`VOICE Influence Level: L${String(score ?? "N/A")} — ${category} (${gate})`);
    }
    if (opts.includeVoting !== false && projected.sec_npx_accessions) {
      lines.push(`Linked Proxy Votes (SEC N-PX): ${String(projected.sec_npx_accessions)}`);
    }
  }
  return lines.join("\n\n");
}
