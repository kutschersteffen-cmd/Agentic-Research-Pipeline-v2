import { useSyncExternalStore } from "react";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { positions, type MeetingDetail, type MeetingFact, type MeetingItem, type Recommendation, type TraceEntry } from "./votes";
import { storing } from "../../../lib/storing";

// Proxy Desk (spec proxy-desk): the proxy team's own ratings of the research and the recommendations, and the words for both.

export type Reviews = S["VoteReviews"];
export type VoteRating = S["VoteRating"];
export type RatingIn = S["VoteRatingIn"];
export type Correction = S["VoteCorrection"];
export type ResearchedMeeting = S["ResearchedMeeting"];
export type Cause = NonNullable<RatingIn["cause"]>;
export type Direction = RatingIn["direction"];

export const reviewKeys = {
  all: ["stewardiq", "vote", "desk"] as const,
  meetings: ["stewardiq", "vote", "desk", "meetings"] as const,
  loadable: (company: string) => ["stewardiq", "vote", "desk", "loadable", company] as const,
  reviews: (id: string) => ["stewardiq", "vote", "desk", "reviews", id] as const,
  corrections: ["stewardiq", "vote", "desk", "corrections"] as const,
  original: (document: string, fact: string | null) => ["stewardiq", "vote", "original", document, fact] as const,
};

const V = "/api/stewardship/voting";
const itemPath = (item_id: string) => ({ params: { path: { item_id } } });

/** An answer without a body: only its error matters. */
async function done(call: Promise<{ error?: unknown; response: Response }>): Promise<void> {
  unwrap(await call);
}

/** The address of a stored filing, for its original page. */
export const filingSrc = (documentId: string | null | undefined) => (documentId ? `/api/stewardship/voting/documents/${encodeURIComponent(documentId)}/original` : null);

export const reviewsApi = {
  meetings: () => typedApi.GET(`${V}/researched-meetings`).then((r) => unwrap(r)),
  /** The meetings without research whose proxy statement ARP can fetch. */
  loadable: (company: string) => typedApi.GET(`${V}/loadable-meetings`, { params: { query: { company } } }).then((r) => unwrap(r).meetings),
  /** Fetch the proxy statement of a meeting and read its facts. It takes some minutes. */
  load: (meeting_id: string) => typedApi.POST(`${V}/meetings/{meeting_id}/lab`, { params: { path: { meeting_id } } }).then((r) => unwrap(r)),
  reviews: (meeting_id: string) => typedApi.GET(`${V}/meetings/{meeting_id}/reviews`, { params: { path: { meeting_id } } }).then((r) => unwrap(r)),
  rate: (item_id: string, body: RatingIn) => storing(() => typedApi.PUT(`${V}/items/{item_id}/rating`, { ...itemPath(item_id), body }).then((r) => unwrap(r))),
  withdraw: (item_id: string) => storing(() => done(typedApi.DELETE(`${V}/items/{item_id}/rating`, itemPath(item_id)))),
  checkFact: (fact_id: string, verdict: "right" | "wrong" | null) => storing(() => done(typedApi.PUT(`${V}/facts/{fact_id}/check`, { params: { path: { fact_id } }, body: { verdict } }))),
  corrections: () => typedApi.GET(`${V}/corrections`).then((r) => unwrap(r).corrections),
  send: (item_id: string) => storing(() => typedApi.POST(`${V}/corrections/{item_id}/send`, itemPath(item_id)).then((r) => unwrap(r))),
  /** The stored filing as HTML that holds no script, with a page anchor per page and the fact's quote marked. */
  original: async (document_id: string, fact_id: string | null): Promise<string> => {
    const query = fact_id ? { fact_id } : {};
    return unwrap(await typedApi.GET(`${V}/documents/{document_id}/original`, { params: { path: { document_id }, query }, parseAs: "text" }));
  },
};

// --- Words ---------------------------------------------------------------------------------------------------------

export const DIRECTION: Record<string, string> = {
  for: "For", against: "Against", withhold: "Withhold", abstain: "Abstain", refer: "Analyst decides", do_not_vote: "Not voted", one_year: "One year",
};
export const DIRECTIONS: Direction[] = ["for", "against", "abstain", "withhold", "refer"];
export const CAUSE: Record<Cause, string> = {
  fact_wrong: "Fact is wrong", fact_missing: "Fact is missing", rule_misfit: "Rule does not fit", rule_missing: "Rule is missing", judgement: "Judgement",
};
export const CAUSES = Object.keys(CAUSE) as Cause[];
export const STATUS: Record<string, string> = { new: "New", sent_to_argus: "Sent to Argus", in_draft: "In policy draft" };

