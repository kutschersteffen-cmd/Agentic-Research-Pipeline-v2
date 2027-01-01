import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { errorDetail } from "../../../lib/barrier";
import { matrixQuery, projectApi, projectHref, projectKeys } from "../../../lib/argusProjects";
import { when } from "../../../lib/runs";
import type { DatasetInfo, Project, ProjectMatrix } from "../../../types";
import { useCanEdit } from "./useCanEdit";
import { Icon } from "../../../components/Icon";
import { apiMessage } from "../../../lib/apiError";
import { GAP } from "../../../lib/gap";

/** How many values of a year go along, and how many stay behind because a person has not decided them. */
function countsOf(matrix: ProjectMatrix | undefined, year: number | null) {
  const of = (...statuses: string[]) => (matrix?.cells ?? []).filter((c) => c.year === year && statuses.includes(c.status)).length;
  const approved = of("approved", "calculated"), notDisclosed = of("not_disclosed");
  // Like the stored version: every field of every company that does not go along, also one no run has read.
  return { approved, notDisclosed, open: matrix ? matrix.companies.length * matrix.fields.length - approved - notDisclosed : 0 };
}

function CountBars({ counts }: { counts: ReturnType<typeof countsOf> }) {
  const total = counts.approved + counts.notDisclosed + counts.open;
  const rows: [string, number, string][] = [["Approved values", counts.approved, "approved"], ["Confirmed as not disclosed", counts.notDisclosed, "none"], ["Still open, left out", counts.open, "open"]];
  return (
    <dl className="aprj-bars">
      {rows.map(([label, n, kind]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd><span className="aprj-bar" aria-hidden="true"><i data-kind={kind} style={{ width: `${total ? (100 * n) / total : 0}%` }} /></span><span className="mono">{n}</span></dd>
        </div>
      ))}
    </dl>
  );
}

function Versions({ project, versions }: { project: Project; versions: DatasetInfo[] }) {
  const download = useMutation({ mutationFn: (version: number) => projectApi.downloadDataset(project.project_id, version) });
  return (
    <section aria-labelledby="aprj-versions">
      <h2 id="aprj-versions" className="aprj-sub">Handed over</h2>
      {download.isError && <p className="error-text" role="alert">The file could not be downloaded: {apiMessage(download.error)}.</p>}
      {versions.length === 0 && <p className="scr-empty">No version yet.</p>}
      {versions.length > 0 && (
        <div className="wb-scroll aprj-list-rows" role="region" aria-label="Dataset versions" tabIndex={0}>
          <table className="data-table stack-on-phone">
            <thead><tr><th scope="col">Dataset</th><th scope="col">Year</th><th scope="col">Values</th><th scope="col">Handed over</th><th scope="col">By</th><th scope="col"><span className="visually-hidden">Export</span></th></tr></thead>
            <tbody>
              {versions.map((d) => (
                <tr key={d.version}>
                  <td data-label="Dataset">Version {d.version}{d.addon_id && <small className="muted">{GAP}{project.addons.find((a) => a.addon_id === d.addon_id)?.label ?? "Add-on"}</small>}</td>
                  <td data-label="Year" className="mono">{d.year}</td>
                  <td data-label="Values" className="mono">{d.counts.approved + d.counts.not_disclosed}</td>
                  <td data-label="Handed over" className="mono">{when(d.created_at)}</td>
                  <td data-label="By">{d.created_by}</td>
                  <td><button type="button" className="btn-ghost" aria-label={`Export CSV of version ${d.version}`} disabled={download.isPending} aria-busy={download.isPending} onClick={() => download.mutate(d.version)}><Icon name="Download" />Export CSV</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** `#/argus/projects/<id>/results/handover`: what a dataset version would hold, and the versions handed over so far. A version never changes. */
export function Handover({ project }: { project: Project }) {
  const id = project.project_id;
  const queryClient = useQueryClient();
  const canEdit = useCanEdit();
  const [addon, setAddon] = useState("");
  const [picked, setPicked] = useState<number | null>(null);
  const matrix = useQuery(matrixQuery(id, addon || undefined));
  const versions = useQuery({ queryKey: projectKeys.datasets(id), queryFn: () => projectApi.datasets(id), staleTime: 0 });
  const years = matrix.data?.years ?? [];
  const year = picked !== null && years.includes(picked) ? picked : (matrix.data?.default_year ?? null);
  const counts = countsOf(matrix.data, year);
  const ref = addon ? project.addons.find((a) => a.addon_id === addon)?.schema_ref : project.schema_ref;
  const nothing = counts.approved + counts.notDisclosed === 0;
  const create = useMutation({
    mutationFn: () => projectApi.createDataset(id, year!, addon || undefined),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: projectKeys.datasets(id) }),
  });
  const next = (versions.data?.[0]?.version ?? 0) + 1;
  const error = matrix.error ?? versions.error;
  return (
    <div className="aprj-body">
      <p className="aprj-back"><a href={projectHref(id, "results")}>← Results</a> <strong>Hand over a dataset</strong></p>
      {error && <p className="error-text" role="alert">{errorDetail(error)}</p>}
      {(matrix.isPending || versions.isPending) && !error && <p className="muted loading" role="status">Loading…</p>}
      {matrix.data && versions.data && (
        <>
          <div className="aprj-copy">
            {project.addons.length > 0 && (
              <label className="field-label">Schema
                <select value={addon} onChange={(e) => { setAddon(e.target.value); setPicked(null); }}>
                  <option value="">Main schema</option>
                  {project.addons.map((a) => <option key={a.addon_id} value={a.addon_id}>{a.label}</option>)}
                </select>
              </label>
            )}
            {years.length > 0 && (
              <label className="field-label">Year
                <select value={String(year ?? "")} onChange={(e) => setPicked(Number(e.target.value))}>{years.map((y) => <option key={y} value={y}>{y}</option>)}</select>
              </label>
            )}
          </div>
          <CountBars counts={counts} />
          <p className="muted">Schema version <span className="mono">{ref?.version ?? "–"}</span>. Each value keeps its page, quote and reviewer. Open values follow with a later version.</p>
          {canEdit && (
            <div className="row-actions">
              <button type="button" className="primary-button" disabled={nothing || create.isPending} aria-busy={create.isPending} onClick={() => create.mutate()}>Hand over</button>
              <span className="muted">{nothing ? "No approved value yet." : `This becomes version ${next}.`}</span>
              {create.data && <span role="status">{create.data.data_hub ? <>In the Data Hub's new state. It counts after the release. <a href="#/release">Open the new state</a></> : "Stored here, but the Data Hub did not take it in."}</span>}
              {create.isError && <span className="error-text" role="alert">{errorDetail(create.error)}</span>}
            </div>
          )}
          <Versions project={project} versions={versions.data} />
        </>
      )}
    </div>
  );
}
