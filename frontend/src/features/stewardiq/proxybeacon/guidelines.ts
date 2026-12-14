import type { Guidelines, Position } from "./votes";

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

export const actionText = (action: string): string => action.replaceAll("_", " ");
