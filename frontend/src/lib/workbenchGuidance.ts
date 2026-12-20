import type { RunManifest } from "../types";
import type { WorkspaceId } from "./processes";

export type ScreenDotState = "done" | "run" | "warn" | "fail" | "active" | "idle";

/** Concise completion criteria pinned at the foot of each workspace's Left Panel (`.wb-done-when`). */
export const WORKSPACE_DONE_WHEN: Record<WorkspaceId | "portfolios", string> = {
  argus: "All flagged values are verified against source PDFs and approved in Review.",
  rdLab: "Theme rules are ratified, company matches audited, and cohort handed off.",
  stewardiq: "Pending ballots are cast with rationale and engagement tasks logged.",
  transitionIntel: "Pillar scores, barriers, and calibration weights are signed off.",
  dataHub: "Source feeds, definitions, and security master records are reconciled.",
  portfolios: "Holdings, climate attribution, and active alert rules are reviewed.",
};

/** Quiet mono subtitles for Left Panel screen rows. */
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
  "#/engagements": "dialogues · milestones",
  "#/proxybeacon": "ballots · studio · policy",
  "#/stewardiq/review": "four-eyes queue",
  "#/stewardiq/reporting": "disclosures · exports",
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

/** Derives live semantic dot states (`run`, `fail`, `warn`, `done`) for Left Panel screen rows from cached runs & inbox count. */
export function computeStatusDots(runs: Pick<RunManifest, "run_type" | "status">[], inboxCount: number): Record<string, ScreenDotState> {
  const dots: Record<string, ScreenDotState> = {};
  const extRuns = runs.filter((r) => r.run_type === "extraction");
  const hasExtRunning = extRuns.some((r) => r.status === "running");
  const hasExtFailed = extRuns.some((r) => r.status === "failed");
  const hasAnyRunning = runs.some((r) => r.status === "running");
  const hasAnyFailed = runs.some((r) => r.status === "failed");

  if (hasExtRunning) dots["#/argus/glasbox"] = "run";
  else if (hasExtFailed) dots["#/argus/glasbox"] = "fail";
  else if (extRuns.length > 0) dots["#/argus/glasbox"] = "done";

  if (hasAnyRunning) dots["#/argus/runs"] = "run";
  else if (hasAnyFailed) dots["#/argus/runs"] = "fail";
  else if (runs.length > 0) dots["#/argus/runs"] = "done";

  if (hasExtRunning) dots["#/argus"] = "run";
  else if (hasExtFailed) dots["#/argus"] = "fail";
  else if (extRuns.length > 0) dots["#/argus"] = "done";

  if (inboxCount > 0) {
    dots["#/argus/review"] = "warn";
    dots["#/stewardship/review"] = "warn";
    dots["#/stewardiq/review"] = "warn";
  }

  return dots;
}
