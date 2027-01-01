import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRunSelection } from "../../../components/argus/RunPanel";
import { DotStepper } from "../../../components/workbench/DotStepper";
import { activatable } from "../../../lib/activatable";
import { errorDetail } from "../../../lib/barrier";
import { projectApi, projectHref, projectKeys, runPlanQuery } from "../../../lib/argusProjects";
import { useContextSelection, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import { queryKeys } from "../../../lib/queryClient";
import { dollars } from "../../../lib/runReview";
import { stageSteps } from "../../../lib/runSteps";
import { useRunProgress } from "../../../lib/runList";
import { isActive } from "../../../lib/runTrace";
import { when } from "../../../lib/runs";
import type { Project, RunCompanyResult, RunManifest } from "../../../types";
import { useProjectRuns } from "./ProjectOverview";
import { SearchList } from "./SearchList";
import { StartRun } from "./StartRun";
import { useCanEdit } from "./useCanEdit";
import { StatusPill } from "../../../components/StatusPill";
import { LoadError } from "../../../components/LoadError";
import { GAP } from "../../../lib/gap";

const companies = (n: number) => `${n} ${n === 1 ? "company" : "companies"}`;

/** The panel while no company is chosen: the run itself, with its calls. */
function RunInPanel({ run }: { run: RunManifest }) {
  useRunSelection(run, true);
  return null;
}

/** The panel of a chosen company: the steps the run took for it. */
function CompanyInPanel({ run, company }: { run: RunManifest; company: RunCompanyResult }) {
  const progress = useRunProgress(run).data?.companies.find((c) => c.company_id === company.ref_id);
  const selection = useMemo<PanelSelection>(() => {
    const failed = Object.values(progress?.stages ?? {}).find((s) => s.error);
    return {
      title: company.name,
      detail: `${company.status.replace(/_/g, " ")}, ${company.fields} fields read`,
      tabs: {},
      panes: [{
        id: "steps", label: "Steps",
        content: (
          <div className="run-tab">
            {progress ? <DotStepper steps={stageSteps([progress])} /> : <p className="muted">This run stored no steps for the company.</p>}
            {failed?.error && <p className="error-text">{failed.error}</p>}
          </div>
        ),
      }],
    };
  }, [progress, company]);
  useContextSelection(selection);
  return null;
}

/** `Run <n> again`: a new run over the companies this one did not finish, without those the project can no longer read. */
function RunAgain({ project, run, companies: unread }: { project: Project; run: RunManifest; companies: RunCompanyResult[] }) {
  const queryClient = useQueryClient();
  const addon = (run.params.project_addon as string | null | undefined) ?? undefined;
  const plan = useQuery(runPlanQuery(project.project_id, addon));
  const readable = new Set(plan.data?.scopes.all.companies.map((c) => c.company_id));
  const [ready, left] = [unread.filter((c) => readable.has(c.company_id)), unread.filter((c) => !readable.has(c.company_id))];
  const again = useMutation({
    mutationFn: () => projectApi.startRun(project.project_id, { scope: "all", company_ids: ready.map((c) => c.company_id), addon_id: addon ?? null }),
    onSuccess: (runId) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.allRuns });
      window.location.hash = `${projectHref(project.project_id, "runs")}?run=${encodeURIComponent(runId)}`;
    },
  });
  if (!plan.data) return plan.isError ? <span className="error-text" role="alert">{errorDetail(plan.error)}</span> : null;
  return (
    <>
      {left.length > 0 && <span className="muted aprj-left" title={left.map((c) => c.name).join(", ")}>Not in the project any more, or without a document: {left.slice(0, 3).map((c) => c.name).join(", ")}{left.length > 3 && ` and ${left.length - 3} more`}</span>}
      {ready.length > 0 && <button type="button" className="secondary" disabled={again.isPending} aria-busy={again.isPending} onClick={() => again.mutate()}>Run {ready.length} again</button>}
      {again.isError && <span className="error-text" role="alert">{errorDetail(again.error)}</span>}
    </>
  );
}

