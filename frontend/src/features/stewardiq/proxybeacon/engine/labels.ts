import type { IconName } from "../../../../lib/icons";
import type { S } from "../../../../types";

// The words of the Voting Policy Engine (spec proxy-desk-rules-builder, "Texts"): criteria, groups, results and the people a rule can reach.

export type CriterionRow = S["CriterionRow"];

/** What the screen calls a criterion of the catalogue (the server sends `name` null for them). */
const LABELS: Record<string, string> = {
  board_independence_pct: "Independent directors on the board", controlled_company: "Controlled company", audit_committee_independence_pct: "Independent members of the audit committee",
  women_on_board_pct: "Women on the board", ceo_pay_peer_percentile: "CEO pay percentile among peers", prior_say_on_pay_support_pct: "Support for pay last year",
  auditor_tenure_years: "Auditor tenure", non_audit_to_audit_fee_ratio: "Non-audit fees against audit fees", issuance_without_preemption_pct: "Share issues without pre-emption",
  audit_fees: "Audit fees", non_audit_fees: "Non-audit fees", independent: "Director is independent", is_executive: "Director is an executive", mandates: "Board seats, this company included",
  attendance_pct: "Meeting attendance", roles: "Director roles", chair_ceo_combined: "Chair is also CEO", lead_independent_director: "Lead independent director in place",
  chair_is_former_ceo: "Chair is a former CEO", average_tenure_years: "Average tenure on the board", staggered_board: "Board elected in stages", majority_voting: "Majority voting for directors",
  long_term_share_pct: "Long-term share of pay", min_vesting_years: "Shortest vesting period", esg_metric_in_pay: "ESG target in pay", climate_metric_in_pay: "Climate target in pay",
  severance_multiple: "Severance as a multiple of pay", single_trigger: "Severance without job loss", targets_disclosed: "Pay targets disclosed", undisclosed_discretion: "Unexplained discretion",
  dissent_addressed: "Company responded to the dissent", majority_proposal_ignored: "Majority proposal ignored", nonexec_performance_pay: "Performance pay for non-executives",
  nonexec_fee_change_pct: "Change in fees of non-executives", dual_class: "Share classes with unequal votes", dual_class_sunset_years: "Years until unequal votes end",
  unapproved_pill: "Poison pill without shareholder approval", supermajority_required: "Supermajority required", virtual_only_meeting: "Virtual-only meeting",
  plan_allows_repricing: "Plan allows repricing", plan_new_shares: "New shares in the plan", plan_available_shares: "Shares available in the plan", awards_outstanding: "Awards outstanding",
  buyback_pct_of_shares: "Buyback as a share of capital", related_party_reviewed: "Related-party deals reviewed", nomination_committee_independence_pct: "Independent members of the nomination committee",
  compensation_committee_independence_pct: "Independent members of the compensation committee", audit_chair_financial_expert: "Audit chair is a financial expert",
  key_committees_exist: "Key committees exist", clawback_in_place: "Clawback in place", malus_in_place: "Malus in place", incentive_caps_in_place: "Incentive caps in place",
  nonfinancial_metric_in_pay: "Non-financial target in pay", individual_pay_disclosed: "Pay disclosed per person", pay_peer_group_disclosed: "Pay peer group disclosed",
  performance_period_years: "Performance period", bonus_exceeds_long_term: "Bonus larger than long-term pay", fixed_pay_share_pct: "Fixed share of pay",
  long_term_share_price_only: "Long-term pay by share price only", ownership_guideline_in_place: "Ownership guideline in place", nonexec_supplement_share_pct: "Supplements in non-executive fees",
  auditor_retention_explained: "Reason to keep the auditor explained", audit_fees_itemised: "Audit fees itemised", auditor_change_unexplained: "Auditor change not explained",
  lead_partner_disclosed: "Lead audit partner named", lead_partner_years: "Years of the lead audit partner", issuance_with_preemption_pct: "Share issues with pre-emption",
  issuance_authority_years: "Years of the issuing authority", buyback_max_premium_pct: "Highest buyback premium", weighted_mandates: "Board seats, weighted",
  director_since_year: "Director since", board_tenure_years: "Director's years on the board", attendance_explained: "Absences explained", ceo_total_pay: "CEO total pay",
  tsr_company_value: "Shareholder return of the company", tsr_peer_value: "Shareholder return of the peer group", shares_outstanding: "Shares outstanding",
  qualified_opinion: "Qualified audit opinion", material_weakness: "Material weakness in financial controls", payout_ratio_pct: "Dividend payout",
  controversy_severity: "Overall controversy severity (0 to 5)", human_rights_severity: "Human rights severity (0 to 5)", ungc_fail: "Breach of the UN Global Compact",
  prior_say_on_pay_dissent_pct: "Votes against pay last year", tsr_gap_pct: "Pay growth against shareholder return", plan_dilution_pct: "Dilution by the plan",
  engagement_escalating: "Engagement at the vote-against stage", missed_commitments: "Commitments the company missed", months_without_progress: "Months without engagement progress",
  net_zero_target: "Net-zero target", interim_target: "Interim climate target", scope1_2_disclosed: "Scope 1 and 2 disclosed", scope3_disclosed: "Scope 3 disclosed",
  framework_aligned: "Climate report follows a framework", tnfd_aligned: "Nature report follows TNFD", high_emitter: "High-emitting sector", high_nature_impact: "High impact on nature",
  item_text: "Text of the ballot item", contested_election: "Contested election", environmental_severity: "Environmental controversy severity (0 to 5)",
  social_severity: "Social controversy severity (0 to 5)", ceo_pay_ratio: "CEO pay to median employee pay", pay_tsr_gap_pts: "Pay growth minus shareholder return, in points",
  repeat_years_against: "Years in a row against the same guideline",
};

