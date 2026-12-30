import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { CompanyCell } from "../components/ui/CompanyLogo";
import { useValuePanel, type Picked } from "../features/argus/projects/ValueDetail";
import { valueText } from "../features/argus/projects/compare";
import { Missing } from "../features/argus/projects/Missing";
import { ResultsActions } from "../features/argus/projects/ResultsActions";
import { useShowPanel } from "../lib/contextPanel";
import { matrixQuery, projectHref, projectResultsQuery } from "../lib/argusProjects";
import { useListSearch } from "../lib/useListSearch";
import type { Project } from "../types";
import { LoadError } from "../components/LoadError";

/** The add-on a results query key was made for (see `projectKeys.results`: the add-on comes before `sector:<id>`). */
const keyAddon = (key: readonly unknown[]) => (typeof key[4] === "string" && !key[4].startsWith("sector:") ? key[4] : undefined);

/** `#/argus/projects/<id>/results`: the project's companies by the fields of its own schema (or an add-on's), each cell with the schema version it was checked under. */
export function ArgusProjectResults({ project, search = "", views, companyHref }: {
  project: Project;
  search?: string;
  /** The switch between this table and a project's own views. */
  views?: ReactNode;
  /** The page of one company, where the project has one. */
  companyHref?: (row: { company_id: string }) => string;
}) {
  // The add-on and the sector are in the address, so a reload or a shared link keeps both.
  const params = new URLSearchParams(search);
  const chosenAddon = params.get("addon") || undefined;
  // An add-on that was removed meanwhile falls back to the main schema, and its sector goes with it.
  const addon = project.addons.some((a) => a.addon_id === chosenAddon) ? chosenAddon : undefined;
  const sector = chosenAddon && !addon ? undefined : params.get("sector") || undefined;
  const go = (to: { addon?: string; sector?: string }) => {
    const query = new URLSearchParams(params.has("view") ? { view: params.get("view")! } : undefined);
    if (to.addon) query.set("addon", to.addon);
    if (to.sector) query.set("sector", to.sector);
    if (views && !query.size) query.set("view", "all"); // an add-on or a sector says it already
    window.location.hash = `${projectHref(project.project_id, "results")}${query.size ? `?${query}` : ""}`;
  };
  const results = useQuery({
    ...projectResultsQuery(project.project_id, addon, sector),
    // The Sector select stays while another sector loads; another schema's table never stands in.
    placeholderData: (previous, previousQuery) => (previousQuery && keyAddon(previousQuery.queryKey) === addon ? previous : undefined),
  });
  const [picked, setPicked] = useState<Picked | null>(null);
  const switchTo = (id: string | undefined) => { setPicked(null); go({ addon: id }); };
  const showPanel = useShowPanel();
  const data = results.data;
  const { shown, search: companySearch } = useListSearch(data?.rows ?? [], (r) => r.name, "Search companies");
  const hasValues = !!data?.rows.some((r) => Object.keys(r.values).length > 0);

  const matrix = useQuery({ ...matrixQuery(project.project_id, addon), enabled: picked !== null });
  useValuePanel(project, matrix.data, matrix.isError ? null : picked);

  if (!project.schema_ref) return <div className="aprj-body">{views && <div className="aprj-results-head">{views}</div>}<Missing project={project} what="This project has no schema yet." /></div>;
  const hasRows = !!data && data.rows.length > 0;
  return (
    <div className="aprj-body">
      <div className="aprj-results-head">
        {views}
        {project.addons.length > 0 && (
          <div className="seg" role="group" aria-label="Schema">
            <button type="button" aria-pressed={!addon} onClick={() => switchTo(undefined)}>Main schema</button>
            {project.addons.map((a) => (
              <button key={a.addon_id} type="button" aria-pressed={addon === a.addon_id} onClick={() => switchTo(a.addon_id)}>{a.label}</button>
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
        <ResultsActions project={project} addon={addon} sector={sector} hasRows={hasRows} hasValues={hasValues} />
      </div>
      {results.isError && <LoadError what="The results" error={results.error} />}
      {matrix.isError && <LoadError what="The value" error={matrix.error} />}
      {!data && !results.isError && <p className="muted loading" role="status">Loading…</p>}
      {data && !hasRows && (sector ? <p className="scr-empty">No company of this project has this sector.</p> : <Missing project={project} what="This project has no companies yet." />)}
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
                    <th scope="row"><CompanyCell company={r.company_id} name={r.name}>{companyHref ? <a href={companyHref(r)}>{r.name}</a> : r.name}</CompanyCell></th>
                    {data.fields.map((f) => {
                      const cell = r.values[f.field_id];
                      if (!cell) return <td key={f.field_id} className="aprj-cell aprj-none">–</td>;
                      const pick = () => { setPicked({ companyId: r.company_id, fieldId: f.field_id, year: data.year! }); if (matrix.isError) void matrix.refetch(); showPanel(); };
                      return (
                        <td key={f.field_id} className="aprj-cell" data-needs-review={cell.needs_review ? "true" : undefined} title={`Schema version ${cell.schema_version}`}>
                          <button type="button" className="aprj-cell-button" aria-pressed={picked?.companyId === r.company_id && picked.fieldId === f.field_id} onClick={pick}>
                            <span className="mono">{valueText(cell)}</span>
                            {typeof cell.value === "number" && cell.unit && cell.unit !== f.unit && <small> {cell.unit}</small>}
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
