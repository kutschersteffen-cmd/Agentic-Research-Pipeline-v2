import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Accuracy } from "../features/argus/projects/Accuracy";
import { FinalCheck } from "../features/argus/projects/FinalCheck";
import { Findings } from "../features/argus/projects/Findings";
import { Missing } from "../features/argus/projects/Missing";
import { SchemaCheck } from "../features/argus/projects/SchemaCheck";
import { Tries } from "../features/argus/projects/Tries";
import { useCanEdit } from "../features/argus/projects/useCanEdit";
import { errorDetail } from "../lib/barrier";
import { latestCalibrationQuery, projectApi, projectHref, projectKeys, projectResultsQuery } from "../lib/argusProjects";
import { when } from "../lib/runs";
import type { Calibration, CalibrationStatus, Project } from "../types";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";

const POLL_MS = 3000;

/** Below the number of reviewed values an analysis needs: how many there are. */
function NotEnough({ project, status }: { project: Project; status: CalibrationStatus }) {
  return (
    <section aria-labelledby="aprj-cal-few">
      <h2 id="aprj-cal-few" className="aprj-sub">Not enough decisions yet</h2>
      <p>{status.reviewed} of {status.needed} reviewed values</p>
      <span className="aprj-bar" aria-hidden="true"><i data-kind="approved" style={{ width: `${Math.min(100, (100 * status.reviewed) / status.needed)}%` }} /></span>
      <p><a href={projectHref(project.project_id, "review")}>Open Review</a></p>
    </section>
  );
}

