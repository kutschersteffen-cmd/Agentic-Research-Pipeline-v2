import { frameworkIdIn, frameworkPath, frameworkStepIn, FRAMEWORK_STEPS } from "../../lib/frameworkSteps";
import { type ScreenDotState } from "../../lib/workbenchGuidance";
import { DotStepper } from "./DotStepper";
import { WorkspaceScreenLinks } from "./ListPane";

/** Design Studio's list pane: the workspace's screens, and under Frameworks the vertical dot stepper of the framework being
 * drafted (spec workbench-shell 3.6); a step not open is outlined, as in the other workspaces. The step is in the address (`lib/frameworkSteps.ts`), so each step is a link. */
export function DesignStudioList({ hash, onPick, statusDots }: { hash: string; onPick: () => void; statusDots?: Record<string, ScreenDotState> }) {
  const id = frameworkIdIn(hash);
  const at = frameworkStepIn(hash.replace(/^#/, "")) ?? 0;
  return (
    <aside className="wb-list" aria-label="Design Studio" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2><a href="#/transitionIntel">Design Studio</a></h2>
        <WorkspaceScreenLinks
          workspace="transitionIntel"
          hash={hash}
          statusDots={statusDots}
          underHref="#/transition/frameworks"
          underToggleLabel={{ collapse: "Collapse framework steps", expand: "Expand framework steps" }}
          underContent={id ? (
            <div className="wb-flow-nest">
              <DotStepper
                steps={FRAMEWORK_STEPS.map((label, i) => ({ label, href: `#${frameworkPath(id === "new" ? null : id, i)}`, state: i === at ? "now" : "idle" }))}
              />
            </div>
          ) : undefined}
        />
      </div>
    </aside>
  );
}
