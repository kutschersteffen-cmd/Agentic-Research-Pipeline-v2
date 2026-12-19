import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { checkHref, flowHref, flowStepOf, reviewHref } from "../../lib/argusFlow";
import { WORKSPACE_DONE_WHEN } from "../../lib/workbenchGuidance";
import { DotStepper, type DotStep } from "./DotStepper";

const SETUP = ["Companies and documents", "Profile", "Check"] as const;
const AFTER = ["Runs", "Review", "Results"] as const;

/** The steps of an Argus flow (spec research-workbench, slice 5), for the list pane: the three setup steps, then the steps after the start,
 * greyed until the flow has a run. `param` is the address's step (`1`, `3`, `check`); `flowId` is null while `#/argus/new` makes the flow. */
export function flowSteps(flowId: string | null, param: string | undefined, runId: string | null): DotStep[] {
  const at = flowStepOf(param);
  const hrefs = flowId ? [flowHref(flowId, 1), flowHref(flowId, 3), checkHref(flowId)] : [];
  const after = runId ? [`#/argus/run/${encodeURIComponent(runId)}`, reviewHref(runId), `#/argus/run/${encodeURIComponent(runId)}`] : [];
  return [
    ...SETUP.map((label, i): DotStep => ({ label, href: hrefs[i], state: i < at ? "done" : i === at ? "now" : "wait" })),
    ...AFTER.map((label, i): DotStep => ({ label, href: after[i], state: runId ? "done" : "wait" })),
  ];
}

/** `#/argus/new` and `#/argus/<flow>/<step>`'s list pane: the flow's steps as a vertical dot stepper. */
export function FlowStepList({ hash, onPick }: { hash: string; onPick: () => void }) {
  const [, second, third] = hash.replace(/^#\/?/, "").split("/");
  const flowId = second && second !== "new" ? decodeURIComponent(second) : null;
  const flow = useQuery({ queryKey: ["argus", "flow", flowId], queryFn: () => api.getArgusFlow(flowId!), enabled: !!flowId, staleTime: 0 });
  return (
    <aside className="wb-list" aria-label="Argus View" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2>Argus View</h2>
        <DotStepper steps={flowSteps(flowId, third, flow.data?.run_id ?? null)} />
      </div>
      <div className="wb-done-when">
        <strong>Done when</strong>
        {WORKSPACE_DONE_WHEN.argus}
      </div>
    </aside>
  );
}
