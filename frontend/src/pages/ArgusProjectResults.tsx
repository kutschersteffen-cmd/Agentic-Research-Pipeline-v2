import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useContextSelection, useShowPanel, type PanelSelection } from "../lib/contextPanel";
import { cellText } from "../lib/argusLedger";
import { projectApi, projectHref, projectResultsQuery } from "../lib/argusProjects";
import type { Project, ProjectResults } from "../types";

type ResultCell = ProjectResults["rows"][number]["values"][string];

type Picked = { company: string; field: string; cell: ResultCell };

/** `#/argus/projects/<id>/results`: the project's companies by the fields of its own schema (or an add-on's), each cell with the schema version it was checked under. */
export function ArgusProjectResults({ project, search = "" }: { project: Project; search?: string }) {
  const [chosenAddon, setAddon] = useState<string | undefined>(undefined);
  // An add-on that was removed meanwhile falls back to the main schema.
  const addon = project.addons.some((a) => a.addon_id === chosenAddon) ? chosenAddon : undefined;
  const sector = new URLSearchParams(search).get("sector") || undefined; // in the address, so a reload keeps it
  const setSector = (id: string) => { window.location.hash = `${projectHref(project.project_id, "results")}${id ? `?sector=${encodeURIComponent(id)}` : ""}`; };
  const results = useQuery(projectResultsQuery(project.project_id, addon, sector));
  const exportCsv = useMutation({ mutationFn: () => projectApi.downloadCsv(project.project_id, addon, sector) });
  const [picked, setPicked] = useState<Picked | null>(null);
  const switchTo = (id: string | undefined) => { setAddon(id); setPicked(null); if (sector) setSector(""); };
  const showPanel = useShowPanel();
  const data = results.data;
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
          <dt>Value</dt><dd className="mono">{cellText(picked.cell.value)}{picked.cell.unit ? ` ${picked.cell.unit}` : ""}</dd>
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
            <select value={sector ?? ""} onChange={(e) => { setPicked(null); setSector(e.target.value); }}>
              <option value="">All sectors</option>
              {data.sectors.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
        )}
        {data?.year != null && <p className="muted aprj-year">Year <span className="mono">{data.year}</span></p>}
        {hasRows && <a className="btn-ghost aprj-export" href={`#/reports?report=project-results&project=${encodeURIComponent(project.project_id)}${addon ? `&addon=${encodeURIComponent(addon)}` : ""}`}>Export report</a>}
        {hasRows && <button type="button" className="btn-ghost aprj-export" disabled={exportCsv.isPending} onClick={() => exportCsv.mutate()}>Export CSV</button>}
      </div>
      {exportCsv.isError && <p className="error-text" role="alert">The file could not be downloaded: {exportCsv.error.message}.</p>}
      {results.isError && <p className="error-text" role="alert">The results could not be loaded: {results.error.message}.</p>}
      {!data && !results.isError && <p className="muted" role="status">Loading…</p>}
      {data && !hasRows && <p className="scr-empty">This project has no companies yet. Choose them in Settings.</p>}
      {data && hasRows && (
        <>
          {!hasValues && <p className="scr-empty">No values yet. Start an extraction.</p>}
          <div className="wb-scroll aprj-results" role="region" aria-label="Results" tabIndex={0}>
            <table className="plain-table">
              <thead>
                <tr>
                  <th scope="col">Company</th>
                  {data.fields.map((f) => <th key={f.field_id} scope="col" title={f.name}>{f.name}{f.unit && <small> {f.unit}</small>}</th>)}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((r) => (
                  <tr key={r.company_id}>
                    <th scope="row">{r.name}</th>
                    {data.fields.map((f) => {
                      const cell = r.values[f.field_id];
                      if (!cell) return <td key={f.field_id} className="aprj-cell aprj-none">–</td>;
                      const pick = () => { setPicked({ company: r.name, field: f.name, cell }); showPanel(); };
                      return (
                        <td key={f.field_id} className="aprj-cell" data-needs-review={cell.needs_review ? "true" : undefined} title={`Schema version ${cell.schema_version}`}>
                          <button type="button" className="aprj-cell-button" aria-pressed={picked?.cell === cell} onClick={pick}>
                            <span className="mono">{cellText(cell.value)}</span>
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
        </>
      )}
    </div>
  );
}
