import type { DotStep } from "../components/workbench/DotStepper";
import type { RunManifest } from "../types";
import { STAGES, STAGE_LABEL, type CompanyProgress, type StageStatus } from "./runTrace.ts";

// The steps a run shows as a dot stepper (spec research-workbench, slice 5): from its manifest, or, once its progress is read, its five stages.

const idle = (labels: string[]): DotStep[] => labels.map((label) => ({ label, state: "wait" }));

/** Queued, Running, Review, Done from the manifest alone: what the runs list can show without one request per run.
 * `open`: the items that still wait; until they are counted, every item the run ever sent to review stands in. */
export function runSteps(run: Pick<RunManifest, "status" | "review_count">, open: number | null = null): DotStep[] {
  const steps = idle(["Queued", "Running", "Review", "Done"]);
  const mark = (done: number, now?: number) => steps.forEach((s, i) => (s.state = i < done ? "done" : i === now ? "now" : "wait"));
  if (run.status === "pending") mark(0, 0);
  else if (run.status === "running") mark(1, 1);
  else if (run.status === "completed" || run.status === "partially_completed") {
    if ((open ?? run.review_count) > 0) mark(2, 2);
    else mark(4);
  } else {
    mark(1, 1); // failed or cancelled: it stopped while running, and the step says so
    steps[1].label = run.status === "cancelled" ? "Stopped" : "Failed";
  }
  return steps;
}

const done = (s: StageStatus | undefined) => s === "done" || s === "skipped";

/** Read, Find, Extract, Check, Combine: a stage is done when every company is past it, current while one works in it. */
export function stageSteps(companies: CompanyProgress[]): DotStep[] {
  const first = STAGES.findIndex((s) => !companies.every((c) => done(c.stages[s]?.status)));
  return STAGES.map((s, i) => ({
    label: STAGE_LABEL[s],
    state: first === -1 || i < first ? "done" : i === first && companies.some((c) => c.stages[s]?.status === "running" || done(c.stages[s]?.status)) ? "now" : "wait",
  }));
}
