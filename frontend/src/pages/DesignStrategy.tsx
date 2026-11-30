import { RdLabHead, WithAsk } from "../components/RdLabHead";
import { WORKSPACES } from "../lib/processes";
import { ProcessFlow, useActivity, useHouseFlow, useRuns } from "./ProcessHub";

const DESIGN = WORKSPACES.find((w) => w.id === "rdLab")!.processes.find((p) => p.id === "thematic")!;

const ASK = ["Which step is waiting on me?", "Which themes have a universe?"];

/** R&D Lab · Build a thematic universe: the flow from an idea (a theme or a research paper) to a portfolio you can report on. */
export function DesignStrategy({ canAsk = false }: { canAsk?: boolean }) {
  const { runs } = useRuns();
  const { flow } = useHouseFlow();
  const activity = useActivity();
  return (
    <div className="page">
      <RdLabHead title="Build a thematic universe" purpose="From an idea to a portfolio you can report on." />
      <WithAsk about="Build a thematic universe" canAsk={canAsk} suggestions={ASK}>
        <div className="toolbar">
          <a className="button-link" href="#/themes">Start from a theme</a>
        </div>
        <ProcessFlow p={DESIGN} runs={runs} flow={flow} activity={activity} foldable={false} />
      </WithAsk>
    </div>
  );
}
