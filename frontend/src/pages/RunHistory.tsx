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
import { useOpenInRun } from "../lib/useInbox";
import { useResume } from "../lib/useResume";
import { WorkButton } from "../components/WorkButton";
import { StatusPill } from "../components/StatusPill";
import { Icon, RunIcon } from "../components/Icon";
import { LoadError } from "../components/LoadError";
import { GAP } from "../lib/gap";

const ALL = "All"; // the select reads "All" as its text and its value

/** `#/argus/runs[?run=<id>]`: every run in one table, the chosen one with all its details in the panel's `Run` tab (spec research-workbench, slice 5). */
export function RunHistory({ search }: { search: string }) {
  const [filter, setFilter] = useState<string>(ALL);
  const { busyId, error: resumeError, summary, resumeAll } = useResume();
  const list = useQuery(runListQuery);
  const openInRun = useOpenInRun();
  const runs = useMemo(() => (filter !== ALL ? (list.data ?? []).filter((r) => r.run_type === filter) : (list.data ?? [])), [list.data, filter]);
  const wanted = new URLSearchParams(search).get("run");
  const chosen = runs.find((r) => r.run_id === wanted) ?? null;
  useRunSelection(chosen, true);
  const showPanel = useOpenPanel(!!chosen, "run"); // below 1101 px the panel opens once with a run in the address and on a click on a row
  const resumable = resumableFailedRuns(runs);
  const totalCost = runs.reduce((sum, r) => sum + (r.estimated_cost_usd ?? 0), 0);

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
        <WorkButton className="secondary" onClick={() => list.refetch()}><Icon name="Refresh" />Refresh</WorkButton>
        {resumable.length > 0 && (
          <button className="secondary" disabled={busyId !== null} aria-busy={busyId !== null} onClick={() => void resumeAll(resumable.map((r) => r.run_id), async () => { await list.refetch(); })}>
            Resume all failed ({resumable.length})
          </button>
        )}
        <span className="muted">
          {list.isPending ? <span className="loading">Loading…</span> : list.data && <>{runs.length} {runs.length === 1 ? "run" : "runs"}{GAP}estimated spend <span className="mono">{dollars(totalCost)}</span></>}
        </span>
      </div>
      {list.isError && <LoadError what="Runs" error={list.error} />}
      {resumeError && <p className="error-text" role="alert">{resumeError.message}</p>}
      {summary && <p role="alert">{summary}</p>}
      <div className="wb-scroll wb-fixed" role="region" aria-label="Runs" tabIndex={0}>
        <table className="plain-table phone-rows">
          <thead>
            <tr>
              <th scope="col">Run</th><th scope="col">Created</th><th scope="col">Type</th><th scope="col">Status</th><th scope="col" className="r">Progress</th>
              <th scope="col" className="r">Awaiting decision</th><th scope="col" className="r">Cost</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((r) => {
              const open = openInRun(r.run_id);
              return (
              <tr key={r.run_id} data-run={r.run_id} aria-selected={r === chosen} {...activatable(() => { window.location.hash = `#/argus/runs?run=${encodeURIComponent(r.run_id)}`; showPanel(); })}>
                <td className="run-name">{label(r)}</td>
                <td className="mono">{when(r.created_at)}</td>
                <td className="run-type"><RunIcon type={r.run_type} />{runTypeLabel(r.run_type)}</td>
                <td>
                  <StatusPill status={r.status} />
                  {r.params?.batch === true && `${GAP}batch`}
                  {isTrialRun(r) && <span title={TRIAL_TITLE}>{GAP}trial</span>}
                </td>
                <td className="mono r" data-label="Progress">{r.company_count > 0 ? `${r.completed_count}/${r.company_count}` : "no items"}{r.failed_count > 0 && `${GAP}${r.failed_count} failed`}</td>
                <td className={open ? "mono r run-open" : "mono r"} data-label="Awaiting decision">{open ?? "—"}</td>
                <td className="mono r" data-label="Cost">{dollars(r.estimated_cost_usd)}</td>
              </tr>
              );
            })}
          </tbody>
        </table>
        {list.isSuccess && runs.length === 0 && <p className="scr-empty">No runs{filter !== ALL ? " of this type" : ""} yet.</p>}
      </div>
    </section>
  );
}
