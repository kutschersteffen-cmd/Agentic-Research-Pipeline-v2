import type { Condition, Guidelines, Leaf, Position, Rule } from "./votes";

/** The tabs of the Voting Policy Engine beside `Rules`: the position table, the client mandates, the season test and the rule tests. */
export const POLICY_TABS = ["positions", "mandates", "seasons", "tests"] as const;
export type PolicyView = (typeof POLICY_TABS)[number];

/** The positions the engine checks automatically (`CHECK_IDS` in arp/stewardship/voting.py). */
export const CHECKED = new Set([
  "board.independence", "board.committee_independence", "board.overboarding", "board.attendance", "board.gender_diversity",
  "board.responsiveness", "pay.quantum", "audit.non_audit_fees", "audit.auditor_tenure", "capital.share_issuance",
  "stewardship.engagement_escalation", "general.default_management",
]);

/** The ten positions with a numeric live check (`NUMERIC_CHECKS` in arp/domains/stewardiq/vote_report.py), with the parameter each compares. */
export const NUMERIC: [issueId: string, parameter: string][] = [
  ["board.independence", "min_independent_pct"], ["board.committee_independence", "audit_min_independent_pct"],
  ["board.overboarding", "max_mandates_non_executive"], ["board.attendance", "min_attendance_pct"],
  ["board.gender_diversity", "min_underrepresented_gender_pct"], ["board.responsiveness", "dissent_threshold_pct"],
  ["pay.quantum", "max_peer_percentile"], ["audit.non_audit_fees", "max_non_audit_to_audit_ratio"],
  ["audit.auditor_tenure", "max_auditor_tenure_years"], ["capital.share_issuance", "max_without_preemption_pct"],
];

/** These guidelines with parameters replaced: `{ issue_id: { parameter: value } }`. */
export function withParameters(content: Guidelines, changes: Record<string, Record<string, unknown>>): Guidelines {
  return { ...content, positions: content.positions.map((p: Position) => (changes[p.issue_id] ? { ...p, parameters: { ...p.parameters, ...changes[p.issue_id] } } : p)) };
}

const actionText = (action: string): string => action.replaceAll("_", " ");

const VOTE_TARGET: Record<string, string> = {
  overboarded_director: "the director", low_attendance_director: "the director", director_election: "the director", responsible_director: "the responsible director",
  nomination_committee_chair: "the nomination committee chair", committee_chair_responsible: "the chair of the responsible committee", board_chair: "the board chair",
  non_independent_nominees: "non-independent nominees", non_independent_committee_members: "non-independent committee members",
  combined_chair_ceo: "the combined chair and CEO", auditor_ratification: "the auditor", merger_acquisition: "mergers and acquisitions", other: "other items",
  shareholder_proposal_environmental: "environmental shareholder proposals", shareholder_proposal_social: "social shareholder proposals",
  shareholder_proposal_governance: "governance shareholder proposals", articles_amendment: "changes to the articles",
  equity_plan: "the equity plan", remuneration_policy: "the remuneration policy", share_buyback: "share buybacks", related_party_transaction: "related-party transactions",
  takeover_defence: "takeover defences", capital_structure: "changes to the capital structure", dividend_allocation: "the dividend",
};

/** A word of the API with a capital: `board` as `Board`. */
export const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** How the house votes on a position: `Against the nomination committee chair if a limit is not met`, `Case by case: mergers and acquisitions`. */
export function voteText(action: string, target: string | null | undefined): string {
  const how = sentence(actionText(action));
  const on = target ? `${action === "for" || action === "against" ? "" : ":"} ${VOTE_TARGET[target] ?? target.replaceAll("_", " ")}` : "";
  return `${how}${on}${action === "against" ? " if a limit is not met" : ""}`;
}

export type ParameterWords = { description: string; unit?: string | null };

/** The name of one parameter in words: `Minimum attendance`. One the catalogue does not know shows its name without underscores. */
export const parameterLabel = (name: string, known?: ParameterWords): string =>
  known ? known.description.replace(/, e\.g\. .*$/, "") : sentence(name.replace(/_pct$/, "").replaceAll("_", " "));

