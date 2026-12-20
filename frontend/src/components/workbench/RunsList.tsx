import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { companiesSummary } from "../../lib/argusStart";
import { runSteps } from "../../lib/runSteps";
import { isActive, newestFirst } from "../../lib/runTrace";
import { runTypeLabel } from "../../lib/runs";
import { runListQuery } from "../../lib/sharedQueries";
import { WORKSPACE_DONE_WHEN, type ScreenDotState } from "../../lib/workbenchGuidance";
import type { RunManifest } from "../../types";
import { DotStepper } from "./DotStepper";
import { WorkspaceScreenLinks } from "./ListPane";

/** Running first, then newest first. */
export const listedRuns = (runs: RunManifest[]): RunManifest[] =>
  [...runs].sort((a, b) => Number(isActive(b)) - Number(isActive(a)) || newestFirst(a, b));

/** `#/argus`'s list pane: all 8 Argus screens at top, followed by collapsible Recent runs and In setup drafts. */
export function RunsList({ selected, onPick, statusDots }: { selected: string | null; onPick: () => void; statusDots?: Record<string, ScreenDotState> }) {
  const [runsOpen, setRunsOpen] = useState(true);
  const runs = useQuery(runListQuery).data ?? [];
  const flows = useQuery({ queryKey: ["argus", "flows"], queryFn: () => api.listArgusFlows() }).data?.flows ?? [];
  const drafts = flows.filter((f) => !f.run_id);
  return (
    <aside className="wb-list" aria-label="Argus View" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2><a href="#/argus">Argus View</a></h2>
        <WorkspaceScreenLinks workspace="argus" hash="#/argus" statusDots={statusDots} />
        <div className="wb-list-row">
          <h3>Recent runs</h3>
          <button
            type="button"
            className="wb-tree-toggle"
            aria-label={runsOpen ? "Collapse recent runs" : "Expand recent runs"}
            aria-expanded={runsOpen}
            onClick={() => setRunsOpen((v) => !v)}
          >
            {runsOpen ? "▾" : "▸"}
          </button>
        </div>
        {runsOpen && (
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
        )}
        {drafts.length > 0 && (
          <>
            <h3>In setup</h3>
            <ul>
              {drafts.map((f) => <li key={f.flow_id}><a href={`#/argus/${encodeURIComponent(f.flow_id)}/1`}>{f.companies.length > 0 ? companiesSummary(f.companies.map((c) => c.name)) : "New extraction"}</a></li>)}
            </ul>
          </>
        )}
      </div>
      <div className="wb-done-when">
        <strong>Done when</strong>
        {WORKSPACE_DONE_WHEN.argus}
      </div>
    </aside>
  );
}