function CompaniesOfRun({ project, run }: { project: Project; run: RunManifest }) {
  const canEdit = useCanEdit();
  const live = isActive(run);
  const list = useQuery({
    queryKey: [...projectKeys.runCompanies(project.project_id, run.run_id), run.status, run.completed_count + run.failed_count],
    queryFn: () => projectApi.runCompanies(project.project_id, run.run_id),
    placeholderData: (previous, query) => (query?.queryKey[4] === run.run_id ? previous : undefined),
  });
  const [chosenId, setChosen] = useState<string | null>(null);
  const showPanel = useShowPanel();
  const rows = list.data ?? [];
  const chosen = rows.find((c) => c.company_id === chosenId) ?? null;
  const unread = rows.filter((c) => c.status === "failed" || c.status === "not_read");
  return (
    <section aria-labelledby="aprj-run-companies">
      {chosen ? <CompanyInPanel run={run} company={chosen} /> : <RunInPanel run={run} />}
      <div className="page-sub">
        <h2 id="aprj-run-companies" className="aprj-sub">Result by company</h2>
        {canEdit && !live && unread.length > 0 && <div className="scr-actions"><RunAgain project={project} run={run} companies={unread} /></div>}
      </div>
      {list.isError && <p className="error-text" role="alert">{errorDetail(list.error)}</p>}
      <SearchList label="Companies of the run" items={rows} text={(c) => c.name}>
        {(shown) => (
          <table className="plain-table">
            <thead><tr><th scope="col">Company</th><th scope="col">Status</th><th scope="col" className="aprj-wide-only">Fields read</th><th scope="col">Open</th></tr></thead>
            <tbody>
              {shown.map((c) => (
                <tr key={c.company_id} aria-selected={c === chosen} {...activatable(() => { setChosen(c.company_id); showPanel(); })}>
                  <td>{c.name}</td>
                  <td><StatusPill status={c.status} /></td>
                  <td className="mono aprj-wide-only">{c.fields}</td>
                  <td className="mono" data-need={c.open > 0 || undefined}>{c.open}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </SearchList>
    </section>
  );
}

/** `#/argus/projects/<id>/runs[?run=<id>]`: the project's runs, and what the chosen one (the newest at first) did per company. */
export function ProjectRuns({ project, search }: { project: Project; search: string }) {
  const { runs, loaded, error } = useProjectRuns(project.project_id);
  const wanted = new URLSearchParams(search).get("run");
  const chosen = runs.find((r) => r.run_id === wanted) ?? (wanted ? null : runs[0]) ?? null;
  const showPanel = useShowPanel();
  return (
    <div className="aprj-body">
      <div className="page-sub"><p className="page-what">Newest first</p><div className="scr-actions"><StartRun project={project} /></div></div>
      {error && <LoadError what="Runs" error={error} />}
      {loaded && runs.length === 0 && <p className="scr-empty">No runs yet.</p>}
      {loaded && wanted && !chosen && <p className="scr-empty">This project has no such run. Choose one from the list.</p>}
      {runs.length > 0 && (
        <div className="wb-scroll aprj-runs" role="region" aria-label="Runs" tabIndex={0}>
          <table className="plain-table">
            <thead><tr><th scope="col">Run</th><th scope="col" className="aprj-wide-only">Schema</th><th scope="col">Status</th><th scope="col">Started</th><th scope="col" className="aprj-wide-only">Cost</th></tr></thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.run_id} aria-selected={r === chosen} {...activatable(() => { window.location.hash = `${projectHref(project.project_id, "runs")}?run=${encodeURIComponent(r.run_id)}`; showPanel(); })}>
                  <td>{companies(r.company_count)}</td>
                  <td className="aprj-wide-only">{project.addons.find((a) => a.addon_id === r.params.project_addon)?.label ?? "Main schema"}</td>
                  <td>
                    <StatusPill status={r.status} />
                    {r.failed_count > 0 && <>{GAP}<span className="mono">{r.failed_count}</span> failed</>}
                  </td>
                  <td className="mono">{when(r.created_at)}</td>
                  <td className="mono aprj-wide-only">{r.estimated_cost_usd > 0 ? dollars(r.estimated_cost_usd) : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {chosen && <CompaniesOfRun key={chosen.run_id} project={project} run={chosen} />}
    </div>
  );
}
