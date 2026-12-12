/** Transition Intel workbench (spec transition-intel-workbench + transition-pipeline-v2 Slice 4):
 * API calls, types and pure helpers for Plan Analysis, canonical company screen, 4-pillar Policies & Pathways,
 * Plan Indicators, Scorecard + Engine ScoringConfig, and Argus bridge trigger. */
import { typedApi, unwrap } from "../api/typedClient";
import { api } from "../api/client";

export const PROJECT = "climate_transition";
export type Rating = "H" | "M" | "L";
export type OverlayStatus = "bundled" | "proposed" | "ratified";
export type PillarKey = "regulation" | "technology" | "demand" | "economics";
export const PILLARS: readonly PillarKey[] = ["regulation", "technology", "demand", "economics"] as const;
export const PILLAR_LABEL: Record<PillarKey, string> = {
  regulation: "Regulation",
  technology: "Technology",
  demand: "Demand",
  economics: "Economics",
};
export const REGIONS = ["European Union", "United States", "China"] as const;
type Region = (typeof REGIONS)[number];
export const REGION_SHORT: Record<string, string> = { "European Union": "EU", "United States": "US", China: "CN" };

/** Six company-page tabs: `overview` is default when `?tab=` is omitted; all 5 existing keys/labels stay verbatim (AC-28). */
export const COMPANY_TABS = [
  ["overview", "Overview & Scoring"],
  ["walk-talk", "Walk / Talk"],
  ["capex", "Capex & Pathway"],
  ["redlines", "Redlines, Flags & Barriers"],
  ["actions", "Actions × Tech Barriers"],
  ["coverage", "Coverage & Extraction"],
] as const;
export type CompanyTab = (typeof COMPANY_TABS)[number][0];
export const companyTab = (v: string | null): CompanyTab =>
  COMPANY_TABS.some(([k]) => k === v) ? (v as CompanyTab) : "overview";
export const companyHref = (ref: string, tab?: CompanyTab, from?: string) => {
  const qs = new URLSearchParams();
  if (tab) qs.set("tab", tab);
  if (from) qs.set("from", from);
  const tail = qs.toString();
  return `#/transition/company/${encodeURIComponent(ref)}${tail ? `?${tail}` : ""}`;
};

/** D20: the label a person reads for an overlay's status. */
export function statusLabel(status: OverlayStatus, hasBundled = true): string {
  if (status === "proposed") return "✎ Proposed";
  if (status === "ratified") return hasBundled ? "Ratified" : "Custom";
  return "Bundled";
}

type Proposal = Record<string, unknown> & { origin?: string; by?: string; at?: string; approved_sources?: unknown[] };

export interface MatrixCell {
  code: string;
  region: Region;
  rating: Rating;
  confidence?: string;
  evidence?: string;
  rationale?: string | null;
  source?: string;
  status: OverlayStatus;
  proposed: (Proposal & { rating?: Rating; confidence?: string; evidence?: string; rationale?: string }) | null;
}
export interface Criterion {
  code: string;
  sector: string;
  category: string;
  criterion: string;
  status: OverlayStatus;
}
export interface Matrix {
  regions: Region[];
  criteria: Criterion[];
  cells: Record<string, Partial<Record<Region, MatrixCell>>>;
}
export interface HistoryEntry {
  origin: "bundled" | "agent_draft" | "analyst_assessment" | "ratified";
  previous_value: Record<string, unknown> | null;
  value: Record<string, unknown> | null;
  rationale: string | null;
  by: string | null;
  at: string;
  approved_sources: unknown[];
}
export interface Pathway {
  sector: string;
  low_carbon_capex_pct: number;
  rd_tests: { id: string; label: string; value: number; unit?: string }[];
  redlines: { id: string; label: string; fact: string }[];
  delivery_kpis: { id: string; label: string; field_id: string; points: { value: number; year: number | null }[] }[];
  scenario_prices: { group: string; prices: Record<string, number> }[];
  status: OverlayStatus;
  proposed: (Proposal & { low_carbon_capex_pct?: number }) | null;
}