/** One parameter in words, from the catalogue: `Minimum attendance: 75%`. One the catalogue does not know shows its name without underscores. */
export function parameterText(name: string, value: unknown, known?: ParameterWords): string {
  const label = parameterLabel(name, known);
  const named = known?.unit ?? (name.endsWith("_pct") ? "%" : "");
  const unit = label.toLowerCase().includes(named) ? "" : named; // "Months of engagement: 12"
  const amount = (v: unknown) => (v === null ? "not set" : typeof v === "number" ? `${v}${unit.startsWith("%") || !unit ? "" : " "}${unit}` : String(v).replace(/^score\./, "").replaceAll("_", " "));
  if (value === true) return label;
  if (value === false) return `${label}: no`;
  if (Array.isArray(value)) return `${label}: ${value.map(amount).join(", ")}`;
  if (value !== null && typeof value === "object") return `${label}: ${Object.entries(value).map(([k, v]) => `${k.replaceAll("_", " ")}${typeof v === "string" ? ":" : ""} ${amount(v)}`).join(", ")}`;
  return `${label}: ${amount(value)}`;
}

/** Kinds, roles, levels and operators a rule may name (arp/stewardship/voting_kinds.py, voting_rules_check.py). */
export const KINDS = [
  "director_election", "say_on_pay", "say_on_pay_frequency", "auditor_ratification", "shareholder_proposal_environmental",
  "shareholder_proposal_social", "shareholder_proposal_governance", "other", "share_issuance", "equity_plan", "share_buyback",
  "related_party_transaction", "takeover_defence", "merger_acquisition", "non_executive_fees", "remuneration_policy", "say_on_climate",
  "financial_statements", "discharge", "dividend_allocation", "capital_structure", "articles_amendment",
];
export const ROLES = ["board_chair", "nomination_committee_chair", "compensation_committee_chair", "audit_committee_member"];
export const LEVELS = ["constraint", "exception", "house", "default"];
export const RESULTS = ["for", "against", "abstain", "withhold", "refer"];
export const ON_MISSING = ["refer", "against", "pass"];
export const OPS: Record<string, string> = {
  "<": "is below", "<=": "is at most", ">": "is above", ">=": "is at least", "==": "is", "!=": "is not", contains_any: "contains any of", is_not_true: "is not true",
};

const isGroup = (c: Condition): c is { all: Condition[] } | { any: Condition[] } => "all" in c || "any" in c;

/** A condition as a sentence: `attendance_pct is below parameter min_attendance_pct`. */
export function conditionText(c: Condition | null | undefined): string {
  if (!c) return "always";
  if (isGroup(c)) {
    const all = "all" in c;
    const parts = (all ? c.all : c.any).map((x) => (isGroup(x) ? `(${conditionText(x)})` : conditionText(x)));
    return parts.join(all ? " and " : " or ");
  }
  const v = c.value;
  const value = v === undefined || v === null ? "" : typeof v === "object" && !Array.isArray(v) ? ` parameter ${(v as { param: string }).param}` : ` ${Array.isArray(v) ? v.join(", ") : String(v)}`;
  return `${c.fact} ${OPS[c.op] ?? c.op}${value}`;
}

/** The leaves of a condition. */
export function leaves(c: Condition | null | undefined): Leaf[] {
  if (!c) return [];
  return isGroup(c) ? (("all" in c ? c.all : c.any).flatMap(leaves)) : [c];
}

/** `issue_id.parameter` of every parameter a rule reads. */
export function usedParameters(rules: Rule[]): Set<string> {
  const used = new Set<string>();
  for (const r of rules) for (const l of [...leaves(r.when), ...leaves(r.fires_if)])
    if (l.value && typeof l.value === "object" && !Array.isArray(l.value)) used.add(`${r.issue_id}.${(l.value as { param: string }).param}`);
  return used;
}

/** Positions with a rule that checks them (level house or default). */
export const checkedByRules = (rules: Rule[]): Set<string> => new Set(rules.filter((r) => r.level === "house" || r.level === "default").map((r) => r.issue_id));