export const FACT: Record<string, string> = {
  attendance_pct: "Meeting attendance", independent: "Independent", mandates: "Board seats, this company included", roles: "Roles on the board",
  is_executive: "Holds an executive role", audit_committee_independence_pct: "Independent members of the audit committee", audit_fees: "Audit fees",
  auditor_name: "Audit firm", auditor_tenure_years: "Years with the same auditor", board_independence_pct: "Independent directors on the board", non_audit_fees: "Fees for other services",
  non_audit_to_audit_fee_ratio: "Other fees compared with audit fees", prior_say_on_pay_support_pct: "Support for executive pay last year",
  women_on_board_pct: "Women on the board", controlled_company: "Controlled company", average_tenure_years: "Average years on the board",
  staggered_board: "Board elected in stages", majority_voting: "Majority voting for directors", majority_proposal_ignored: "Majority proposal ignored",
  dissent_addressed: "Reaction to last year’s votes against pay", chair_is_former_ceo: "Chair is a former CEO", chair_ceo_combined: "Chair is also CEO",
  lead_independent_director: "Lead independent director", months_without_progress: "Months without engagement progress", scope1_2_disclosed: "Scope 1 and 2 disclosed",
  scope3_disclosed: "Scope 3 disclosed", framework_aligned: "Climate report follows a framework", net_zero_target: "Net-zero target", interim_target: "Interim climate target",
  tnfd_aligned: "Nature report follows TNFD", human_rights_severity: "Severity of human rights cases", ungc_fail: "Breach of the UN Global Compact",
  controversy_severity: "Severity of controversies", ceo_pay_peer_percentile: "CEO pay compared with peers", tsr_gap_pct: "Shareholder return compared with peers",
  long_term_share_pct: "Long-term share of pay", min_vesting_years: "Shortest vesting period", climate_metric_in_pay: "Climate target in pay",
  severance_multiple: "Severance, multiple of pay", single_trigger: "Severance without job loss", targets_disclosed: "Pay targets disclosed",
  undisclosed_discretion: "Undisclosed discretion on pay",
  issuance_without_preemption_pct: "New shares without pre-emption", issuance_with_preemption_pct: "New shares with pre-emption", issuance_authority_years: "Length of the share issue authority",
  buyback_pct_of_shares: "Shares to buy back", buyback_max_premium_pct: "Highest premium for the buyback", payout_ratio_pct: "Share of profit paid out",
  dual_class: "Share classes with unequal votes", dual_class_sunset_years: "Years until unequal votes end", unapproved_pill: "Poison pill without a vote",
  supermajority_required: "Supermajority needed", virtual_only_meeting: "Meeting held online only", contested_election: "Contested election", key_committees_exist: "Key committees exist",
  nomination_committee_independence_pct: "Independent members of the nomination committee", compensation_committee_independence_pct: "Independent members of the pay committee",
  audit_chair_financial_expert: "Audit chair is a financial expert", related_party_reviewed: "Related-party deals reviewed", weighted_mandates: "Board seats, chairs count more",
  director_since_year: "On the board since", board_tenure_years: "Years on the board", attendance_explained: "Low attendance explained",
  esg_metric_in_pay: "Sustainability target in pay", nonfinancial_metric_in_pay: "Non-financial target in pay", nonexec_performance_pay: "Performance pay for non-executives",
  nonexec_fee_change_pct: "Change in fees for non-executives", nonexec_supplement_share_pct: "Extra fees for non-executives", clawback_in_place: "Pay can be reclaimed",
  malus_in_place: "Unpaid awards can be cut", incentive_caps_in_place: "Bonus is capped", individual_pay_disclosed: "Pay disclosed per person", pay_peer_group_disclosed: "Pay peer group disclosed",
  performance_period_years: "Performance period", bonus_exceeds_long_term: "Bonus is higher than long-term pay", fixed_pay_share_pct: "Fixed share of pay",
  long_term_share_price_only: "Long-term pay follows the share price only", ownership_guideline_in_place: "Share ownership guideline", ceo_total_pay: "Total pay of the CEO",
  tsr_company_value: "Shareholder return, value for the company", tsr_peer_value: "Shareholder return, value for the peers", prior_say_on_pay_dissent_pct: "Votes against pay last year",
  plan_allows_repricing: "Plan allows repricing", plan_new_shares: "New shares in the plan", plan_available_shares: "Shares still available in the plan", plan_dilution_pct: "Dilution by the plan",
  awards_outstanding: "Awards outstanding", shares_outstanding: "Shares outstanding", auditor_retention_explained: "Reason for keeping the auditor given", audit_fees_itemised: "Audit fees itemised",
  auditor_change_unexplained: "Change of auditor not explained", lead_partner_disclosed: "Lead audit partner disclosed", lead_partner_years: "Years with the same lead partner",
  qualified_opinion: "Audit opinion is qualified", material_weakness: "Material weakness in controls", high_emitter: "High emitter", high_nature_impact: "High impact on nature",
  engagement_escalating: "Engagement is escalated", missed_commitments: "Commitments missed", item_text: "Text of the item",
  environmental_severity: "Environmental controversy severity (0 to 5)", social_severity: "Social controversy severity (0 to 5)", ceo_pay_ratio: "CEO pay to median employee pay",
  pay_tsr_gap_pts: "Pay growth minus shareholder return, in points", repeat_years_against: "Years in a row against the same guideline",
};
const RULE: Record<string, string> = {
  "board.independence": "Board independence", "board.overboarding": "Board seats",
  "board.independence.general": "Board independence", "board.independence.controlled": "Board independence, controlled company",
  "board.committee_independence": "Audit committee independence", "board.chair_ceo_separation": "Chair and CEO are separate",
  "board.overboarding.non_executive": "Board seats, non-executive", "board.overboarding.executive": "Board seats, executive", "board.attendance": "Attendance",
  "board.gender_diversity.general": "Women on the board", "board.gender_diversity.eu": "Women on the board, EU", "board.gender_diversity": "Women on the board",
  "board.tenure_refreshment": "Average tenure of the board", "board.election_practices": "Annual election by majority", "board.responsiveness": "Response to last year’s dissent",
  "pay.quantum": "CEO pay against peers", "pay.performance_alignment": "Pay follows performance", "pay.esg_metrics": "Climate target in pay", "pay.severance": "Severance",
  "pay.disclosure": "Pay disclosure", "audit.non_audit_fees": "Auditor’s other fees", "audit.auditor_tenure": "Auditor tenure",
  "climate.laggard_accountability": "Climate engagement progress", "climate.disclosure": "Climate disclosure", "climate.targets": "Climate targets",
  "nature.laggard_accountability": "Nature engagement", "nature.disclosure": "Nature disclosure", "social.human_rights": "Human rights",
  "gov.controversy_accountability": "Controversies", "stewardship.engagement_escalation": "Engagement escalated", "board.contested": "Contested election",
};