export interface OverallScoreSummary {
  raw_score: number;
  flag_penalty: number;
  post_penalty_score: number;
  barrier_cap: number | null;
  final_score: number;
  capped_by_barriers: boolean;
  barrier_cap_reason: string;
  letter_rating: string;
  stewardiq_grade: string;
  maturity_tier: "Basic" | "Intermediate" | "Advanced";
  feasibility_score: number | null;
  feasibility_tier: "High" | "Moderate" | "Low" | "Unmapped";
  binding_pillar: PillarKey | null;
  conclusion_label: string;
  conclusion_summary: string;
  recommended_actions: string[];
  provisional: boolean;
  scoring_mode?: "plan_credibility" | "walk_talk_fallback";
  critical_count?: number;
  warning_count?: number;
  l_barrier_count?: number;
  m_barrier_count?: number;
  h_barrier_count?: number;
  low_barrier_exposure_pct?: number;
}

export interface ComponentScore {
  dimension: string;
  score: number;
  max_score: number;
  rationale: string;
}

export interface PlanFinding {
  rule_id: string;
  severity: "INFO" | "WARNING" | "CRITICAL";
  dimension: string;
  message: string;
}

export interface LeverBarrierLink {
  indicator_code: string;
  indicator_name: string;
  pillar: PillarKey;
  region: string;
  rating: string;
  confidence: string;
  is_stale: boolean;
  summary: string;
}

export interface LeverAssessment {
  lever_id: string;
  lever_name: string;
  action_type: string;
  status: string;
  expected_impact: number | null;
  impact_share_pct: number;
  regions_evaluated: string[];
  pillar_scores: Partial<Record<PillarKey, number | null>>;
  pillar_ratings: Partial<Record<PillarKey, string>>;
  binding_pillar: PillarKey | null;
  barrier_environment_score: number | null;
  readiness_multiplier: number;
  effective_feasibility_score: number | null;
  feasibility_band: string;
  matched_barriers: LeverBarrierLink[];
  notes: string[];
}

export interface AssumptionRealityGap {
  dependency_id: string;
  pillar: PillarKey;
  region: string;
  metric_key: string;
  assumed_value: number;
  assumed_unit: string | null;
  verified_value: number | null;
  verified_unit: string | null;
  indicator_code: string | null;
  gap_value: number | null;
  assessment: "aligned" | "optimistic_gap" | "conservative" | "unverified";
  explanation: string;
}

export interface MathAuditFinding {
  rule_id: string;
  severity: "PASS" | "WARN" | "CRITICAL" | "INFO";
  message: string;
  ratio?: number | null;
}

export interface LastApplied {
  project_id: string;
  issuer_ref: string;
  run_id: string | null;
  include_unreviewed: boolean;
  applied_at: string;
  applied_by: string;
  overall_score: OverallScoreSummary;
}

