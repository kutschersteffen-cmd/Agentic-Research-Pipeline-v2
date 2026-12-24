import { useMemo, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { isProjectRun, missingCompanies, missingSchema, projectHref } from "../../../lib/argusProjects";
import { when } from "../../../lib/runs";
import { runPercent } from "../../../lib/runTrace";
import { runListQuery } from "../../../lib/sharedQueries";
import type { Project, ProjectSummary, RunManifest } from "../../../types";
import type { ProjectParts } from "./projectParts";
import { usePhone } from "./Missing";
import { StartRun } from "./StartRun";
import { useCanEdit } from "./useCanEdit";
import { StatusPill } from "../../../components/StatusPill";

const FINISHED = ["completed", "partially_completed"];

/** The project's own runs, newest first, and whether one of its workbench's dry runs has finished. */
export function useProjectRuns(id: string): { runs: RunManifest[]; loaded: boolean; error: Error | null; tested: boolean } {
  const list = useQuery(runListQuery);
  const runs = useMemo(() => (list.data ?? []).filter((r) => isProjectRun(r, id)).sort((a, b) => b.created_at.localeCompare(a.created_at)), [list.data, id]);
  const tested = !!list.data?.some((r) => r.params?.project_id === id && !!r.params?.workbench_id && FINISHED.includes(r.status));
  return { runs, loaded: list.isSuccess, error: list.error, tested };
}

/** The three steps before a project has values: what is done, what comes next, what waits. `first`: what a project asks for in place of Setup. */
export function GetStarted({ project, tested, ran, first }: { project: Project; tested: boolean; ran: boolean; first?: { what: string; action: ReactNode } }) {
  const canEdit = useCanEdit();
  const phone = usePhone();
  const page = (tab: string, text: string) => (phone ? <span className="muted">On a computer</span> : <a href={projectHref(project.project_id, tab)}>{text}</a>);
  const setUp = !missingCompanies(project) && !missingSchema(project);
  const steps = [
    { name: "Set up", what: "Choose companies, documents and a schema", done: setUp, action: page("setup", "Open Setup"), ...first },
    { name: "Test on 3 to 5 companies", what: "See cost and quality before the full run", done: tested, action: page("workbench", "Open Workbench") },
    { name: "Run all companies", what: "Values appear in Results once they are approved", done: ran, action: canEdit && <StartRun project={project} /> },
  ];
  const next = steps.findIndex((s) => !s.done);
  return (
    <section aria-labelledby="aprj-get-started">
      <h2 id="aprj-get-started" className="aprj-sub">Get started</h2>
      <ol className="aprj-steps">
        {steps.map((s, i) => (
          <li key={s.name} data-state={s.done ? "done" : i === next ? "next" : "later"}>
            <span className="aprj-step-name"><strong>{s.name}</strong><small>{s.what}</small></span>
            <span className="aprj-step-state">{s.done ? "Done" : i === next ? "Next" : "Later"}</span>
            <span className="aprj-step-action">{s.action}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function Figure({ label, value, href, need }: { label: string; value: string; href?: string; need?: boolean }) {
  return (
    <div className="aprj-figure">
      <dt>{href ? <a href={href}>{label}</a> : label}</dt>
      <dd className="mono" data-need={need || undefined}>{value}</dd>
    </div>
  );
}

export function NewestRuns({ project, runs }: { project: Project; runs: RunManifest[] }) {
  return (
    <section aria-labelledby="aprj-newest">
      <h2 id="aprj-newest" className="aprj-sub">Newest runs</h2>
      <div className="wb-scroll aprj-newest" role="group" aria-label="The newest five" tabIndex={0}>
        <table className="plain-table">
          <thead><tr><th scope="col">Started</th><th scope="col">Companies</th><th scope="col">Status</th><th scope="col" className="aprj-wide-only">Progress</th></tr></thead>
          <tbody>
            {runs.slice(0, 5).map((r) => (
              <tr key={r.run_id}>
                <td className="mono"><a href={`${projectHref(project.project_id, "runs")}?run=${encodeURIComponent(r.run_id)}`}>{when(r.created_at)}</a></td>
                <td className="mono">{r.company_count}</td>
                <td><StatusPill status={r.status} /></td>
                <td className="mono aprj-wide-only">{runPercent(r)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** `#/argus/projects/<id>`: before the first value the steps to it, afterwards what the project holds and what needs a person. */
export function ProjectOverview({ project, summary, search, parts: { Notice, Overview, overviewFirst } }: { project: Project; summary: ProjectSummary | undefined; search: string; parts: ProjectParts }) {
  const { runs, loaded, tested } = useProjectRuns(project.project_id);
  if (!summary || !loaded) return <p className="muted loading" role="status">Loading…</p>;
  if (Overview && overviewFirst) return <Overview project={project} summary={summary} search={search} />;
  const open = summary.open_review;
  if (summary.covered === 0 && open === 0) {
    return <div className="aprj-body">{Notice && <Notice project={project} />}<GetStarted project={project} tested={tested} ran={runs.some((r) => FINISHED.includes(r.status))} /></div>;
  }
  if (Overview) return <Overview project={project} summary={summary} search={search} />;
  return (
    <div className="aprj-body">
      <div className="page-sub"><p className="page-what">{project.universe.length} {project.universe.length === 1 ? "company" : "companies"}</p><div className="scr-actions"><StartRun project={project} /></div></div>
      <dl className="aprj-figures" aria-label="Key figures">
        <Figure label="Needs you" value={open.toLocaleString("en-US")} href={projectHref(project.project_id, "review")} need={open > 0} />
        <Figure label="Companies with values" value={`${summary.covered} of ${summary.companies}`} href={projectHref(project.project_id, "results")} />
        <Figure label="Runs" value={String(summary.runs)} href={projectHref(project.project_id, "runs")} />
      </dl>
      <NewestRuns project={project} runs={runs} />
    </div>
  );
}
