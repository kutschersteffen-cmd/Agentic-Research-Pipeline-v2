import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { positions, type MeetingDetail, type MeetingFact, type MeetingItem, type Recommendation, type TraceEntry } from "./votes";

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

export const reviewsApi = {
  meetings: () => typedApi.GET(`${V}/researched-meetings`).then((r) => unwrap(r)),
  reviews: (meeting_id: string) => typedApi.GET(`${V}/meetings/{meeting_id}/reviews`, { params: { path: { meeting_id } } }).then((r) => unwrap(r)),
  rate: (item_id: string, body: RatingIn) => typedApi.PUT(`${V}/items/{item_id}/rating`, { ...itemPath(item_id), body }).then((r) => unwrap(r)),
  withdraw: (item_id: string) => done(typedApi.DELETE(`${V}/items/{item_id}/rating`, itemPath(item_id))),
  checkFact: (fact_id: string, verdict: "right" | "wrong" | null) => done(typedApi.PUT(`${V}/facts/{fact_id}/check`, { params: { path: { fact_id } }, body: { verdict } })),
  corrections: () => typedApi.GET(`${V}/corrections`).then((r) => unwrap(r).corrections),
  send: (item_id: string) => typedApi.POST(`${V}/corrections/{item_id}/send`, itemPath(item_id)).then((r) => unwrap(r)),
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
export const STATUS: Record<string, string> = { new: "New", sent_to_argus: "Sent to Argus", in_draft: "In a policy draft" };

export const FACT: Record<string, string> = {
  attendance_pct: "Meeting attendance", independent: "Independent", mandates: "Board seats, this company included", roles: "Roles on the board",
  is_executive: "Holds an executive role", audit_committee_independence_pct: "Independent members of the audit committee", audit_fees: "Audit fees",
  auditor_tenure_years: "Years with the same auditor", board_independence_pct: "Independent directors on the board", non_audit_fees: "Fees for other services",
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
};
const RULE: Record<string, string> = {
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

/** The facts behind an item: those its checks read and, for a director, every fact about that person. */
export function itemFacts(meeting: MeetingDetail, item: MeetingItem): MeetingFact[] {
  const used = new Set(item.recommendation?.trace.flatMap((t) => t.fact_ids));
  const director = item.director_name?.toLowerCase();
  return meeting.facts.filter((f) => used.has(f.fact_id) || (director != null && f.director_name?.toLowerCase() === director));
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
  return t.reason.replace(/[a-z][a-z0-9_]+/g, (w) => FACT[w] ?? w);
}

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
export function writeBlind(on: boolean): void {
  try { localStorage.setItem(BLIND, on ? "1" : "0"); } catch { /* storage blocked: it holds for this visit */ }
}
