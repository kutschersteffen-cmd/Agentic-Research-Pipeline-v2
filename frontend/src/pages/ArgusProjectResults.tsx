import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useContextSelection, useShowPanel, type PanelSelection } from "../lib/contextPanel";
import { cellText } from "../lib/argusLedger";
import { projectResultsQuery } from "../lib/argusProjects";
import type { Project, ProjectResults } from "../types";

type ResultCell = ProjectResults["rows"][number]["values"][string];

type Picked = { company: string; field: string; cell: ResultCell };

/** `#/argus/projects/<id>/results`: the project's companies by the fields of its own schema, each cell with the schema version it was checked under. */
export function ArgusProjectResults({ project }: { project: Project }) {
  const results = useQuery(projectResultsQuery(project.project_id));
  const [picked, setPicked] = useState<Picked | null>(null);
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

  if (results.isError) return <p className="error-text" role="alert">The results could not be loaded: {results.error.message}.</p>;
  if (!data) return <p className="muted" role="status">Loading…</p>;
  if (!project.schema_ref) return <p className="scr-empty">This project has no schema yet. Copy one first.</p>;
  if (data.rows.length === 0) return <p className="scr-empty">This project has no companies yet. Choose them in Settings.</p>;

  return (
    <div className="aprj-body">
      {data.year !== null && <p className="muted aprj-year">Year <span className="mono">{data.year}</span></p>}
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
    </div>
  );
}
