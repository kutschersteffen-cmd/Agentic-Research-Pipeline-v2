import { checkHref, flowHref, flowStepOf, reviewHref } from "../../lib/argusFlow";
import type { DotStep } from "./DotStepper";

const SETUP = ["Companies and documents", "Profile", "Check"] as const;
const AFTER = ["Runs", "Review", "Results"] as const;

/** The steps of an Argus flow (spec research-workbench, slice 5), for Argus's left pane: the three setup steps, then the steps after the start,
 * outlined until the flow has a run (amber is for a person's turn, not for a step not reached). `param` is the address's step (`1`, `3`, `check`); `flowId` is null while `#/argus/new` makes the flow. */
export function flowSteps(flowId: string | null, param: string | undefined, runId: string | null): DotStep[] {
  const at = flowStepOf(param);
  const hrefs = flowId ? [flowHref(flowId, 1), flowHref(flowId, 3), checkHref(flowId)] : [];
  const after = runId ? [`#/argus/run/${encodeURIComponent(runId)}`, reviewHref(runId), `#/argus/run/${encodeURIComponent(runId)}`] : [];
  return [
    ...SETUP.map((label, i): DotStep => ({ label, href: hrefs[i], state: i < at ? "done" : i === at ? "now" : "idle" })),
    ...AFTER.map((label, i): DotStep => ({ label, href: after[i], state: runId ? "done" : "idle" })),
  ];
}