export interface CompanyRow {
  issuer_ref: string;
  company: string;
  sector: string | null;
  region: Region | null;
  walk_talk: { walk_pct: number | null; talk_pct: number | null };
  capex: { actual_pct: number | null; benchmark_pct: number | null; gap_pp: number | null; benchmark_status: OverlayStatus | null };
  redlines: { breached: number; flags: number; barrier_rating: Rating | null };
  abatement_on_l_or_m_tech_pct: number | null;
  coverage: { pct: number; presets: Record<string, { pct: number; missing: string[] }> };
  final_score?: number | null;
  barrier_cap?: number | null;
  letter_rating?: string | null;
  conclusion_label?: string | null;
}
export interface Analysis {
  tiles: { in_scope: number; avg_walk_pct: number | null; avg_talk_pct: number | null; redline_breaches: number; avg_coverage_pct: number | null };
  sectors: string[];
  companies: CompanyRow[];
}
export interface Lever {
  barriers?: Record<"tech" | "regulatory" | "demand", { criterion_code: string; rating: Rating | null } | null>;
  funding_ratio?: number | null;
  name: string | null;
  status: string | null;
  region: Region | null;
  promised_abatement_share: number | null;
  capex_allocated: number | null;
  capex_needed: number | null;
  matched_criterion: string | null;
  tech_rating: Rating | null;
  verdict: "credible" | "tech_barrier_dependent" | "unfunded_delayed" | "no_barrier_match";
}
export interface CompanyDetail extends CompanyRow {
  walk_talk_indicators: { id: string; identifier: string | null; category: string; classification: "walk" | "talk"; question: string; guideline: string; answer: unknown }[];
  capex_detail: {
    ry_pct: number | null;
    ry1_pct: number | null;
    benchmark: { low_carbon_capex_pct: number | null; status: OverlayStatus | null; proposed: Proposal | null };
    rd_tests: { id: string; label: string; value: number; company_value: unknown }[];
    delivery_kpis: { id: string; label: string; field_id: string; points: { value: number; year: number | null }[]; company_value: unknown }[];
  };
  redline_checks: { id: string; label: string; fact: string; status: "PASS" | "BREACHED" | "NO_DATA" }[];
  internal_carbon_price: number | null;
  scenario_prices: { group: string; prices: Record<string, number> }[];
  barrier_exposure: { code: string; criterion: string; category: string; regions: Partial<Record<Region, { rating: Rating; status: OverlayStatus; proposed_rating: Rating | null }>> }[];
  levers: Lever[];
  companies: { issuer_ref: string; company: string }[];
  overall_score?: OverallScoreSummary;
  component_scores?: ComponentScore[];
  plan_findings?: PlanFinding[];
  pillar_feasibility?: Partial<Record<PillarKey, number | null>>;
  pillar_ratings?: Partial<Record<PillarKey, string>>;
  lever_assessments?: LeverAssessment[];
  assumption_gaps?: AssumptionRealityGap[];
  math_audit_findings?: MathAuditFinding[];
  last_applied?: LastApplied | null;
}

export interface FourPillarIndicator {
  code: string;
  sector: string;
  pillar: PillarKey;
  name: string;
  question: string;
  metric_description: string;
  unit: string | null;
  regions: string[];
  action_types: string[];
  rubric_summary: Record<string, string>;
}

export interface FourPillarAuditEntry {
  action: string;
  rating?: string;
  rationale?: string;
  by: string;
  at: string;
}

export interface FourPillarCell {
  indicator_code: string;
  indicator_name: string;
  sector: string;
  pillar: PillarKey;
  region: string;
  rating: string;
  confidence: string;
  verified_at: string | null;
  age_days: number | null;
  is_stale: boolean;
  status: OverlayStatus;
  proposed_rating: Rating | null;
  proposed_rationale: string | null;
  proposed_by: string | null;
  ratified_by: string | null;
  ratified_at: string | null;
  audit_count: number;
  audit?: FourPillarAuditEntry[];
}

export interface FourPillarMatrix {
  project_id: string;
  topic_id: string;
  regions: string[];
  pillars: PillarKey[];
  indicators: FourPillarIndicator[];
  cells: FourPillarCell[];
}

export interface BarrierOverlayCapConfig {
  enabled: boolean;
  severe_cap: number;
  moderate_cap: number;
  low_cap: number;
  severe_l_count_threshold: number;
  moderate_l_count_threshold: number;
  severe_low_exposure_pct: number;
}

export interface ScoringConfig {
  weights: {
    ambition: number;
    levers: number;
    resources: number;
    governance: number;
    delivery: number;
    [k: string]: number;
  };
  thresholds: Record<string, unknown>;
  feasibility: Record<string, unknown>;
  critical_flag_penalty: number;
  warning_flag_penalty: number;
  max_flag_penalty: number;
  barrier_overlay_cap: BarrierOverlayCapConfig;
}

export interface ScoringConfigResponse {
  project_id: string;
  topic_id: string;
  is_custom: boolean;
  updated_by: string | null;
  updated_at: string | null;
  config: ScoringConfig;
}

