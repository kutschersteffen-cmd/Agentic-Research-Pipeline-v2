import "../styles/argusProjects.css";
import "../styles/argusProjectRules.css";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ScreenHead } from "../components/argus/ScreenHead";
import { Handover } from "../features/argus/projects/Handover";
import { usePhone } from "../features/argus/projects/Missing";
import { ProjectList } from "../features/argus/projects/ProjectList";
import { ProjectOverview } from "../features/argus/projects/ProjectOverview";
import { partsOf } from "../features/argus/projects/projectParts";
import { ProjectRuns } from "../features/argus/projects/ProjectRuns";
import { ProjectSetup } from "../features/argus/projects/ProjectSetup";
import { Calculations } from "../features/argus/calculations/Calculations";
import { useCanEdit } from "../features/argus/projects/useCanEdit";
import { errorDetail } from "../lib/barrier";
import { PHONE_TABS, PROJECT_IDS, PROJECT_TABS, projectApi, projectHref, projectKeys, projectQuery, projectsQuery } from "../lib/argusProjects";
import { useMe } from "../lib/reviewer";
import { useLeaveQuestion } from "../lib/useLeaveQuestion";
import { useSend } from "../lib/useSend";
import { NoAnswer, useNoAnswer } from "../components/NoAnswer";
import type { Project } from "../types";
import { ArgusReview } from "./ArgusReview";
import { ArgusProjectCalibration } from "./ArgusProjectCalibration";
import { ArgusProjectResults } from "./ArgusProjectResults";
import { ArgusProjectWorkbench } from "./ArgusProjectWorkbench";
import { Icon, PageIcon } from "../components/Icon";
import { LoadError } from "../components/LoadError";

/** Pages that moved: their old addresses still open. */
const MOVED: Record<string, string> = { settings: "setup", rules: "setup" };

/** What a project without a run needs; its other pages are empty until then, so their links stay quiet. */
const FIRST_TABS = ["", "setup"];

/** The head of a project's pages: its name, then the links between its pages. Review says how many values wait for a person. */
function ProjectHead({ project, tab, open, phone, started }: { project: Project; tab: string; open: number; phone: boolean; started: boolean }) {
  return (
    <>
      <ScreenHead title={project.name} />
      <nav className="tabs" aria-label={`${project.name} pages`}>
        {PROJECT_TABS.filter(([t]) => !phone || PHONE_TABS.includes(t)).map(([t, text]) => (
          <a key={t} href={projectHref(project.project_id, t)} aria-current={t === tab ? "page" : undefined} data-later={!started && !FIRST_TABS.includes(t) ? "" : undefined}><PageIcon page={text} />{text}{t === "review" && open > 0 && <span className="aprj-open"> {open.toLocaleString("en-US")}</span>}</a>
        ))}
      </nav>
    </>
  );
}

function ProjectPage({ project, tab, page, company, search }: { project: Project; tab: string; page: string | undefined; company: string | undefined; search: string }) {
  const summary = useQuery(projectsQuery).data?.find((p) => p.project_id === project.project_id);
  const parts = partsOf(project.project_id);
  const { Results, Review, Calibration } = parts;
  switch (tab) {
    case "": return <ProjectOverview project={project} summary={summary} search={search} parts={parts} />;
    case "setup": return <ProjectSetup project={project} page={page} own={parts.setup} />;
    case "workbench": return <ArgusProjectWorkbench project={project} search={search} />;
    case "runs": return <ProjectRuns project={project} search={search} />;
    case "review": return Review ? <Review project={project} page={page} search={search} /> : <ArgusReview runId={null} itemKey={null} project={project} />;
    case "calculations": return <Calculations project={project} calculationId={page} companyId={company} search={search} />;
    case "results":
      if (page === "handover") return <Handover project={project} />;
      return Results ? <Results project={project} page={page} search={search} /> : <ArgusProjectResults project={project} search={search} />;
    case "calibration": return <><ArgusProjectCalibration project={project} />{Calibration && <Calibration project={project} />}</>;
    default: return <p className="scr-empty">There is no such page. <a href={projectHref(project.project_id)}>Back to the overview</a>.</p>;
  }
}

