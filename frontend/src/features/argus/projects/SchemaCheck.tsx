import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Icon } from "../../../components/Icon";
import { LoadError } from "../../../components/LoadError";
import { latestSchemaCheckQuery, projectApi, projectHref, projectKeys } from "../../../lib/argusProjects";
import { errorDetail } from "../../../lib/barrier";
import type { Calibration, Project } from "../../../types";
import { SchemaModal } from "../../transition/workbench/SchemaModal";

const POLL_MS = 3000;
type Check = NonNullable<Calibration["schema_check"]>;
type Finding = Check["findings"][number];

const GROUPS: [kind: Finding["kind"], title: string, todo: string][] = [
  ["calculates", "Calculation", "The model would have to calculate. Ask for the printed parts and let the app calculate."],
  ["assesses", "Assessment", "No sentence in a report states the answer. Ask for a printed fact, or make it a separate step."],
  ["unclear", "Unclear", "Two careful readers could enter different values."],
];

/** The findings of one kind, each with the words that cause it and where to change the field. */
function Group({ title, todo, findings, projectId, canEdit, onOpenSchema }: {
  title: string; todo: string; findings: Finding[]; projectId: string; canEdit: boolean; onOpenSchema: () => void;
}) {
  return (
    <>
      <h3 className="aprj-sub">{title} <span className="mono">{findings.length}</span></h3>
      <p className="muted">{todo}</p>
      <div className="wb-scroll" role="region" aria-label={`${title}: fields`} tabIndex={0}>
        <table className="plain-table aprj-proposals">
          <thead><tr><th scope="col">Field and suggestion</th><th scope="col"><span className="visually-hidden">Action</span></th></tr></thead>
          <tbody>
            {findings.map((f) => (
              <tr key={f.field_id}>
                <th scope="row">
                  <span className="aprj-prop-field">{f.name}:</span> {f.sentence}
                  {f.words && <span className="aprj-prop-evidence mono">“{f.words}”</span>}
                </th>
                <td>
                  {canEdit && f.proposal_id
                    ? <a className="btn-ghost" href={`${projectHref(projectId, "workbench")}?proposal=${encodeURIComponent(f.proposal_id)}`}>Try in workbench</a>
                    : <button type="button" className="btn-ghost" onClick={onOpenSchema}>Open schema</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function Found({ check, cost, project, canEdit }: { check: Check; cost: number; project: Project; canEdit: boolean }) {
  const [open, setOpen] = useState(false);
  const now = project.schema_ref!;
  return (
    <>
      <p className="muted">
        Checked <span className="mono">{check.checked}</span> {check.checked === 1 ? "field" : "fields"} of version <span className="mono">{check.schema_version}</span> for {cost.toFixed(2)} USD.
        {now.version !== check.schema_version && <> The project now uses version <span className="mono">{now.version}</span>, so check it again.</>}
      </p>
      {check.unchecked.length > 0 && <p className="error-text">Not checked, because the model left them out: {check.unchecked.join(", ")}.</p>}
      {check.findings.length > 0 && canEdit && <p className="muted">To change a field, open the schema and release a new version. Then choose that version under <a href={projectHref(project.project_id, "setup")}>Setup</a> and check again.</p>}
      {check.findings.length === 0 && <p className="scr-empty">Nothing found in the checked fields.</p>}
      {GROUPS.map(([kind, title, todo]) => {
        const findings = check.findings.filter((f) => f.kind === kind);
        return findings.length > 0 && <Group key={kind} title={title} todo={todo} findings={findings} projectId={project.project_id} canEdit={canEdit} onOpenSchema={() => setOpen(true)} />;
      })}
      {open && <SchemaModal schemaId={now.schema_id} onClose={() => setOpen(false)} />}
    </>
  );
}

/** The calibration agent's check of the field texts before anything is read: what the model would have to calculate or assess, and what is unclear. It changes nothing. */
export function SchemaCheck({ project, canEdit }: { project: Project; canEdit: boolean }) {
  const id = project.project_id;
  const queryClient = useQueryClient();
  const latest = useQuery(latestSchemaCheckQuery(id));
  const [cid, setCid] = useState<string | null>(null);
  const start = useMutation({ mutationFn: () => projectApi.startSchemaCheck(id), onSuccess: (r) => setCid(r.calibration_id) });
  const running = useQuery({
    queryKey: [...projectKeys.schemaCheck(id), cid ?? ""],
    queryFn: async () => {
      const got = await projectApi.calibration(id, cid!);
      if (got.status === "done") queryClient.setQueryData(projectKeys.schemaCheck(id), got);
      return got;
    },
    enabled: !!cid,
    staleTime: 0,
    refetchInterval: (q) => (q.state.data && q.state.data.status !== "running" ? false : POLL_MS),
  });
  const status = running.data?.status ?? (cid ? "running" : null);
  const busy = start.isPending || status === "running";
  const shown = latest.data;
  return (
    <section aria-labelledby="aprj-cal-schema">
      <h2 id="aprj-cal-schema" className="aprj-sub">Schema check</h2>
      <p className="muted">A field should ask only for a fact printed in the report. The check reads the field texts, no report, and changes nothing.</p>
      {canEdit && (
        <div className="row-actions aprj-save">
          <button type="button" className="btn-ghost" disabled={busy} aria-busy={busy} onClick={() => start.mutate()}><Icon name="Start" />Check schema</button>
          <span className="muted">Asks a model, which costs money.</span>
          {start.isError && <span className="error-text" role="alert">{errorDetail(start.error)}</span>}
        </div>
      )}
      {status === "running" && <p className="muted" role="status">The check is reading the field texts.</p>}
      {status === "failed" && <p className="error-text" role="alert">The check failed. Run it again.</p>}
      {running.isError && <LoadError what="The check" error={running.error} />}
      {latest.isError && <LoadError what="The last check" error={latest.error} />}
      {latest.isSuccess && !shown && !busy && <p className="scr-empty">Not checked yet.</p>}
      {shown?.schema_check && <Found check={shown.schema_check} cost={shown.cost_usd} project={project} canEdit={canEdit} />}
    </section>
  );
}