export interface ScoringPreviewCompany {
  issuer_ref: string;
  company: string;
  sector: string | null;
  raw_score: number;
  flag_penalty: number;
  post_penalty_score: number;
  barrier_cap: number | null;
  final_score: number;
  capped_by_barriers: boolean;
  letter_rating: string;
  stewardiq_grade: string;
  conclusion_label: string;
}

export interface ScoringPreviewResponse {
  project_id: string;
  config: ScoringConfig;
  companies: ScoringPreviewCompany[];
}

export interface ApplyTransitionBridgeResponse {
  issuer_ref: string;
  overall_score: OverallScoreSummary;
  canonical_href: string;
}

export type IndicatorCategory = "target" | "governance" | "strategy" | "tracking";
export type DataType = "boolean" | "percentage" | "number" | "currency_amount" | "enum";
/** A rule of `arp/schemas/rules.py`; the editor writes `requires` rules, the others are shown as stored. */
export type IndicatorRule = { kind: "requires"; field: string; equals: string | number | boolean } | ({ kind: "threshold" | "series" } & Record<string, unknown>);
export interface IndicatorFields {
  category: IndicatorCategory | null;
  classification: "walk" | "talk" | null;
  data_type: DataType;
  question: string;
  guideline: string;
  rules: IndicatorRule[];
}
export interface Indicator extends IndicatorFields {
  id: string;
  identifier: string | null;
  status: OverlayStatus;
  has_bundled: boolean;
  proposed: (Proposal & Partial<IndicatorFields>) | null;
}

/** A filed document an Argus fact cites (Section B), opened through `/api/documents/.../raw`. */
export interface FactEvidence {
  quote: string | null;
  page: number | null;
  doc_id: string;
  title: string;
  doc_type: string;
  company_id: string;
  filename: string | null;
  source_url: string | null;
}
export type ReviewStatus = "approved" | "auto_accepted" | "edited" | "pending_review" | "analyst_assessment" | "missing";
export interface EvidenceAudit {
  issuer_ref: string;
  company: string;
  sector: string | null;
  region: Region | null;
  levers: Lever[];
  abatement_on_l_or_m_tech_pct: number | null;
  indicators: {
    id: string;
    identifier: string | null;
    category: IndicatorCategory | null;
    classification: "walk" | "talk" | null;
    value: unknown;
    review_status: ReviewStatus;
    rule_check: "pass" | "fail" | null;
    evidence: FactEvidence | null;
  }[];
}
/** Spec Screen 4's Review & Grounding labels. */
export const REVIEW_LABEL: Record<ReviewStatus, string> = {
  approved: "Approved",
  edited: "Approved",
  auto_accepted: "Auto-accepted",
  pending_review: "✎ Review Queue",
  analyst_assessment: "Analyst input",
  missing: "Missing",
};

/** The viewer citation for an Argus fact's evidence, or null when the document cannot be opened. */
export function factCitation(e: FactEvidence | null): Citation | null {
  if (!e || !e.page) return null;
  const url = e.filename ? api.documentRawUrl(e.company_id, e.doc_type, e.filename) : e.source_url;
  return url ? { doc_id: e.doc_id, title: e.title, page: e.page, quote: e.quote ?? "", url } : null;
}

const pid = { project_id: PROJECT };
const cellPath = (code: string, region: string) => ({ ...pid, code, region });

