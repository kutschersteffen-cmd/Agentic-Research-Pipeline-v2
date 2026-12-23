import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { leaves } from "./guidelines";
import { ruleName } from "./reviews";
import { voteKeys, type Guidelines } from "./votes";

// Policies and their backtest (spec proxy-desk, slice 4): the calls, and the limits of a policy as rows in words.

export type VotingPolicy = S["VotingPolicy"];
export type PolicyComparison = S["PolicyComparison"];
export type ComparisonIn = S["ComparisonIn"];
export type OwnPolicyIn = S["OwnPolicyIn"];
export type Limits = Record<string, Record<string, number>>;

export const policyKeys = {
  list: [...voteKeys.policy, "own"] as const,
  content: (version: number) => [...voteKeys.policy, "version", version] as const,
  tests: (version: number) => [...voteKeys.policy, "tests", version] as const,
  comparison: ["stewardiq", "vote", "desk", "comparison"] as const,
};

const V = "/api/stewardship/voting";

export const policiesApi = {
  list: () => typedApi.GET(`${V}/policies`).then((r) => unwrap(r).policies),
  save: (body: OwnPolicyIn) => typedApi.POST(`${V}/policies`, { body }).then((r) => unwrap(r).version),
  release: (version: number) => typedApi.POST(`${V}/policies/{version}/release`, { params: { path: { version } } }).then((r) => unwrap(r)),
  draft: (item_id: string) => typedApi.POST(`${V}/corrections/{item_id}/draft`, { params: { path: { item_id } } }).then((r) => unwrap(r)),
  compare: (body: ComparisonIn) => typedApi.POST(`${V}/comparisons`, { body }).then((r) => unwrap(r)),
  latest: () => typedApi.GET(`${V}/comparisons`, { params: { query: { latest: true } } }).then((r) => unwrap(r).comparisons[0] ?? null),
  loadProvider: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return typedApi.POST(`${V}/provider-file`, { body: { file: "" }, bodySerializer: () => form }).then((r) => unwrap(r).message);
  },
};

export const HOUSE = "House policy";
export const HOUSE_DRAFT = "House policy, draft";
export const inFlight = (c: PolicyComparison | null | undefined): boolean => c?.status === "queued" || c?.status === "running";

export const policyPath = (version: number) => `/proxybeacon/policy?version=${version}`;
export const rulesPath = (version: number) => `/proxybeacon/policy?view=rules&version=${version}`;
export const BACKTEST_PATH = "/proxybeacon/policy?view=backtest";

export function statusOf(p: VotingPolicy, approvesOwn = false): string {
  if (p.status === "waiting") return approvesOwn ? "Waiting for your release" : "Waiting for a second person";
  return p.status === "active" ? `Active, version ${p.version}` : `Own policy, version ${p.version}`;
}

// --- Limits --------------------------------------------------------------------------------------------------------

