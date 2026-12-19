import type { WorkspaceId } from "./processes";

/** Concise completion criteria pinned at the foot of each workspace's Left Panel (`.wb-done-when`). */
export const WORKSPACE_DONE_WHEN: Record<WorkspaceId | "portfolios", string> = {
  argus: "All flagged values are verified against source PDFs and approved in Review.",
  rdLab: "Theme rules are ratified, company matches audited, and cohort handed off.",
  stewardiq: "Pending ballots are cast with rationale and engagement tasks logged.",
  transitionIntel: "Pillar scores, barriers, and calibration weights are signed off.",
  dataHub: "Source feeds, definitions, and security master records are reconciled.",
  portfolios: "Holdings, climate attribution, and active alert rules are reviewed.",
};

/** Quiet mono subtitles for Left Panel screen rows (rendered `aria-hidden` inside links so accessible names stay exact). */
const SCREEN_META: Record<string, string> = {
  "#/argus": "runs · status",
  "#/argus/new": "universe · filings · profile",
  "#/argus/glasbox": "flow · matrix · stream",
  "#/argus/review": "evidence · decisions",
  "#/argus/runs": "history · manifests",
  "#/argus/inspector": "calls · prompts · chunks",
  "#/argus/desk": "grounded Q&A",
  "#/argus/docs": "parsed · raw PDFs",
  "#/argus/ratings": "verdicts · sign-off",
  "#/argus/ledger": "company values",
  "#/argus/settings": "profiles · models",
  "#/rdLab": "themes · candidates",
  "#/rdLab/new": "scope · taxonomy",
  "#/rdLab/match": "funnel · scoring",
  "#/rdLab/graph": "supply-chain map",
  "#/rdLab/radar": "emerging signals",
  "#/stewardship": "votes · engagements",
  "#/stewardship/review": "four-eyes queue",
  "#/stewardship/engagements": "dialogues · milestones",
  "#/stewardship/votes": "ballots · policies",
  "#/transition": "overview · pillars",
  "#/transition/plans": "assessments · barriers",
  "#/transition/drivers": "sector drivers",
  "#/definitions": "schemas · rules",
  "#/data": "feeds · security master",
  "#/portfolios": "holdings · climate",
  "#/portfolio-monitoring/monitoring": "alerts · thresholds",
};

export function screenMeta(href: string): string | null {
  return SCREEN_META[href] ?? null;
}