/** `#/argus/projects/new`: a project needs a name; its companies, settings and schema follow on its own pages. */
function NewProject() {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const { question, release } = useLeaveQuestion(name.trim() !== "", () => {});
  const create = useSend({
    mutationFn: () => projectApi.create(name.trim()),
    onSuccess: (p) => {
      release();
      queryClient.setQueryData(projectKeys.one(p.project_id), p);
      void queryClient.invalidateQueries({ queryKey: projectKeys.all, exact: true });
      window.location.hash = projectHref(p.project_id);
    },
  });
  const { late, press } = useNoAnswer(create.isPending);
  return (
    <section className="scr aprj" aria-label="New project">
      <ScreenHead title="New project" />
      {question}
      <form className="aprj-new" onSubmit={(e) => { e.preventDefault(); if (name.trim() && (!create.isPending || late)) { press(); create.mutate(undefined); } }}>
        <label className="field-label">
          Name
          <input value={name} maxLength={60} autoFocus onChange={(e) => setName(e.target.value)} />
        </label>
        <p className="muted">You choose its companies, settings and schema on the project's own pages.</p>
        {create.error && <p className="error-text" role="alert">{errorDetail(create.error)}</p>}
        {late && <NoAnswer list="#/argus/projects" />}
        <button type="submit" disabled={!name.trim() || (create.isPending && !late)} aria-busy={create.isPending && !late}><Icon name="Add" />Create project</button>
      </form>
    </section>
  );
}

/** `#/argus/projects[/<id>[/setup|workbench|runs|review|calculations|results|calibration]]`: all projects, or one of them. */
export function ArgusProject({ params, search }: { params: string[]; search: string }) {
  const [id, tab = "", page, company] = params;
  const isNew = id === "new";
  const moved = MOVED[tab];
  useEffect(() => {
    if (id && moved) window.location.replace(projectHref(id, moved));
  }, [id, moved]);
  const project = useQuery({ ...projectQuery(id ?? ""), enabled: !!id && !isNew });
  const summary = useQuery(projectsQuery).data?.find((p) => p.project_id === id);
  const open = summary?.open_review ?? 0;
  const phone = usePhone();
  const signedIn = !!useMe();
  const canEdit = useCanEdit();

  if (!id) return <ProjectList />;
  if (moved) return <><header className="page-bar" /><p className="muted loading" role="status">Loading…</p></>;
  if (isNew) return <NewProject />;
  if (project.error?.message.startsWith("404")) {
    return <section className="scr"><ScreenHead title="Projects" /><p className="scr-empty">This project does not exist. <a href={projectHref(PROJECT_IDS[0])}>Open the first project</a>.</p></section>;
  }
  if (project.isError) {
    return <section className="scr"><ScreenHead title="Projects" /><LoadError what="The project" error={project.error} /></section>;
  }
  const p = project.data;
  if (!p) return <><header className="page-bar" /><p className="muted loading" role="status">Loading…</p></>;
  return (
    <section className="scr aprj" aria-label={p.name}>
      <ProjectHead project={p} tab={tab} open={open} phone={phone} started={summary === undefined || summary.runs > 0} />
      {signedIn && !canEdit && <p className="muted aprj-viewer">You can view this project.</p>}
      {phone && !PHONE_TABS.includes(tab)
        ? <p className="scr-empty">{PROJECT_TABS.find(([t]) => t === tab)?.[1] ?? "This page"} needs a computer screen. <a href={projectHref(p.project_id)}>Back to the overview</a></p>
        : <ProjectPage key={p.project_id} project={p} tab={tab} page={page} company={company} search={search} />}
    </section>
  );
}
