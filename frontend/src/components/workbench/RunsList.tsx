import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { companiesSummary } from "../../lib/argusStart";
import { runSteps } from "../../lib/runSteps";
import { isActive, newestFirst } from "../../lib/runTrace";
import { runTypeLabel } from "../../lib/runs";
import { runListQuery } from "../../lib/sharedQueries";
import { WORKSPACE_DONE_WHEN } from "../../lib/workbenchGuidance";
import type { RunManifest } from "../../types";
import { DotStepper } from "./DotStepper";

/** Running first, then newest first. */
export const listedRuns = (runs: RunManifest[]): RunManifest[] =>
  [...runs].sort((a, b) => Number(isActive(b)) - Number(isActive(a)) || newestFirst(a, b));

const MORE: [string, string][] = [["#/argus/desk", "Research Desk"], ["#/argus/ratings", "Ratings"], ["#/argus/ledger", "Company ledger"], ["#/argus/settings", "Settings"], ["#/definitions/extraction", "Definitions"]];

/** `#/argus`'s list pane (spec research-workbench, slice 5): the runs, each with its steps in a row, then the extractions still being set up.
 * A run opens in the panel beside the page (`?run=`). `onPick` runs when a link is followed (a phone then shows the page). */
export function RunsList({ selected, onPick }: { selected: string | null; onPick: () => void }) {
  const runs = useQuery(runListQuery).data ?? [];
  const flows = useQuery({ queryKey: ["argus", "flows"], queryFn: () => api.listArgusFlows() }).data?.flows ?? [];
  const drafts = flows.filter((f) => !f.run_id);
  return (
    <aside className="wb-list" aria-label="Argus View" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2>Argus View</h2>
        <ul className="wb-runs">
          {listedRuns(runs).map((r) => (
            <li key={r.run_id}>
              <a href={`#/argus?run=${encodeURIComponent(r.run_id)}`} aria-current={r.run_id === selected ? "true" : undefined}>
                <span className="mono">{r.run_id}</span>
                <small>{runTypeLabel(r.run_type)} · {r.status.replace(/_/g, " ")}</small>
                <DotStepper steps={runSteps(r)} horizontal />
              </a>
            </li>
          ))}
          {runs.length === 0 && <li className="muted">No runs yet.</li>}
        </ul>
        {drafts.length > 0 && (
          <>
            <h3>In setup</h3>
            <ul>
              {drafts.map((f) => <li key={f.flow_id}><a href={`#/argus/${encodeURIComponent(f.flow_id)}/1`}>{f.companies.length > 0 ? companiesSummary(f.companies.map((c) => c.name)) : "New extraction"}</a></li>)}
            </ul>
          </>
        )}
        <h3>More</h3>
        <ul>
          {MORE.map(([href, label]) => <li key={href}><a href={href}>{label}</a></li>)}
        </ul>
      </div>
      <div className="wb-done-when">
        <strong>Done when</strong>
        {WORKSPACE_DONE_WHEN.argus}
      </div>
    </aside>
  );
}