/** What a rule does with its limit, and the unit; by `issue_id.parameter`. */
const LIMIT: Record<string, [name: string, does: string, unit: string]> = {
  "board.independence.min_independent_pct": ["Board independence", "Against the nomination chair when fewer directors are independent", "%"],
  "board.independence.controlled_company_min_pct": ["Board independence, controlled company", "Against the nomination chair when fewer directors are independent", "%"],
  "board.committee_independence.audit_min_independent_pct": ["Audit committee independence", "Against audit committee members when fewer of them are independent", "%"],
  "board.overboarding.max_mandates_non_executive": ["Board seats, non-executive", "Against a director with more seats", "seats"],
  "board.overboarding.max_mandates_executive": ["Board seats, executive", "Against an executive with more seats, own company included", "seats"],
  "board.attendance.min_attendance_pct": ["Attendance", "Against a director who attended less", "%"],
  "board.gender_diversity.min_underrepresented_gender_pct": ["Women on the board", "Against the nomination chair when the share is lower", "%"],
  "board.gender_diversity.markets_with_higher_threshold.EU": ["Women on the board, EU", "Against the nomination chair when the share is lower", "%"],
  "board.tenure_refreshment.max_average_tenure_years": ["Average tenure of the board", "Against the nomination chair when the average is higher", "years"],
  "board.responsiveness.dissent_threshold_pct": ["Response to last year’s dissent", "Against the pay chair when more voted against and nothing changed", "%"],
  "pay.quantum.max_peer_percentile": ["CEO pay against peers", "Against pay above this rank among peers", "percentile"],
  "pay.performance_alignment.min_long_term_share_pct": ["Long-term share of pay", "Against pay with a lower long-term share", "%"],
  "pay.performance_alignment.min_vesting_period_years": ["Vesting period", "Against pay that vests sooner", "years"],
  "pay.equity_plans.max_dilution_pct": ["Equity plans", "Against plans that dilute more", "%"],
  "pay.severance.max_severance_multiple": ["Severance", "Against pay with a higher multiple", "times pay"],
  "pay.non_executive_fees.max_fee_increase_pct": ["Fees of the board", "Against a higher increase", "%"],
  "audit.non_audit_fees.max_non_audit_to_audit_ratio": ["Auditor’s other fees", "Against the auditor when other fees exceed this ratio", "ratio"],
  "audit.auditor_tenure.max_auditor_tenure_years": ["Auditor tenure", "Against the auditor after more years", "years"],
  "audit.discharge.min_controversy_severity": ["Discharge of the board", "Against from this severity of controversies", "severity"],
  "capital.share_issuance.max_without_preemption_pct": ["Share issues without pre-emption", "Against a higher share of capital", "%"],
  "capital.share_buybacks.max_buyback_pct": ["Share buybacks", "Against a higher share of capital", "%"],
  "capital.dividend_allocation.max_payout_ratio_pct": ["Dividend", "Against a higher payout", "% of profit"],
  "climate.laggard_accountability.min_months_engaged_without_progress": ["Climate engagement progress", "Against the board chair after this time without progress", "months"],
  "social.human_rights.min_controversy_severity": ["Human rights", "Against the board chair from this severity", "severity"],
  "gov.controversy_accountability.min_controversy_severity": ["Controversies", "Against the board chair from this severity", "severity"],
};

export type LimitRow = { issue: string; parameter: string; name: string; does: string; unit: string; value: number };

const paramValue = (parameters: Record<string, unknown>, name: string): unknown =>
  name.split(".").reduce<unknown>((v, key) => (v != null && typeof v === "object" ? (v as Record<string, unknown>)[key] : undefined), parameters);

/** Every number a rule compares a fact with and that its position holds as a limit; one row each, in the order of the rules. */
export function limitRows(content: Guidelines): LimitRow[] {
  const rows = new Map<string, LimitRow>();
  for (const rule of content.rules ?? []) {
    const parameters = content.positions.find((p) => p.issue_id === rule.issue_id)?.parameters ?? {};
    for (const leaf of leaves(rule.fires_if)) {
      const parameter = leaf.value != null && typeof leaf.value === "object" && !Array.isArray(leaf.value) ? (leaf.value as { param: string }).param : null;
      const value = parameter === null ? undefined : paramValue(parameters, parameter);
      const key = `${rule.issue_id}.${parameter}`;
      if (parameter === null || typeof value !== "number" || rows.has(key)) continue;
      const [name, does, unit] = LIMIT[key] ?? [ruleName(rule.rule_id), rule.rationale ?? "", ""];
      rows.set(key, { issue: rule.issue_id, parameter, name, does, unit, value });
    }
  }
  return [...rows.values()];
}

/** The rules `content` has and `house` has not. */
export function newRules(content: Guidelines, house: Guidelines) {
  const known = new Set((house.rules ?? []).map((r) => r.rule_id));
  return (content.rules ?? []).filter((r) => !known.has(r.rule_id));
}
