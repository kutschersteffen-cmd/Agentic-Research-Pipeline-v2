import { RdLabHead, WithAsk } from "../components/RdLabHead";
import { useUniverse } from "../lib/useUniverse";
import { WORKSPACES } from "../lib/processes";
import { ProcessFlow, useActivity, useHouseFlow } from "./ProcessHub";
import { useRuns } from "../lib/hubData";
import "../styles/rdLabThemes.css";

const DESIGN = WORKSPACES.find((w) => w.id === "rdLab")!.processes.find((p) => p.id === "thematic")!;

const ASK = ["Which step is waiting on me?", "Which themes have a universe?"];

/** R&D Lab · Build a thematic universe: the flow from an idea (a theme or a research paper) to a portfolio you can report on. */
export function DesignStrategy({ canAsk = false }: { canAsk?: boolean }) {
  const { runs } = useRuns();
  const { flow } = useHouseFlow();
  const activity = useActivity();
  const universe = useUniverse(runs);
  return (
    <div className="page scr-page rdl-universe">
      <RdLabHead title="Build a thematic universe" purpose="From an idea to a portfolio you can report on." actions={<a className="button-link" href="#/themes">Start from a theme</a>} />
      <WithAsk about="Build a thematic universe" canAsk={canAsk} suggestions={ASK}>
        <ProcessFlow p={DESIGN} runs={runs} flow={flow} activity={activity} foldable={false} />
        {universe && (
          <section className="card universe-card" aria-labelledby="universe-result">
            <h2 id="universe-result">What the last step produced</h2>
            <p>{universe.text}</p>
            <a href={`#/review/theme/${encodeURIComponent(universe.run.run_id)}`}>Open the review</a>
          </section>
        )}
      </WithAsk>
    </div>
  );
}