export const workbench = {
  analysis: () => typedApi.GET("/api/transition-projects/{project_id}/analysis", { params: { path: pid } }).then((r) => unwrap(r) as unknown as Analysis),
  company: (ref: string) =>
    typedApi.GET("/api/transition-projects/{project_id}/companies/{ref}/detail", { params: { path: { ...pid, ref } } }).then((r) => unwrap(r) as unknown as CompanyDetail),
  applyAssessment: (ref: string, body: { run_id?: string | null; include_unreviewed?: boolean } = {}) =>
    typedApi.POST("/api/transition-projects/{project_id}/companies/{ref}/apply-assessment", { params: { path: { ...pid, ref } }, body: body as never })
      .then((r) => unwrap(r) as unknown as CompanyDetail),
  applyTransitionFromArgus: (flowId: string, companyRef: string, body: { project_id?: string; include_unreviewed?: boolean } = {}) =>
    typedApi.POST("/api/argus/flows/{flow_id}/companies/{company_ref}/apply-transition-assessment", {
      params: { path: { flow_id: flowId, company_ref: companyRef } },
      body: { project_id: PROJECT, ...body } as never,
    }).then((r) => unwrap(r) as unknown as ApplyTransitionBridgeResponse),
  matrix: () => typedApi.GET("/api/transition-projects/{project_id}/barriers/matrix", { params: { path: pid } }).then((r) => unwrap(r) as unknown as Matrix),
  fourPillarMatrix: () =>
    typedApi.GET("/api/transition-projects/{project_id}/barriers/four-pillar-matrix", { params: { path: pid } })
      .then((r) => unwrap(r) as unknown as FourPillarMatrix),
  proposeFourPillarCell: (code: string, region: string, body: { proposed_rating: Rating; rationale: string }) =>
    typedApi.POST("/api/transition-projects/{project_id}/barriers/{code}/{region}/propose", { params: { path: cellPath(code, region) }, body: body as never })
      .then((r) => unwrap(r) as unknown as FourPillarCell),
  ratifyFourPillarCell: (code: string, region: string, accept = true) =>
    typedApi.POST("/api/transition-projects/{project_id}/barriers/{code}/{region}/ratify", { params: { path: cellPath(code, region) }, body: { accept } as never })
      .then((r) => unwrap(r) as unknown as FourPillarCell),
  scoringConfig: () =>
    typedApi.GET("/api/transition-projects/{project_id}/scoring-config", { params: { path: pid } })
      .then((r) => unwrap(r) as unknown as ScoringConfigResponse),
  saveScoringConfig: (config: ScoringConfig) =>
    typedApi.PUT("/api/transition-projects/{project_id}/scoring-config", { params: { path: pid }, body: { config } as never })
      .then((r) => unwrap(r) as unknown as ScoringConfigResponse),
  previewScoringConfig: (config: ScoringConfig) =>
    typedApi.POST("/api/transition-projects/{project_id}/scoring-config/preview", { params: { path: pid }, body: { config } as never })
      .then((r) => unwrap(r) as unknown as ScoringPreviewResponse),
  resetScoringConfig: () =>
    typedApi.POST("/api/transition-projects/{project_id}/scoring-config/reset", { params: { path: pid } })
      .then((r) => unwrap(r) as unknown as ScoringConfigResponse),
  proposeCell: (code: string, region: string, body: { rating: Rating; confidence?: string | null; evidence?: string | null; rationale?: string | null }) =>
    typedApi.PUT("/api/transition-projects/{project_id}/barriers/cells/{code}/{region}", { params: { path: cellPath(code, region) }, body: body as never })
      .then((r) => unwrap(r) as unknown as MatrixCell),
  ratifyCell: (code: string, region: string) =>
    typedApi.POST("/api/transition-projects/{project_id}/barriers/cells/{code}/{region}/ratify", { params: { path: cellPath(code, region) } })
      .then((r) => unwrap(r) as unknown as MatrixCell),
  cellHistory: (code: string, region: string) =>
    typedApi.GET("/api/transition-projects/{project_id}/barriers/cells/{code}/{region}/history", { params: { path: cellPath(code, region) } })
      .then((r) => unwrap(r) as unknown as HistoryEntry[]),
  pathways: () => typedApi.GET("/api/transition-projects/{project_id}/pathways", { params: { path: pid } }).then((r) => unwrap(r) as unknown as Pathway[]),
  proposePathway: (sector: string, body: { low_carbon_capex_pct?: number | null }) =>
    typedApi.PUT("/api/transition-projects/{project_id}/pathways/{sector}", { params: { path: { ...pid, sector } }, body: body as never })
      .then((r) => unwrap(r) as unknown as Pathway),
  ratifyPathway: (sector: string) =>
    typedApi.POST("/api/transition-projects/{project_id}/pathways/{sector}/ratify", { params: { path: { ...pid, sector } } })
      .then((r) => unwrap(r) as unknown as Pathway),
  indicators: () => typedApi.GET("/api/transition-projects/{project_id}/indicators", { params: { path: pid } }).then((r) => unwrap(r) as unknown as Indicator[]),
  addIndicator: (body: Partial<IndicatorFields> & { id: string }) =>
    typedApi.POST("/api/transition-projects/{project_id}/indicators", { params: { path: pid }, body: body as never })
      .then((r) => unwrap(r) as unknown as Indicator),
  proposeIndicator: (id: string, body: Partial<IndicatorFields>) =>
    typedApi.PUT("/api/transition-projects/{project_id}/indicators/{indicator_id}", { params: { path: { ...pid, indicator_id: id } }, body: body as never })
      .then((r) => unwrap(r) as unknown as Indicator),
  ratifyIndicator: (id: string) =>
    typedApi.POST("/api/transition-projects/{project_id}/indicators/{indicator_id}/ratify", { params: { path: { ...pid, indicator_id: id } } })
      .then((r) => unwrap(r) as unknown as Indicator),
  evidenceAudit: (ref: string) =>
    typedApi.GET("/api/transition-projects/{project_id}/companies/{ref}/evidence-audit", { params: { path: { ...pid, ref } } })
      .then((r) => unwrap(r) as unknown as EvidenceAudit),
  research: api.transitionResearch,
};

