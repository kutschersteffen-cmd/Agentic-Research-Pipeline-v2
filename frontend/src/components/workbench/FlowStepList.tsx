import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { checkHref, flowHref, flowStepOf, reviewHref } from "../../lib/argusFlow";
import { WORKSPACE_DONE_WHEN, type ScreenDotState } from "../../lib/workbenchGuidance";
import { DotStepper, type DotStep } from "./DotStepper";
import { WorkspaceScreenLinks } from "./ListPane";

const SETUP = ["Companies and documents", "Profile", "Check"] as const;
const AFTER = ["Runs", "Review", "Results"] as const;

/** The steps of an Argus flow (spec research-workbench, slice 5), for the list pane: the three setup steps, then the steps after the start,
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

/** `#/argus/new` and `#/argus/<flow>/<step>`'s list pane: all 8 Argus screens with the flow's vertical dot stepper nested under Extraction. */
export function FlowStepList({ hash, onPick, statusDots }: { hash: string; onPick: () => void; statusDots?: Record<string, ScreenDotState> }) {
  const [, second, third] = hash.replace(/^#\/?/, "").split("/");
  const flowId = second && second !== "new" ? decodeURIComponent(second) : null;
  const flow = useQuery({ queryKey: ["argus", "flow", flowId], queryFn: () => api.getArgusFlow(flowId!), enabled: !!flowId, staleTime: 0 });
  return (
    <aside className="wb-list" aria-label="Argus View" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2><a href="#/argus">Argus View</a></h2>
        <WorkspaceScreenLinks
          workspace="argus"
          hash="#/argus/new"
          statusDots={statusDots}
          underHref="#/argus/new"
          underToggleLabel={{ collapse: "Collapse extraction steps", expand: "Expand extraction steps" }}
          underContent={
            <div className="wb-flow-nest">
              <DotStepper steps={flowSteps(flowId, third, flow.data?.run_id ?? null)} />
            </div>
          }
        />
      </div>
      <div className="wb-done-when">
        <strong>Done when</strong>
        {WORKSPACE_DONE_WHEN.argus}
      </div>
    </aside>
  );
}
