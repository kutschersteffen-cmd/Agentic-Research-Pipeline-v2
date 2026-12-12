const API_BASE = import.meta.env.VITE_API_BASE ?? "";

export type ActorKey = "analyst" | "pm" | "head" | "compliance";

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  actor: ActorKey = "analyst"
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-StewardOS-Actor": actor,
      ...(options.headers ?? {}),
    },
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body}`);
  }
  return res.json() as Promise<T>;
}

export interface IssuerSummary {
  id: string;
  name: string;
  ticker: string;
  cik: string | null;
  lei?: string | null;
  corporate_group?: string;
  sector: string;
  industry: string;
  portfolio_ids?: string[];
  has_active_engagement?: boolean;
  has_upcoming_agm?: boolean;
  consolidated_aum_usd: number;
}

export interface PortfolioSummary {
  query_id: string;
  issuer_count: number;
  total_aum_usd: number;
  equity_aum_usd: number;
  credit_aum_usd: number;
  engaged_aum_usd: number;
  pct_aum_engaged: number;
  portfolio_waci_tco2e_per_musd: number;
}

export interface TargetCompany {
  issuer_id: string;
  issuer_name: string;
  ticker: string;
  sector: string;
  consolidated_aum_usd: number;
  priority_score: number;
  recommended_tier: string;
  drivers: string[];
  has_active_engagement: boolean;
}

export interface StagedActionItem {
  id: string;
  action_type: string;
  issuer_id: string | null;
  audience_scope: string;
  status: string;
  proposed_by: string;
  payload: Record<string, unknown>;
  cited_chunk_ids: string[];
  verification_notes: string[];
  reviewed_by: string | null;
}

export interface ProxyResolutionItem {
  resolution_id: string;
  ballot_number: string;
  title: string;
  category: string;
  proponent: string;
  management_rec: string;
  is_contentious: boolean;
  mapped_policy_rules?: Array<{ rule_id: string; rule_name: string; threshold: string }>;
  split_voting?: {
    is_split: boolean;
    is_significant_srd2: boolean;
    srd2_markers: string[];
    for_pct: number;
    against_pct: number;
    refer_pct: number;
    mandate_allocations: Array<{
      mandate_id: string;
      mandate_name: string;
      policy_name: string;
      aum_share_pct: number;
      direction: string;
      triggered_rules: string[];
    }>;
  } | null;
  recommendation: {
    recommendation_id: string;
    policy_direction: string;
    final_direction: string;
    status: string;
    triggered_rule_ids: string[];
    rationale: string;
    cited_chunk_ids?: string[];
    approved_by: string | null;
  } | null;
}

export interface GovernanceFactItem {
  id: string;
  resolution_id: string | null;
  fact_code: string;
  fact_label: string;
  value_numeric: number | null;
  value_text: string | null;
  value_bool: boolean | null;
  source_chunk_id: string | null;
  verbatim_quote: string;
}

export interface ProxyMeetingItem {
  meeting_id: string;
  issuer_id: string;
  issuer_name: string;
  ticker: string;
  meeting_type: string;
  meeting_date: string;
  fiscal_year: number;
  status: string;
  source_filing?: {
    id: string;
    form_type: string;
    accession_number: string;
    filing_date: string;
    title: string;
    source_url: string;
  } | null;
  governance_facts: GovernanceFactItem[];
  resolutions: ProxyResolutionItem[];
}

export interface PeerBenchmarkMetric {
  kpi_code: string;
  label: string;
  unit: string;
  issuer_value: number;
  peer_median: number;
  delta_vs_median: number;
  percentile_rank: number;
  status: "LEADING" | "LAGGING";
  peer_count: number;
}

export interface PeerBenchmarkResponse {
  issuer_id: string;
  issuer_name: string;
  ticker: string;
  peer_group: string;
  peer_tickers: string[];
  metrics: PeerBenchmarkMetric[];
}

export interface PolicySimulationResponse {
  resolution_id: string;
  ballot_number: string;
  title: string;
  simulated_direction: string;
  triggered_rule_ids: string[];
  explanation: string;
  engine_used: string;
}

export interface KPIPoint {
  kpi_code: string;
  kpi_label: string;
  unit: string;
  value: number;
  peer_median: number | null;
  period_end: string;
  source_filing_ref: string;
}

export interface EngagementInteractionItem {
  id: string;
  interaction_type: string;
  interaction_date: string;
  counterparties: string;
  summary: string;
  recorded_by: string;
}

export interface EngagementCommitmentItem {
  id: string;
  description: string;
  company_owner: string;
  due_date: string;
  status: string;
  linked_kpi_code: string | null;
  target_value: number | null;
  latest_kpi_value: number | null;
}

export interface EngagementItem {
  engagement_id: string;
  issuer_id: string;
  issuer_name: string;
  ticker: string;
  sector: string;
  theme: string;
  thematic_program: string;
  selection_rationale: string;
  objective: string;
  stage: string;
  allowed_next_stages: string[];
  lead_analyst: string;
  priority_tier: string;
  opened_date: string;
  last_activity_date: string;
  next_scheduled_date: string | null;
  next_scheduled_agenda: string | null;
  escalation_triggered: boolean;
  kpi_series: Record<string, KPIPoint[]>;
  historical_votes: Array<{
    fiscal_year: number;
    meeting_date: string;
    meeting_status: string;
    ballot_number: string;
    title: string;
    category: string;
    proponent: string;
    management_rec: string;
    final_direction: string;
    status: string;
    triggered_rules: string[];
  }>;
  interactions: EngagementInteractionItem[];
  commitments: EngagementCommitmentItem[];
}