const humanize = (key: string): string => { const s = key.replaceAll("_", " "); return s[0].toUpperCase() + s.slice(1); };

/** The name of a criterion: its own name, else the catalogue label. */
export const criterionName = (key: string, row?: CriterionRow): string => row?.name ?? LABELS[key] ?? humanize(key);

/** The slider range of a criterion: minimum, maximum, step. From the unit; a limit outside it widens it. */
export function rangeOf(row: { key?: string; unit?: string | null } | undefined, value: number): [number, number, number] {
  const unit = row?.unit ?? "";
  const [min, max, step]: [number, number, number] = unit === "%" || unit === "percentile" ? [0, 100, 1] : unit === "years" ? [0, 50, 1] : unit === "months" ? [0, 60, 1] : unit === "x" ? [0, 5, 0.5]
    : unit === "ratio" ? [0, 5, 0.1] : row?.key?.endsWith("severity") ? [0, 5, 1] : [0, Math.max(10, Math.ceil(value * 3)), Number.isInteger(value) ? 1 : 0.1];
  return [Math.min(min, value), Math.max(max, value), step];
}

const n1 = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 2 });

/** A value with the unit of its criterion: `50%`, `20 years`, `3`. */
export function valueText(v: number | boolean | string, unit: string | null | undefined): string {
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "string") return v;
  switch (unit) {
    case "%": return `${n1(v)}%`;
    case "years": return `${n1(v)} ${v === 1 ? "year" : "years"}`;
    case "months": return `${n1(v)} months`;
    case "USD": return `$${n1(v)}`;
    case "x": return `${n1(v)} times`;
    default: return n1(v);
  }
}

// --- Results, people and groups -------------------------------------------------------------------------------------

export const RESULT: Record<string, string> = { against: "Recommend against", refer: "Send to an analyst", abstain: "Recommend abstaining", withhold: "Recommend withholding", for: "Recommend for" };
export const DIRECTION: Record<string, string> = { against: "AGAINST", refer: "OPEN", abstain: "ABSTAIN", withhold: "WITHHOLD", for: "FOR" };
export const FALLBACK: Record<string, string> = { refer: "Send to an analyst", nomination_committee_chair: "Nominating committee chair", board_chair: "Board chair", next_election: "Keep for the next election" };
export const OP_WORDS: Record<string, string> = { "<": "below", "<=": "at most", ">": "above", ">=": "at least", "==": "is", "!=": "is not" };

export const GROUPS = [
  { id: "accountability", title: "Accountability for environment, social and engagement" },
  { id: "board", title: "Board structure and independence" },
  { id: "pay", title: "Pay, auditor and shareholder proposals" },
] as const;
export type GroupId = (typeof GROUPS)[number]["id"];

/** The icon of a group of rules, and of a rule by the topic its position names (one meaning, one icon). */
export const GROUP_ICON: Record<GroupId, IconName> = { accountability: "ESG", board: "Team", pay: "Finance" };
const RULE_ICONS: [RegExp, IconName][] = [
  [/^board\.independence/, "Committee"], [/^board\.chair/, "Person"], [/^board\.(overboarding|attendance)/, "Date"], [/^board\./, "Team"],
  [/^pay\./, "Finance"], [/^audit\./, "Auditor"], [/^(climate|nature)\./, "ESG"], [/^social\./, "Engagement"], [/^gov\./, "Alert"],
  [/^stewardship\./, "Escalation"], [/^(capital|shareholder)\./, "Vote"],
];
export const ruleIcon = (issueId: string): IconName => RULE_ICONS.find(([re]) => re.test(issueId))?.[1] ?? "Rule";

/** The groups of criteria, in the order of the screen. */
export const CRITERION_GROUPS = ["Your criteria", "Controversies", "Engagement", "Climate and nature", "Board", "Pay", "Auditor", "Shareholder rights and capital"];

export const SOURCE_WORDS: Record<string, string> = { analyst: "Entered by an analyst", filing: "Read from a filing", calculated: "Calculated from other criteria" };
export const OP_SIGNS: Record<string, string> = { "+": "plus", "-": "minus", "*": "times", "/": "divided by" };

/** What a person with a name here answers for: the three topics of a committee. */