/** `board_seats.max` as words, for a key without a label of its own. */
const spoken = (id: string): string => {
  const words = id.split(".").slice(-2).join(", ").replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
};
export const factName = (key: string): string => FACT[key] ?? spoken(key);
export const ruleName = (id: string): string => RULE[id] ?? spoken(id);
export const ruleId = (t: TraceEntry): string => t.rule_id ?? t.issue_id;

export function factText(f: MeetingFact): string {
  if (f.value_bool != null) return f.value_bool ? "Yes" : "No";
  if (f.value_num != null) {
    const n = (Math.round(f.value_num * 100) / 100).toLocaleString("en-US");
    return f.fact_key.endsWith("_fees") ? `USD ${n}` : f.fact_key.endsWith("_pct") ? `${n} %` : n;
  }
  return (f.value_text ?? "–").split(",").map((v) => v.trim().replaceAll("_", " ")).join(", ");
}

// --- An item's research and checks ---------------------------------------------------------------------------------

const keysIn = (text: string): string[] => (text.match(/[a-z][a-z0-9_]+/g) ?? []).filter((w) => w in FACT);

/** The kind of item a fact of the company is about, for a fact that no check read. */
const kindFor = (key: string): string =>
  (/^(audit_fees|auditor_|non_audit_|lead_partner|qualified_|material_)/.test(key) ? "auditor_ratification" : /pay|tsr|vesting|severance|trigger|clawback|malus|incentive|targets_|discretion|bonus/.test(key) ? "say_on_pay" : "director_election");

