import type { EngagementIssue } from "../types";

const DEMO_SOURCES = ["mock_voice_seed", "npx_urth_demo"];

/** An objective is demo data when it, or the issue it sits under, came from a demo seed (`Demo data` label). */
export function isDemo(issue: Pick<EngagementIssue, "data_source">, objective: { source?: string | null }): boolean {
  return DEMO_SOURCES.includes(issue.data_source ?? "") || DEMO_SOURCES.includes(objective.source ?? "");
}

/** The issue header's `Demo data` chip: the issue, or any of its objectives, came from a demo seed. */
export function isDemoIssue(issue: Pick<EngagementIssue, "data_source" | "objectives">): boolean {
  return isDemo(issue, {}) || issue.objectives.some((o) => isDemo(issue, o));
}

/** A code as words: `in_progress` -> `in progress`. */
export function fmt(s: string): string {
  return s.replace(/_/g, " ");
}

