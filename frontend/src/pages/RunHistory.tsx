import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ScreenHead } from "../components/argus/ScreenHead";
import { useRunSelection } from "../components/argus/RunPanel";
import { useOpenPanel } from "../lib/useOpenPanel";
import { activatable } from "../lib/activatable";
import { label } from "../lib/argusStart";
import { isTrialRun, resumableFailedRuns, RUN_TYPE_LABEL, runTypeLabel, TRIAL_TITLE, when } from "../lib/runs";
import { dollars } from "../lib/runReview";
import { runListQuery } from "../lib/sharedQueries";
import { useResume } from "../lib/useResume";
import { WorkButton } from "../components/WorkButton";

const ALL = "All"; // the select reads "All" as its text and its value

/** `#/argus/runs[?run=<id>]`: every run in one table, the chosen one with all its details in the panel's `Run` tab (spec research-workbench, slice 5). */
export function RunHistory({ search }: { search: string }) {
  const [filter, setFilter] = useState<string>(ALL);
  const { busyId, error: resumeError, summary, resumeAll } = useResume();
  const list = useQuery(runListQuery);
  const runs = useMemo(() => (filter !== ALL ? (list.data ?? []).filter((r) => r.run_type === filter) : (list.data ?? [])), [list.data, filter]);
  const wanted = new URLSearchParams(search).get("run");
  const chosen = runs.find((r) => r.run_id === wanted) ?? null;
  useRunSelection(chosen, true);
  const showPanel = useOpenPanel(!!chosen, "run"); // below 1101 px the panel opens once with a run in the address and on a click on a row
  const resumable = resumableFailedRuns(runs);
  const totalCost = runs.reduce((sum, r) => sum + (r.estimated_cost_usd ?? 0), 0);
  const shownError = list.error ? `Runs could not be loaded: ${list.error.message}.` : resumeError?.message;

  return (
    <section className="scr">
      <ScreenHead title="Run history" />
      <div className="toolbar">
        <label className="field-label inline-label">
          Run type
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value={ALL}>All</option>
            {Object.entries(RUN_TYPE_LABEL).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </label>
        <WorkButton className="secondary" onClick={() => list.refetch()}>Refresh</WorkButton>
        {resumable.length > 0 && (
          <button className="secondary" disabled={busyId !== null} aria-busy={busyId !== null} onClick={() => void resumeAll(resumable.map((r) => r.run_id), async () => { await list.refetch(); })}>
            Resume all failed ({resumable.length})
          </button>
        )}
        <span className="muted">
          {list.isPending ? <span className="loading">Loading…</span> : <>{runs.length} {runs.length === 1 ? "run" : "runs"} · estimated spend <span className="mono">{dollars(totalCost)}</span></>}
        </span>
      </div>
      {shownError && <p className="error-text" role="alert">{shownError}</p>}
      {summary && <p role="alert">{summary}</p>}
      <div className="wb-scroll wb-fixed" role="region" aria-label="Runs" tabIndex={0}>
        <table className="plain-table phone-rows">
          <thead>
            <tr>
              <th scope="col">Run</th><th scope="col">Created</th><th scope="col">Type</th><th scope="col">Status</th><th scope="col">Progress</th>
              <th scope="col">Awaiting decision</th><th scope="col">Cost</th><th scope="col">Run ID</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.run_id} aria-selected={r === chosen} {...activatable(() => { window.location.hash = `#/argus/runs?run=${encodeURIComponent(r.run_id)}`; showPanel(); })}>
                <td className="run-name">{label(r)}</td>
                <td className="mono">{when(r.created_at)}</td>
                <td className="run-type">{runTypeLabel(r.run_type)}</td>
                <td>
                  <span className={`status-pill status-${r.status}`}>{r.status.replace(/_/g, " ")}</span>
                  {r.params?.batch === true && " · batch"}
                  {isTrialRun(r) && <span title={TRIAL_TITLE}> · trial</span>}
                </td>
                <td className="mono" data-label="Progress">{r.completed_count}/{r.company_count}{r.failed_count > 0 && ` · ${r.failed_count} failed`}</td>
                <td className="mono" data-label="Awaiting decision">{r.review_count}</td>
                <td className="mono" data-label="Cost">{dollars(r.estimated_cost_usd)}</td>
                <td className="mono muted run-id" data-wide title={r.run_id}>{r.run_id}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {list.isSuccess && runs.length === 0 && <p className="scr-empty">No runs{filter !== ALL ? " of this type" : ""} yet.</p>}
      </div>
    </section>
  );
}
