import { useContext } from "react";
import { useQuery } from "@tanstack/react-query";
import { ScreenHead } from "../components/argus/ScreenHead";
import { useRunSelection } from "../components/argus/RunPanel";
import { ARGUS_RUN_TYPES } from "../lib/argusStart";
import { listedRuns } from "../components/workbench/RunsList";
import { PanelShowContext } from "../lib/contextPanel";
import { activatable } from "../lib/activatable";
import { runTypeLabel, when } from "../lib/runs";
import { runPercent } from "../lib/runTrace";
import { runListQuery } from "../lib/sharedQueries";

/** `#/argus[?run=<id>]`: the runs in one dense table, the chosen one in the panel (spec research-workbench, slice 5). The chosen run is the one
 * in the address, else the first running run, else the newest. */
export function ArgusView({ search }: { search: string }) {
  const showPanel = useContext(PanelShowContext); // a click on a row opens the panel that shows it
  const list = useQuery(runListQuery);
  const runs = listedRuns(list.data ?? []);
  const wanted = new URLSearchParams(search).get("run");
  const chosen = runs.find((r) => r.run_id === wanted) ?? runs[0] ?? null;
  useRunSelection(chosen);
  return (
    <section className="scr">
      <ScreenHead screen="Argus View" crumbs="Runs">
        <a className="button-link" href="#/argus/new">Start extraction</a>
      </ScreenHead>
      {list.isError && <p className="error-text" role="alert">Runs could not be loaded: {list.error.message}.</p>}
      <div className="wb-scroll" role="region" aria-label="Runs" tabIndex={0}>
        <table className="plain-table">
          <thead>
            <tr><th scope="col">Run</th><th scope="col">Type</th><th scope="col">Status</th><th scope="col">Progress</th><th scope="col">Started</th><th scope="col"><span className="visually-hidden">Open</span></th></tr>
          </thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.run_id} aria-selected={r === chosen} {...activatable(() => { window.location.hash = `#/argus?run=${encodeURIComponent(r.run_id)}`; showPanel("Run"); })}>
                <td className="mono">{r.run_id}</td>
                <td>{runTypeLabel(r.run_type)}</td>
                <td><span className={`status-pill status-${r.status}`}>{r.status.replace(/_/g, " ")}</span></td>
                <td className="mono">{r.completed_count + r.failed_count}/{r.company_count} · {runPercent(r)}%</td>
                <td className="mono">{when(r.created_at)}</td>
                <td>{ARGUS_RUN_TYPES.includes(r.run_type) && <a href={`#/argus/run/${encodeURIComponent(r.run_id)}`} onClick={(e) => e.stopPropagation()} aria-label={`Open run ${r.run_id}`}>Open</a>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {list.isSuccess && runs.length === 0 && <p className="scr-empty">No runs yet.</p>}
      </div>
    </section>
  );
}
