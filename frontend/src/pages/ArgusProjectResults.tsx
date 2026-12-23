import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useCanEdit } from "../features/argus/projects/useCanEdit";
import { useContextSelection, useShowPanel, type PanelSelection } from "../lib/contextPanel";
import { cellText } from "../lib/argusLedger";
import { projectApi, projectHref, projectResultsQuery } from "../lib/argusProjects";
import { useListSearch } from "../lib/useListSearch";
import type { Project, ProjectResults } from "../types";

type ResultCell = ProjectResults["rows"][number]["values"][string];

/** The add-on a results query key was made for (see `projectKeys.results`: the add-on comes before `sector:<id>`). */
const keyAddon = (key: readonly unknown[]) => (typeof key[4] === "string" && !key[4].startsWith("sector:") ? key[4] : undefined);

type Picked = { company: string; field: string; cell: ResultCell };

/** What the cell says; a value a person confirmed as missing is not open any more. */
const shownText = (cell: ResultCell) => (cell.value === null && cell.status === "not_disclosed" ? "not disclosed" : cellText(cell.value, cell.unit));

/** `#/argus/projects/<id>/results`: the project's companies by the fields of its own schema (or an add-on's), each cell with the schema version it was checked under. */
export function ArgusProjectResults({ project, search = "" }: { project: Project; search?: string }) {
  // The add-on and the sector are in the address, so a reload or a shared link keeps both.
  const params = new URLSearchParams(search);
  const chosenAddon = params.get("addon") || undefined;
  // An add-on that was removed meanwhile falls back to the main schema, and its sector goes with it.
  const addon = project.addons.some((a) => a.addon_id === chosenAddon) ? chosenAddon : undefined;
  const sector = chosenAddon && !addon ? undefined : params.get("sector") || undefined;
  const go = (to: { addon?: string; sector?: string }) => {
    const query = new URLSearchParams();
    if (params.has("view")) query.set("view", params.get("view")!); // a project with views of its own keeps the one it shows
    if (to.addon) query.set("addon", to.addon);
    if (to.sector) query.set("sector", to.sector);
    window.location.hash = `${projectHref(project.project_id, "results")}${query.size ? `?${query}` : ""}`;
  };
  const results = useQuery({
    ...projectResultsQuery(project.project_id, addon, sector),
    // The Sector select stays while another sector loads; another schema's table never stands in.
    placeholderData: (previous, previousQuery) => (previousQuery && keyAddon(previousQuery.queryKey) === addon ? previous : undefined),
  });
  const exportCsv = useMutation({ mutationFn: () => projectApi.downloadCsv(project.project_id, addon, sector) });
  const [picked, setPicked] = useState<Picked | null>(null);
  const switchTo = (id: string | undefined) => { setPicked(null); go({ addon: id }); };
  const canEdit = useCanEdit();
  const showPanel = useShowPanel();
  const data = results.data;
  const { shown, search: companySearch } = useListSearch(data?.rows ?? [], (r) => r.name, "Search companies");
  const hasValues = !!data?.rows.some((r) => Object.keys(r.values).length > 0);

  const selection = useMemo<PanelSelection | null>(() => picked ? {
    title: `${picked.company} · ${picked.field}`,
    detail: `Schema version ${picked.cell.schema_version}`,
    tabs: {},
    panes: [{
      id: "value",
      label: "Value",
      content: (
        <dl className="aprj-facts">
          <dt>Value</dt><dd className="mono">{shownText(picked.cell)}{picked.cell.unit && picked.cell.value !== null ? ` ${picked.cell.unit}` : ""}</dd>
          <dt>Schema version</dt><dd className="mono">{picked.cell.schema_version}</dd>
          <dt>Status</dt><dd>{picked.cell.needs_review ? "Needs review" : picked.cell.status.replace(/_/g, " ")}</dd>
        </dl>
      ),
    }],
  } : null, [picked]);
  useContextSelection(selection);

  if (!project.schema_ref) return <p className="scr-empty">This project has no schema yet. Copy one first.</p>;
  const hasRows = !!data && data.rows.length > 0;
  return (
    <div className="aprj-body">
      <div className="aprj-results-head">
        {project.addons.length > 0 && (
          <div className="wb-chips" role="group" aria-label="Schema">
            <button type="button" className="wb-chip-button" aria-pressed={!addon} onClick={() => switchTo(undefined)}>Main schema</button>
            {project.addons.map((a) => (
              <button key={a.addon_id} type="button" className="wb-chip-button" aria-pressed={addon === a.addon_id} onClick={() => switchTo(a.addon_id)}>{a.label}</button>
            ))}
          </div>
        )}
        {!!data?.sectors.length && (
          <label className="aprj-sector">
            <span className="muted">Sector</span>
            <select value={sector ?? ""} onChange={(e) => { setPicked(null); go({ addon, sector: e.target.value }); }}>
              <option value="">All sectors</option>
              {data.sectors.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
        )}
        {data?.year != null && <p className="muted aprj-year">Year <span className="mono">{data.year}</span></p>}
        <div className="scr-actions">
          {hasValues && canEdit && <a className="button-link" href={projectHref(project.project_id, "results/handover")}>Hand over dataset</a>}
          {hasRows && <a className="btn-ghost" href={`#/reports?report=project-results&project=${encodeURIComponent(project.project_id)}${addon ? `&addon=${encodeURIComponent(addon)}` : ""}${sector ? `&sector=${encodeURIComponent(sector)}` : ""}`}>Export report</a>}
          {hasRows && <button type="button" className="btn-ghost" disabled={exportCsv.isPending} aria-busy={exportCsv.isPending} onClick={() => exportCsv.mutate()}>Export CSV</button>}
        </div>
      </div>
      {exportCsv.isError && <p className="error-text" role="alert">The file could not be downloaded: {exportCsv.error.message}.</p>}
      {results.isError && <p className="error-text" role="alert">The results could not be loaded: {results.error.message}.</p>}
      {!data && !results.isError && <p className="muted loading" role="status">Loading…</p>}
      {data && !hasRows && <p className="scr-empty">{sector ? "No company of this project has this sector." : "This project has no companies yet. Choose them in Setup."}</p>}
      {data && hasRows && (
        <>
          {!hasValues && <p className="scr-empty">No values yet. They appear once a run has read them and a person has decided the open ones.</p>}
          <div>
          {companySearch}
          <div className="wb-scroll aprj-results" role="region" aria-label="Results" tabIndex={0}>
            <table className="plain-table">
              <thead>
                <tr>
                  <th scope="col">Company</th>
                  {data.fields.map((f) => <th key={f.field_id} scope="col" title={f.name}>{f.name}{f.unit && <small> {f.unit}</small>}</th>)}
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.company_id}>
                    <th scope="row">{r.name}</th>
                    {data.fields.map((f) => {
                      const cell = r.values[f.field_id];
                      if (!cell) return <td key={f.field_id} className="aprj-cell aprj-none">–</td>;
                      const pick = () => { setPicked({ company: r.name, field: f.name, cell }); showPanel(); };
                      return (
                        <td key={f.field_id} className="aprj-cell" data-needs-review={cell.needs_review ? "true" : undefined} title={`Schema version ${cell.schema_version}`}>
                          <button type="button" className="aprj-cell-button" aria-pressed={picked?.cell === cell} onClick={pick}>
                            <span className="mono">{shownText(cell)}</span>
                            {cell.unit && cell.unit !== f.unit && <small> {cell.unit}</small>}
                            {cell.needs_review && <span className="visually-hidden"> needs review</span>}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </div>
        </>
      )}
    </div>
  );
}
