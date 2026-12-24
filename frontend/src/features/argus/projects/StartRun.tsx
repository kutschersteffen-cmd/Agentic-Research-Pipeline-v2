import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Modal } from "../../../components/Modal";
import { errorDetail } from "../../../lib/barrier";
import { missingCompanies, missingSchema, projectApi, projectHref, projectKeys, runPlanQuery, runSchemas } from "../../../lib/argusProjects";
import { queryKeys } from "../../../lib/queryClient";
import { dollars } from "../../../lib/runReview";
import type { Project, RunPlan } from "../../../types";
import { usePhone } from "./Missing";
import { useCanEdit } from "./useCanEdit";
import { Icon } from "../../../components/Icon";

type Scope = "new" | "all" | "failed";
const SCOPES: [Scope, string][] = [["new", "Companies with a new report"], ["all", "All companies"], ["failed", "Only failed companies"]];

/** What the chosen scope reads and costs, the way the server worked it out. */
function PlanFacts({ plan, scope }: { plan: RunPlan; scope: Scope }) {
  const chosen = plan.scopes[scope];
  return (
    <dl className="aprj-facts aprj-plan">
      <dt>Documents</dt><dd className="mono">{chosen.documents}</dd>
      <dt>Schema</dt><dd>Version <span className="mono">{plan.schema_ref?.version ?? "–"}</span></dd>
      <dt>Expected cost</dt><dd>{chosen.expected_cost_usd === null ? "Not known yet, no run has finished" : <>about <span className="mono">{dollars(chosen.expected_cost_usd)}</span></>}</dd>
      <dt>Cost limit</dt><dd className="mono">{dollars(plan.cost_limit_usd)}</dd>
    </dl>
  );
}

function StartRunDialog({ project, onClose }: { project: Project; onClose: () => void }) {
  const queryClient = useQueryClient();
  const schemas = runSchemas(project);
  const [addon, setAddon] = useState(schemas[0].addonId);
  const [picked, setPicked] = useState<Scope | null>(null);
  const query = useQuery(runPlanQuery(project.project_id, addon || undefined));
  const plan = query.data;
  const scope: Scope = picked ?? (plan?.scopes.new.companies.length ? "new" : "all");
  const count = plan?.scopes[scope].companies.length ?? 0;
  const start = useMutation({
    mutationFn: () => projectApi.startRun(project.project_id, { scope, addon_id: addon || null }),
    onSuccess: (runId) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.allRuns });
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
      onClose();
      window.location.hash = `${projectHref(project.project_id, "runs")}?run=${encodeURIComponent(runId)}`;
    },
  });
  return (
    <Modal title="Start a run" onClose={onClose} compact noClose>
      <div className="aprj aprj-dialog">
        {project.addons.length > 0 && (
          <label className="field-label">
            Schema
            <select value={addon} onChange={(e) => { setAddon(e.target.value); setPicked(null); }}>
              {schemas.map((s) => <option key={s.addonId} value={s.addonId}>{s.label}</option>)}
            </select>
          </label>
        )}
        {query.isError && <p className="error-text" role="alert">{errorDetail(query.error)}</p>}
        {query.isPending && <p className="muted loading" role="status">Loading…</p>}
        {plan && (
          <>
            <fieldset className="aprj-choice">
              <legend className="visually-hidden">Companies to read</legend>
              {SCOPES.map(([s, label]) => (
                <label key={s}>
                  <input type="radio" name="scope" checked={scope === s} disabled={plan.scopes[s].companies.length === 0} onChange={() => setPicked(s)} />
                  {label}: <span className="mono">{plan.scopes[s].companies.length}</span>
                </label>
              ))}
            </fieldset>
            <PlanFacts plan={plan} scope={scope} />
            {plan.blocked.map((why) => <p key={why} className="aprj-need">{why}</p>)}
            {plan.blocked.length === 0 && plan.scopes.all.companies.length === 0 && <p className="aprj-need">No company of this project has a report yet.</p>}
          </>
        )}
        <p className="muted">Approved values stay until a person decides a new one.</p>
        {start.isError && <p className="error-text" role="alert">{errorDetail(start.error)}</p>}
        <div className="row-actions">
          <button type="button" className="primary-button" disabled={!plan || plan.blocked.length > 0 || count === 0 || start.isPending} aria-busy={start.isPending} onClick={() => start.mutate()}><Icon name="Start" />Start</button>
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
        </div>
      </div>
    </Modal>
  );
}

/** `Start a run` with its dialog; while something is missing the button is off and a link says what. */
export function StartRun({ project }: { project: Project }) {
  const [open, setOpen] = useState(false);
  const phone = usePhone();
  if (!useCanEdit()) return null;
  const missing = missingCompanies(project) ? "Choose companies first." : missingSchema(project) ? "Copy a schema first." : null;
  return (
    <div className="aprj-start">
      {missing && (phone ? <span className="muted">{missing}</span> : <a href={projectHref(project.project_id, "setup")}>{missing}</a>)}
      <button type="button" className="primary-button" disabled={!!missing} onClick={() => setOpen(true)}><Icon name="Start" />Start a run</button>
      {open && <StartRunDialog project={project} onClose={() => setOpen(false)} />}
    </div>
  );
}
