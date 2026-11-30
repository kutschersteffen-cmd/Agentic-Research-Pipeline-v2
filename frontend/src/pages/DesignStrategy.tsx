import { WORKSPACES } from "../lib/processes";
import { ProcessFlow, useActivity, useHouseFlow, useRuns } from "./ProcessHub";

const DESIGN = WORKSPACES.find((w) => w.id === "rdLab")!.processes.find((p) => p.id === "thematic")!;

/** R&D Lab · Build a thematic universe: the flow from an idea (a theme or a research paper) to a portfolio you can report on. */
export function DesignStrategy() {
  const { runs } = useRuns();
  const { flow } = useHouseFlow();
  const activity = useActivity();
  return (
    <div className="page">
      <h1>Build a thematic universe</h1>
      <p className="help-text">From an idea to a portfolio you can report on.</p>
      <div className="toolbar">
        <a className="button-link" href="#/themes">Start from a theme</a>
      </div>
      <ProcessFlow p={DESIGN} runs={runs} flow={flow} activity={activity} foldable={false} />
    </div>
  );
}
