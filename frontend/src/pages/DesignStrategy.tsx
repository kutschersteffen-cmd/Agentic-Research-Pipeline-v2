import { useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import { latestThemeRun, universeCounts } from "../lib/radar";
import { WORKSPACES } from "../lib/processes";
import { ProcessFlow, useActivity, useHouseFlow, useRuns } from "./ProcessHub";

const DESIGN = WORKSPACES.find((w) => w.id === "rdLab")!.processes.find((p) => p.id === "thematic")!;

/** R&D Lab · Build a thematic universe: the flow from an idea (a theme or a research paper) to a portfolio you can report on. */
export function DesignStrategy() {
  const { runs } = useRuns();
  const { flow } = useHouseFlow();
  const activity = useActivity();
  const run = latestThemeRun(runs);
  const exposure = useQuery({
    queryKey: ["theme-exposure", run?.run_id],
    queryFn: async () => unwrap(await typedApi.GET("/api/themes/runs/{run_id}/exposure", { params: { path: { run_id: run!.run_id } } })),
    enabled: run !== null,
  });
  const counts = exposure.data ? universeCounts(exposure.data.rows) : null;
  return (
    <div className="page">
      <h1>Build a thematic universe</h1>
      <p className="help-text">From an idea to a portfolio you can report on.</p>
      <div className="toolbar">
        <a className="button-link" href="#/themes">Start from a theme</a>
      </div>
      <ProcessFlow p={DESIGN} runs={runs} flow={flow} activity={activity} foldable={false} />
      {run && counts && (
        <section className="card universe-card" aria-labelledby="universe-result">
          <h2 id="universe-result">What the last step produced</h2>
          <p>{counts.screened} screened · {counts.exposed} exposed · {counts.excluded} excluded · {counts.unclear} unclear</p>
          <a href={`#/review/theme/${encodeURIComponent(run.run_id)}`}>Open the review</a>
        </section>
      )}
    </div>
  );
}