/** The facts behind an item: those its checks read, for a director every fact about that person, and the facts of its kind that no check read. */
export function itemFacts(meeting: MeetingDetail, item: MeetingItem): MeetingFact[] {
  const used = new Set(item.recommendation?.trace.flatMap((t) => t.fact_ids));
  const director = item.director_name?.toLowerCase();
  const usedAnywhere = new Set(meeting.items.flatMap((i) => i.recommendation?.trace.flatMap((t) => t.fact_ids) ?? []));
  const isItsKind = (f: MeetingFact) => !f.director_name && !usedAnywhere.has(f.fact_id) && kindFor(f.fact_key) === item.kind;
  const own = meeting.facts.filter((f) => used.has(f.fact_id) || (director != null && f.director_name?.toLowerCase() === director));
  return [...own, ...meeting.facts.filter(isItsKind)];
}

/** The facts a check needed and did not have. */
export function missingFacts(rec: Recommendation | null): string[] {
  return [...new Set((rec?.trace ?? []).filter((t) => t.outcome === "missing").flatMap((t) => keysIn(t.reason)))];
}

const SHOWN = ["fired", "undisclosed", "missing", "excepted", "passed"];
/** What the policy checked on an item, what decided first. */
export const checks = (rec: Recommendation): TraceEntry[] =>
  positions(rec).filter((t) => SHOWN.includes(t.outcome) && t.level !== "default").sort((a, b) => SHOWN.indexOf(a.outcome) - SHOWN.indexOf(b.outcome));

export function checkResult(t: TraceEntry): string {
  if (t.outcome === "fired") return DIRECTION[t.result ?? "against"];
  return { undisclosed: "Not disclosed", missing: "Cannot check", excepted: "Exception applies", passed: "Passed" }[t.outcome as string] ?? t.outcome;
}

/** A check's reason in words: the fact's name in place of its key. */
export function checkReason(t: TraceEntry): string {
  const keys = keysIn(t.reason);
  if (t.outcome === "missing" && keys.length) return `Missing: ${[...new Set(keys)].map(factName).join(", ")}`;
  const plain = t.reason.replace(/ (true|false) (matches|differs from) (true|false)/g, (_, value) => (value === "true" ? ": Yes" : ": No"));
  return withFactNames(plain);
}

/** A check's reason with the fact keys in it written as the Proxy Desk names them (`auditor_tenure_years 37 is above the limit 20`). */
export const withFactNames = (reason: string): string => reason.replace(/[a-z][a-z0-9_]+/g, (w) => FACT[w] ?? w);

/** Why the recommendation is what it is, in one line: the rules that decided, else what is missing. */
export function mainReason(rec: Recommendation): string {
  const decided = checks(rec).filter((t) => t.outcome === "fired");
  if (decided.length) return decided.map((t) => ruleName(ruleId(t))).join(", ");
  const missing = missingFacts(rec);
  if (rec.policy_direction !== "refer" || !missing.length) return "";
  const more = missing.length > 2 ? ` and ${missing.length - 2} more` : "";
  return `Missing research: ${missing.slice(0, 2).map(factName).join(", ")}${more}`;
}

/** What a correction names as wrong: the fact or the rule. */
export function subjectName(c: Pick<Correction, "cause" | "fact_key" | "rule_id">): string {
  if (c.cause === "rule_misfit") return ruleName(c.rule_id ?? "");
  return c.fact_key ? factName(c.fact_key) : "";
}

export const nItems = (n: number): string => `${n.toLocaleString("en-US")} ${n === 1 ? "item" : "items"}`;

// --- Rating before the recommendation is shown, remembered in this browser -------------------------------------------

const BLIND = "arp.proxydesk.blind";
export function readBlind(): boolean {
  try { return localStorage.getItem(BLIND) === "1"; } catch { return false; }
}
const blindListeners = new Set<() => void>();
export function writeBlind(on: boolean): void {
  try { localStorage.setItem(BLIND, on ? "1" : "0"); } catch { /* storage blocked: it holds for this visit */ }
  blindListeners.forEach((l) => l());
}
/** The same choice as `readBlind`, for a component that shows what the choice hides (the counts in the left pane). */
export function useBlind(): boolean {
  return useSyncExternalStore((listener) => { blindListeners.add(listener); return () => { blindListeners.delete(listener); }; }, readBlind);
}