/** A cited passage the side viewer can open: a research document, the page and the quoted text. */
export interface Citation {
  doc_id: string;
  title: string;
  page: number;
  quote: string;
  /** A filed document's own URL; without it the research document stream is opened. */
  url?: string;
}

/** The citations a proposal carries in `approved_sources` (D4): entries naming a document and a page. */
export function citationsOf(sources: unknown[] | undefined): Citation[] {
  const out: Citation[] = [];
  for (const s of sources ?? []) {
    if (!s || typeof s !== "object") continue;
    const o = s as Record<string, unknown>;
    const doc = (o.doc_id ?? o.source_id) as unknown;
    const page = Number(o.page);
    if (typeof doc !== "string" || !Number.isInteger(page) || page < 1) continue;
    const quote = typeof o.quote === "string" ? o.quote : "";
    if (out.some((c) => c.doc_id === doc && c.page === page && c.quote === quote)) continue;
    out.push({ doc_id: doc, title: typeof o.title === "string" ? o.title : doc, page, quote });
  }
  return out;
}

/** The URL the side viewer streams, opened on the cited page; Chromium's PDF viewer also searches the quote. */
export function documentUrl(c: Citation): string {
  const words = c.quote.trim().split(/\s+/).slice(0, 8).join(" ");
  return `${c.url ?? api.transitionDocumentUrl(PROJECT, c.doc_id)}#page=${c.page}${words ? `&search=${encodeURIComponent(words)}` : ""}`;
}

/** A segmented 8px bar's lit segments for a percentage: ten segments, rounded. */
export const segments = (pct: number | null | undefined): number => (pct == null ? 0 : Math.max(0, Math.min(10, Math.round(pct / 10))));

export const VERDICT_LABEL: Record<Lever["verdict"], string> = {
  credible: "Credible",
  tech_barrier_dependent: "Tech-barrier dependent",
  unfunded_delayed: "Unfunded / delayed",
  no_barrier_match: "No barrier match",
};

export const PRESET_LABEL: Record<string, string> = {
  transition_plan_indicators: "64-Ind",
  sch_transition_capex: "Capex",
  sch_transition_plan_actions: "Actions",
  sch_transition_delivery_kpis: "KPIs",
};

export const fmtPct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 10) / 10}%`);
export const fmtScore = (v: number | null | undefined) => (v == null ? "—" : (Math.round(v * 10) / 10).toFixed(1));
