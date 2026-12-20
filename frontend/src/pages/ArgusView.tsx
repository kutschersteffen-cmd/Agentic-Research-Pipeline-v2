import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ScreenHead } from "../components/argus/ScreenHead";
import { useRunSelection } from "../components/argus/RunPanel";
import { ARGUS_RUN_TYPES } from "../lib/argusStart";
import { listedRuns } from "../components/workbench/RunsList";
import { useShowPanel } from "../lib/contextPanel";
import { activatable } from "../lib/activatable";
import { runTypeLabel, when } from "../lib/runs";
import { isActive, runPercent } from "../lib/runTrace";
import { runListQuery } from "../lib/sharedQueries";

type StatusFilter = "all" | "running" | "failed" | "completed";

/** `#/argus[?run=<id>]`: dense Argus command center with status filters, direct Glasbox jump, and run details in the panel. */
export function ArgusView({ search }: { search: string }) {
  const [filter, setFilter] = useState<StatusFilter>("all");
  const list = useQuery(runListQuery);
  const runs = listedRuns(list.data ?? []);
  const activeCount = runs.filter((r) => isActive(r)).length;
  const failedCount = runs.filter((r) => r.status === "failed").length;
  const doneCount = runs.filter((r) => r.status === "completed").length;
  const visible = runs.filter((r) =>
    filter === "all" ? true
      : filter === "running" ? isActive(r)
        : r.status === filter,
  );
  const wanted = new URLSearchParams(search).get("run");
  const chosen = visible.find((r) => r.run_id === wanted) ?? runs.find((r) => r.run_id === wanted) ?? visible[0] ?? null;
  useRunSelection(chosen);
  const showPanel = useShowPanel(); // closed until a run is picked

  return (
    <section className="scr">
      <ScreenHead screen="Argus View" crumbs="Runs">
        <a className="button-link" href="#/argus/new">Start extraction</a>
        <a className="btn-ghost" href="#/argus/glasbox">Glasbox</a>
        <a className="btn-ghost" href="#/argus/settings">Settings</a>
        <a className="btn-ghost" href="#/backgroundAgents">Background Agents</a>
      </ScreenHead>
      <div className="ag-pd-intro">
        <div>
          <h2>Extraction Runs &amp; Active Studies</h2>
          <p>Monitor live pipelines, inspect Glasbox telemetry, or launch a new evidence-grounded extraction.</p>
        </div>
      </div>
      <div className="wb-chips" role="group" aria-label="Filter runs by status">
        {([["all", `All (${runs.length})`], ["running", `Running (${activeCount})`], ["failed", `Failed (${failedCount})`], ["completed", `Completed (${doneCount})`]] as [StatusFilter, string][]).map(([id, text]) => (
          <button key={id} type="button" className="wb-chip-button" aria-pressed={filter === id} onClick={() => setFilter(id)}>{text}</button>
        ))}
      </div>
      {list.isError && <p className="error-text" role="alert">Runs could not be loaded: {list.error.message}.</p>}
      <div className="wb-scroll" role="region" aria-label="Runs" tabIndex={0}>
        <table className="plain-table">
          <thead>
            <tr><th scope="col">Run</th><th scope="col">Type</th><th scope="col">Status</th><th scope="col">Progress</th><th scope="col">Started</th><th scope="col"><span className="visually-hidden">Open</span></th></tr>
          </thead>
          <tbody>
            {visible.map((r) => (
              <tr key={r.run_id} aria-selected={r === chosen} {...activatable(() => { window.location.hash = `#/argus?run=${encodeURIComponent(r.run_id)}`; showPanel(); })}>
                <td className="mono">{r.run_id}</td>
                <td>{runTypeLabel(r.run_type)}</td>
                <td><span className={`status-pill status-${r.status}`}>{r.status.replace(/_/g, " ")}</span></td>
                <td className="mono">{r.completed_count + r.failed_count}/{r.company_count} · {runPercent(r)}%</td>
                <td className="mono">{when(r.created_at)}</td>
                <td>
                  {ARGUS_RUN_TYPES.includes(r.run_type) && (
                    <>
                      <a href={`#/argus/glasbox/${encodeURIComponent(r.run_id)}`} onClick={(e) => e.stopPropagation()} aria-label={`Glasbox ${r.run_id}`}>Glasbox</a>
                      {" · "}
                      <a href={`#/argus/run/${encodeURIComponent(r.run_id)}`} onClick={(e) => e.stopPropagation()} aria-label={`Open run ${r.run_id}`}>Open</a>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {list.isSuccess && visible.length === 0 && <p className="scr-empty">No runs yet.</p>}
      </div>
    </section>
  );
}
