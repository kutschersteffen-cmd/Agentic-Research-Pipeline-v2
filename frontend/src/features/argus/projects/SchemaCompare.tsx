import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { errorDetail } from "../../../lib/barrier";
import { projectApi, projectHref, projectKeys } from "../../../lib/argusProjects";
import type { SchemaComparison } from "../../../types";
import { SearchList } from "./SearchList";
import type { SetupDraft } from "./setupDraft";

const NAMES: Record<SchemaComparison["fields"][number]["change"], [project: string | null, source: string | null]> = {
  changed: [null, null], added: ["Not in the project", null], removed: [null, "Removed"],
};

/** `#/argus/projects/<id>/setup/schema`: the project's copy against the newest released version it was copied from; chosen changes are taken over. */
export function SchemaCompare({ draft, disabled }: { draft: SetupDraft; disabled: boolean }) {
  const { project, replace, checksChanged } = draft;
  const id = project.project_id;
  const compare = useQuery({ queryKey: projectKeys.compare(id), queryFn: () => projectApi.compareSchema(id), staleTime: 0 });
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set());
  const take = useMutation({
    mutationFn: (version: number) => projectApi.takeSchema(id, version, [...chosen]),
    onSuccess: (next) => { replace(next); window.location.hash = projectHref(id, "setup"); },
  });
  const toggle = (field: string) => setChosen((c) => { const next = new Set(c); if (!next.delete(field)) next.add(field); return next; });
  const data = compare.data;
  return (
    <div className="aprj-body">
      <p className="aprj-back"><a href={projectHref(id, "setup")}>← Setup</a> <strong>Compare with Design Studio</strong></p>
      {compare.isError && <p className="error-text" role="alert">{errorDetail(compare.error)}</p>}
      {compare.isPending && <p className="muted loading" role="status">Loading…</p>}
      {data && data.fields.length === 0 && <p>The project's copy is the same as version <span className="mono">{data.newest_version}</span> in Design Studio.</p>}
      {data && data.fields.length > 0 && (
        <>
          <SearchList label="Fields that differ" items={data.fields} text={(f) => f.name}>
            {(shown) => (
              <table className="plain-table aprj-compare">
                <thead><tr><th scope="col">Field</th><th scope="col">Project, version {project.schema_ref?.version}</th><th scope="col">Design Studio, version {data.newest_version}</th>{!disabled && <th scope="col">Take over</th>}</tr></thead>
                <tbody>
                  {shown.map((f) => (
                    <tr key={f.source_field_id}>
                      <th scope="row">{f.name}</th>
                      <td>{f.project_text || <span className="muted">{NAMES[f.change][0] ?? "Empty"}</span>}</td>
                      <td>{f.source_text || <span className="muted">{NAMES[f.change][1] ?? "Empty"}</span>}</td>
                      {!disabled && <td><input type="checkbox" aria-label={`Take over ${f.name}`} checked={chosen.has(f.source_field_id)} onChange={() => toggle(f.source_field_id)} /></td>}
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </SearchList>
          <p className="muted"><span className="mono">{data.same}</span> {data.same === 1 ? "field is" : "fields are"} the same in both. Results so far keep their version; new runs use the next one.</p>
          {!disabled && (
            <div className="row-actions">
              <button type="button" className="primary-button" disabled={chosen.size === 0 || checksChanged || take.isPending} aria-busy={take.isPending} onClick={() => take.mutate(data.newest_version)}>Take {chosen.size} {chosen.size === 1 ? "change" : "changes"}</button>
              {checksChanged && <span className="aprj-need">Save or discard your changes to the checks first.</span>}
              {take.isError && <span className="error-text" role="alert">{errorDetail(take.error)}</span>}
            </div>
          )}
        </>
      )}
    </div>
  );
}
