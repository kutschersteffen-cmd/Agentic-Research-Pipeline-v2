import type { RunManifest, StewardshipFlow, StewardshipStage } from "../types";
import type { Process, Step } from "./processes.ts";
import { ACTIVE_STATUSES, decisionRunType, waitingCount } from "./runs.ts";

/** Decisions a stage still waits on: every item except policy differences
 * already decided. */
export const openCount = (stage: StewardshipStage | undefined) =>
  stage ? stage.decisions.filter((d) => d.kind !== "policy_difference" || d.decision === null).length : 0;

export type StepState = "done" | "now" | "wait" | "failed" | "idle";
export const DONE = new Set(["completed", "partially_completed"]);
export const STATE_LABEL: Record<StepState, string> = { done: "has a finished run", now: "running", wait: "waiting on a person", failed: "last run failed", idle: "no activity yet" };

/** What the hub reads besides runs: the feed overview (`GET /api/feeds`) and the last monthly run that ran. */
export type Activity = {
  feeds: { feed: string; last_load: { status: string; at: string } | null }[];
  lastRun: { at: string } | null;
};

/** The state of a step whose work leaves no run: a load (security master, holdings) or the monthly run. Null for
 * every other step, and for these when no activity was passed. `at` is when it was last done. */
export function stepActivity(step: Step, activity?: Activity | null): { state: StepState; at: string | null } | null {
  if (!activity) return null;
  const fromLoads = (feeds: string[]) => {
    const loads = activity.feeds.filter((f) => feeds.includes(f.feed) && f.last_load).map((f) => f.last_load!);
    const ok = loads.filter((l) => l.status === "ok").map((l) => l.at).sort();
    if (ok.length) return { state: "done" as const, at: ok[ok.length - 1] };
    return { state: loads.some((l) => l.status === "failed") ? ("failed" as const) : ("idle" as const), at: null };
  };
  if (step.tab === "securityMaster" && step.label === "Load security master") return fromLoads(["security_master"]);
  if (step.tab === "portfolio-monitoring" && step.sub === "holdings") return fromLoads(["holdings", "index"]);
  if (step.tab === "portfolio-monitoring" && step.sub === "monitoring") {
    return activity.lastRun ? { state: "done", at: activity.lastRun.at } : { state: "idle", at: null };
  }
  return null;
}

export function stepState(step: Step, runs: RunManifest[] | null, flow: StewardshipFlow | null, activity?: Activity | null): StepState {
  if (step.runTypes && runs) {
    const mine = runs.filter((r) => step.runTypes!.includes(decisionRunType(r)));
    // Waiting on a person outranks running: that is what the signal colour is for.
    if (!step.reviewedElsewhere && mine.some((r) => waitingCount(r) > 0)) return "wait";
    if (mine.some((r) => ACTIVE_STATUSES.has(r.status))) return "now";
    const latest = mine.sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1))[0];
    if (latest?.status === "failed") return "failed";
    if (mine.some((r) => DONE.has(r.status))) return "done";
  }
  if (step.stage && openCount(flow?.stages.find((s) => s.id === step.stage)) > 0) return "wait";
  return stepActivity(step, activity)?.state ?? "idle";
}

const RANK: StepState[] = ["wait", "now", "failed", "done", "idle"];
/** A process's one state: the most urgent of its steps'. */
export const processState = (p: Process, runs: RunManifest[] | null, flow: StewardshipFlow | null, activity?: Activity | null): StepState => {
  const states = p.steps.map((s) => stepState(s, runs, flow, activity));
  return RANK.find((r) => states.includes(r)) ?? "idle";
};

/** A process's track: `reached` is the last done step (-1 if none); `runInto[i]` marks a running step right after
 * the reached part (or a running first step), whose incoming connector is drawn in the running colour. */
export function flowTrack(states: StepState[]): { reached: number; runInto: boolean[] } {
  const reached = states.lastIndexOf("done");
  return { reached, runInto: states.map((s, i) => s === "now" && i <= reached + 1) };
}

type Waiting = { review: number; decisions: number; ballots: number; total: number };
const counted = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const sane = (w: Waiting) =>
  [w.review, w.decisions, w.ballots, w.total].every((n) => Number.isInteger(n) && n >= 0) && w.total === w.review + w.decisions + w.ballots;

/** The Review Queue's note on what waits elsewhere: stewardship decisions and ballots. */
export const alsoWaiting = (w: Waiting): { text: string; href: string }[] =>
  sane(w)
    ? [
        { n: w.decisions, one: "stewardship decision", many: "stewardship decisions", place: "Review Queue", href: "#/stewardship/review" },
        { n: w.ballots, one: "ballot", many: "ballots", place: "ProxyBeacon", href: "#/proxybeacon/ballots" },
      ]
        .filter((p) => p.n > 0)
        .map((p) => ({ text: `${counted(p.n, p.one, p.many)} also ${p.n === 1 ? "waits" : "wait"}, in ${p.place} →`, href: p.href }))
    : [];

export type StepSeg = StepState | "planned" | "unknown";
/** A process's step rail: one segment per step, in step order. A planned step is `planned`; before the runs have
 * loaded every other step is `unknown`. */
export const stepRail = (p: Process, runs: RunManifest[] | null, flow: StewardshipFlow | null, activity?: Activity | null): StepSeg[] =>
  p.steps.map((s) => (s.planned ? "planned" : runs ? stepState(s, runs, flow, activity) : "unknown"));

/** "c of m" under a running step: `completed_count` of `company_count` of the most recently updated running or pending
 * run among the step's run types. Null without one, or when `m` is 0. */
export function stepCount(step: Step, runs: RunManifest[] | null): string | null {
  if (!step.runTypes || !runs) return null;
  const r = runs
    .filter((x) => ACTIVE_STATUSES.has(x.status) && step.runTypes!.includes(decisionRunType(x)))
    .sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1))[0];
  return r && r.company_count > 0 ? `${r.completed_count} of ${r.company_count}` : null;
}

export type StatusTone = StepState;
/** One line under a step's title: what waits on a person first, then the run state. */
export function stepStatusLine(state: StepState, waiting: number, decisions: number, lastUpdated: string | null, locale?: string): { text: string; tone: StatusTone } {
  if (waiting > 0) return { text: `${waiting} waiting on you`, tone: "wait" };
  if (decisions > 0) return { text: `${decisions} decision${decisions === 1 ? "" : "s"} open`, tone: "wait" };
  if (state === "now") return { text: "Running", tone: "now" };
  if (state === "failed") return { text: "Last run failed", tone: "failed" };
  if (state === "done" && lastUpdated) {
    const d = new Date(lastUpdated).toLocaleDateString(locale, { day: "numeric", month: "short", timeZone: "UTC" });
    return { text: `Done · ${d}`, tone: "done" };
  }
  return { text: "No runs yet", tone: "idle" };
}

