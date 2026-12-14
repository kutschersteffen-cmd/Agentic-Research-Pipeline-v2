import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ScreenHead } from "../../../components/ScreenHead";
import { STATUS_LABEL, frameworksApi, useSchemaChoices } from "../../../lib/frameworks";
import { useMe } from "../../../lib/reviewer";

/** `#/transition/frameworks`: every theme framework with the state of its newest version. */
export function FrameworkList() {
  const navigate = useNavigate();
  const me = useMe();
  const frameworks = useQuery({ queryKey: ["frameworks"], queryFn: frameworksApi.list });
  const schemaNames = Object.fromEntries((useSchemaChoices() ?? []).map((c) => [c.id, c.name]));
  const canCreate = me?.role === "analyst" || me?.role === "approver";
  return (
    <div className="page ti-page scr-page fw-page ds-page">
      <ScreenHead reportTitle
        crumbs={[["Frameworks"]]}
        title="Frameworks"
        lead="A framework turns a theme into something ARP can assess: what to read in a company's reports, which barriers decide feasibility, how to score, and which rules to watch."
        aside={canCreate && <button type="button" onClick={() => navigate("/transition/frameworks/new")}>New framework</button>}
      />
      {frameworks.isPending && <p className="muted" role="status">Loading the frameworks…</p>}
      {frameworks.isError && <p className="error-text" role="alert">The frameworks could not be loaded: {(frameworks.error as Error).message}</p>}
      {frameworks.data && (
        <div className="table-wrap">
          <table className="data-table stack-on-phone">
            <thead><tr><th>Framework</th><th>Sectors</th><th>Schema</th><th>Version</th></tr></thead>
            <tbody>
              {frameworks.data.map((f) => (
                <tr key={f.framework_id}>
                  <td data-label="Framework">
                    <a href={`#/transition/frameworks/${f.framework_id}`}>{f.name}</a>
                    <span className="fw-standards">{f.standards.join(", ")}</span>
                  </td>
                  <td data-label="Sectors">{f.sectors.join(", ")}</td>
                  <td data-label="Schema">{f.schema_id ? schemaNames[f.schema_id] ?? f.schema_id : ""}</td>
                  <td data-label="Version" className="fw-version" data-state={f.status}>v{f.version}, {STATUS_LABEL[f.status]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