/** The share of each run's values that went to a person, oldest run first. */
function ReviewShares({ runs }: { runs: CalibrationStatus["runs"] }) {
  return (
    <section aria-labelledby="aprj-cal-shares">
      <h2 id="aprj-cal-shares" className="aprj-sub">Values sent to review per run</h2>
      <div className="wb-scroll" role="group" aria-label="Share per run, newest last" tabIndex={0}>
        <dl className="aprj-bars">
          {runs.map((r) => (
            <div key={r.run_id}>
              <dt className="mono">{when(r.created_at)}</dt>
              <dd><span className="aprj-bar" aria-hidden="true"><i data-kind="none" style={{ width: `${r.share_pct}%` }} /></span><span className="mono" title={`${r.review} of ${r.values} values`}>{r.share_pct} %</span></dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}

/** `#/argus/projects/<id>/calibration`: what the project's reviewed values suggest changing in its rules. A proposal is tried in the workbench and adopted by a person; the findings book shows the rules the agent put live itself. */
export function ArgusProjectCalibration({ project }: { project: Project }) {
  const queryClient = useQueryClient();
  const id = project.project_id;
  const canEdit = useCanEdit();
  const stats = useQuery({ queryKey: projectKeys.calibrationStatus(id), queryFn: () => projectApi.calibrationStatus(id), staleTime: 0 });
  const latest = useQuery(latestCalibrationQuery(id));
  const names = useQuery({ ...projectResultsQuery(id), enabled: !!project.schema_ref }).data?.fields;
  const [cid, setCid] = useState<string | null>(null);
  const [wording, setWording] = useState(false);

  const start = useMutation({ mutationFn: () => projectApi.startCalibration(id, wording), onSuccess: (r) => setCid(r.calibration_id) });
  const running = useQuery({
    queryKey: [...projectKeys.calibration(id), cid ?? ""],
    queryFn: () => projectApi.calibration(id, cid!),
    enabled: !!cid,
    staleTime: 0,
    refetchInterval: (q) => (q.state.data && q.state.data.status !== "running" ? false : POLL_MS),
  });
  const status = running.data?.status ?? (cid ? "running" : null);
  // A finished analysis becomes the newest one the page shows.
  const finished = running.data?.status === "done" ? running.data : null;
  const shown: Calibration | null | undefined = finished ?? latest.data;
  const finishedId = finished?.calibration_id;
  useEffect(() => {
    if (!finishedId) return;
    void queryClient.invalidateQueries({ queryKey: projectKeys.calibration(id), exact: true });
    void queryClient.invalidateQueries({ queryKey: projectKeys.findings(id) });
    void queryClient.invalidateQueries({ queryKey: projectKeys.one(id), exact: true }); // a learned rule moves the schema
  }, [finishedId, id, queryClient]);

  const fieldName = (fieldId: string) => (fieldId === "" ? "Tools" : names?.find((f) => f.field_id === fieldId)?.name ?? fieldId);
  const busy = start.isPending || status === "running";

  if (!project.schema_ref) return <div className="aprj-body"><Missing project={project} what="This project has no schema yet." /></div>;
  const enough = !!stats.data && (stats.data.reviewed >= stats.data.needed || stats.data.checked > 0);
  return (
    <div className="aprj-body">
      <SchemaCheck project={project} canEdit={canEdit} />
      {stats.isError && <LoadError what="The number of reviewed values" error={stats.error} />}
      {stats.data && !enough && latest.isSuccess && !shown && <NotEnough project={project} status={stats.data} />}
      {(enough || shown) && <p className="muted">The analysis reads this project's reviewed and checked values, says where its runs go wrong and proposes changes to rules, instructions, search terms and tools. By itself it only adds rules that stop more values or read more pages. Everything else waits for a person.</p>}
      {enough && canEdit && (
        <div className="row-actions aprj-save">
          <button type="button" className="primary-button" disabled={busy} aria-busy={busy} onClick={() => start.mutate()}><Icon name="Start" />Run analysis</button>
          {!!stats.data?.checked && <label className="aprj-only"><input type="checkbox" checked={wording} disabled={busy} onChange={(e) => setWording(e.target.checked)} /> Also ask a model for better instructions and search terms (costs money)</label>}
          {start.isError && <span className="error-text" role="alert">{errorDetail(start.error)}</span>}
        </div>
      )}
      {status === "running" && <p className="muted" role="status">The analysis is reading the project's reviewed runs.</p>}
      {status === "failed" && <p className="error-text" role="alert">The analysis failed. Run it again.</p>}
      {running.isError && <LoadError what="The analysis" error={running.error} />}
      {latest.isError && <LoadError what="The last analysis" error={latest.error} />}

      {enough && latest.isSuccess && !shown && status !== "running" && <p className="scr-empty">No analysis yet.</p>}
      {shown?.measured && <Accuracy measured={shown.measured} errors={shown.errors} fieldName={fieldName} />}
      <FinalCheck projectId={id} canEdit={canEdit} />
      <Findings projectId={id} canEdit={canEdit} fieldName={fieldName} />
      {shown && (
        <section aria-labelledby="aprj-cal-proposals">
          <h2 id="aprj-cal-proposals" className="aprj-sub">Proposals</h2>
          <p className="muted">Read {shown.runs_read} {shown.runs_read === 1 ? "run" : "runs"}.{shown.cost_usd > 0 && ` The analysis cost ${shown.cost_usd.toFixed(2)} USD.`}</p>
          {shown.proposals.length === 0 && <p className="scr-empty">No proposals. The reviewed values give no reason to change a rule.</p>}
          {shown.proposals.length > 0 && (
            <div className="wb-scroll" role="region" aria-label="Proposed rule changes" tabIndex={0}>
              <table className="plain-table aprj-proposals">
                <thead>
                  <tr><th scope="col">Proposal and evidence</th><th scope="col"><span className="visually-hidden">Action</span></th></tr>
                </thead>
                <tbody>
                  {shown.proposals.map((p) => (
                    <tr key={p.proposal_id}>
                      <th scope="row">
                        <span className="aprj-prop-field">{fieldName(p.field_id)}:</span> {p.sentence}
                        {p.evidence.map((line, n) => <span key={n} className="aprj-prop-evidence mono">{line}</span>)}
                      </th>
                      <td>
                        {canEdit && <button type="button" className="btn-ghost" onClick={() => { window.location.hash = `${projectHref(id, "workbench")}?proposal=${encodeURIComponent(p.proposal_id)}`; }}>Try in workbench</button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
      <Tries projectId={id} fieldName={fieldName} />
      {!!stats.data?.runs.length && <ReviewShares runs={stats.data.runs} />}
    </div>
  );
}
