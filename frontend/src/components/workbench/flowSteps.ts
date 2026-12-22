import { checkHref, flowHref, flowStepOf, reviewHref } from "../../lib/argusFlow";
import type { DotStep } from "./DotStepper";

const SETUP = ["Companies and documents", "Profile", "Check"] as const;
const AFTER = ["Runs", "Review", "Results"] as const;
export type RunStep = (typeof AFTER)[number];

/** The extraction the settings profiles were opened from (`#/argus/settings?flow=<id>`): its steps stay on screen there. */
export const settingsFlow = (parts: string[], search: string): string | null =>
  parts[0] === "argus" && parts[1] === "settings" ? new URLSearchParams(search).get("flow") : null;

/** The steps of an Argus flow (spec research-workbench, slice 5), for Argus's left pane: the three setup steps, then the steps after the start,
 * outlined until the flow has a run (amber is for a person's turn, not for a step not reached). `param` is the address's step (`1`, `3`, `check`); `flowId` is null while `#/argus/new` makes the flow.
 * `after` is the step a page of the flow's run stands for (Glasbox: Runs, the run page: Results); the setup steps are then done. */
export function flowSteps(flowId: string | null, param: string | undefined, runId: string | null, after?: RunStep): DotStep[] {
  const at = after ? SETUP.length : flowStepOf(param);
  const hrefs = flowId ? [flowHref(flowId, 1), flowHref(flowId, 3), checkHref(flowId)] : [];
  const runHrefs = runId ? [`#/argus/glasbox/${encodeURIComponent(runId)}`, reviewHref(runId), `#/argus/run/${encodeURIComponent(runId)}`] : [];
  return [
    ...SETUP.map((label, i): DotStep => ({ label, href: hrefs[i], state: i < at ? "done" : i === at ? "now" : "idle" })),
    ...AFTER.map((label, i): DotStep => ({ label, href: runHrefs[i], state: label === after ? "now" : runId ? "done" : "idle" })),
  ];
}
