import "../styles/argusProjects.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ScreenHead } from "../components/argus/ScreenHead";
import { useRunSelection } from "../components/argus/RunPanel";
import { errorDetail } from "../lib/barrier";
import { useShowPanel } from "../lib/contextPanel";
import { activatable } from "../lib/activatable";
import { PROJECT_IDS, PROJECT_TABS, isProjectRun, projectApi, projectHref, projectKeys, projectQuery, projectsQuery } from "../lib/argusProjects";
import type { Project, ProjectSummary } from "../types";
import { when } from "../lib/runs";
import { runPercent } from "../lib/runTrace";
import { runListQuery } from "../lib/sharedQueries";
import { ArgusReview } from "./ArgusReview";
import { ArgusProjectCalibration } from "./ArgusProjectCalibration";
import { ArgusProjectResults } from "./ArgusProjectResults";
import { ArgusProjectRules } from "./ArgusProjectRules";
import { ArgusProjectSettings } from "./ArgusProjectSettings";
import { ArgusProjectWorkbench } from "./ArgusProjectWorkbench";
import { RunHistory } from "./RunHistory";
import { markPressed } from "../lib/pressedButton";

/** The head of a project's pages: its name, then the links between its pages. */
function ProjectHead({ project, tab }: { project: Pick<Project, "project_id" | "name">; tab: string }) {
  return (
    <>
      <ScreenHead title={project.name} />
      <nav className="aprj-tabs" aria-label={`${project.name} pages`}>
        {PROJECT_TABS.map(([t, text]) => (
          <a key={t} href={projectHref(project.project_id, t)} aria-current={t === tab ? "page" : undefined}>{text}</a>
        ))}
      </nav>
    </>
  );
}

/** Start extraction: the project's own flow, filled with its companies, schema and settings, opened at step 1. With add-ons the button is a menu over the schemas. */
function StartButton({ project }: { project: Project }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const items = () => Array.from(wrap.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? []);
  useEffect(() => {
    if (!open) return;
    items()[0]?.focus();
    const away = (e: MouseEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setOpen(false); wrap.current?.querySelector<HTMLElement>("button")?.focus(); return; }
      const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
      if (!step) return;
      e.preventDefault();
      const list = items();
      list[(list.indexOf(document.activeElement as HTMLElement) + step + list.length) % list.length]?.focus();
    };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const start = useMutation({
    mutationFn: (addonId?: string) => projectApi.startFlow(project.project_id, addonId),
    onSuccess: (flow) => {
      void queryClient.invalidateQueries({ queryKey: ["argus", "flows"] });
      window.location.hash = `#/argus/${encodeURIComponent(flow.flow_id)}/1`;
    },
  });
  const why = !project.schema_ref ? <a href={projectHref(project.project_id, "rules")}>Copy a schema first.</a> : project.universe.length === 0 ? <a href={projectHref(project.project_id, "settings")}>Choose companies first.</a> : null;
  const hasAddons = project.addons.length > 0;
  const choose = (addonId?: string) => {
    setOpen(false);
    markPressed(wrap.current!.querySelector("button")!); // also when the choice was made in the menu, which is closed now
    start.mutate(addonId);
  };
  return (
    <div className="aprj-start">
      <div className="aprj-menu" ref={wrap}>
        <button type="button" className="primary-button" disabled={!!why || start.isPending} aria-busy={start.isPending} aria-haspopup={hasAddons ? "menu" : undefined} aria-expanded={hasAddons ? open : undefined}
          onClick={() => (hasAddons ? setOpen((v) => !v) : choose())}>Start extraction</button>
        {open && (
          <div className="aprj-menu-list" role="menu" aria-label="Start extraction with">
            <button type="button" role="menuitem" className="aprj-menu-item" onClick={() => choose()}>Main schema</button>
            {project.addons.map((a) => <button key={a.addon_id} type="button" role="menuitem" className="aprj-menu-item" onClick={() => choose(a.addon_id)}>{a.label}</button>)}
          </div>
        )}
      </div>
      {why && <span className="muted">{why}</span>}
      {start.isError && <span className="error-text" role="alert">{start.error.message}</span>}
    </div>
  );
}

function Figure({ label, value, href }: { label: string; value: string; href?: string }) {
  return (
    <div className="aprj-figure">
      <dt>{href ? <a href={href}>{label}</a> : label}</dt>
      <dd className="mono">{value}</dd>
    </div>
  );
}

/** The project's runs, newest first; the dry runs of its workbench are not among them. */
function useProjectRuns(id: string) {
  const list = useQuery(runListQuery);
  const runs = useMemo(() => (list.data ?? []).filter((r) => isProjectRun(r, id)).sort((a, b) => b.created_at.localeCompare(a.created_at)), [list.data, id]);
  return { list, runs };
}

function Overview({ project, summary }: { project: Project; summary: ProjectSummary | undefined }) {
  const { runs } = useProjectRuns(project.project_id);
  const newest = runs.slice(0, 5);
  const [chosenId, setChosen] = useState<string | null>(null);
  const chosen = newest.find((r) => r.run_id === chosenId) ?? null;
  useRunSelection(chosen);
  const showPanel = useShowPanel();
  return (
    <div className="aprj-body">
      <dl className="aprj-figures" aria-label="Key figures">
        <Figure label="Runs" value={String(summary?.runs ?? runs.length)} />
        <Figure label="Needs you" value={String(summary?.open_review ?? 0)} href={projectHref(project.project_id, "review")} />
        <Figure label="Coverage" value={`${summary?.covered ?? 0} of ${summary?.companies ?? project.universe.length}`} href={projectHref(project.project_id, "results")} />
      </dl>
      <StartButton project={project} />
      <h2 className="aprj-sub">Newest runs</h2>
      <div className="wb-scroll" role="region" aria-label="Newest runs" tabIndex={0}>
        <table className="plain-table">
          <thead>
            <tr><th scope="col">Run</th><th scope="col">Status</th><th scope="col">Progress</th><th scope="col">Started</th></tr>
          </thead>
          <tbody>
            {newest.map((r) => (
              <tr key={r.run_id} aria-selected={r === chosen} {...activatable(() => { setChosen(r.run_id); showPanel(); })}>
                <td className="mono">{r.run_id}</td>
                <td><span className={`status-pill status-${r.status}`}>{r.status.replace(/_/g, " ")}</span></td>
                <td className="mono">{r.completed_count + r.failed_count}/{r.company_count} · {runPercent(r)}%</td>
                <td className="mono">{when(r.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {newest.length === 0 && <p className="scr-empty">No runs yet. Start an extraction.</p>}
      </div>
    </div>
  );
}

/** `#/argus/projects/new`: a project needs a name; its companies, settings and schema follow on its own pages. */
function NewProject() {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const create = useMutation({
    mutationFn: () => projectApi.create(name.trim()),
    onSuccess: (p) => {
      queryClient.setQueryData(projectKeys.one(p.project_id), p);
      void queryClient.invalidateQueries({ queryKey: projectKeys.all, exact: true });
      window.location.hash = projectHref(p.project_id);
    },
  });
  return (
    <section className="scr aprj" aria-label="New project">
      <ScreenHead title="New project" />
      <form className="aprj-new" onSubmit={(e) => { e.preventDefault(); if (name.trim() && !create.isPending) create.mutate(); }}>
        <label className="field-label">
          Name
          <input value={name} maxLength={60} autoFocus onChange={(e) => setName(e.target.value)} />
        </label>
        <p className="muted">You choose its companies, settings and schema on the project's own pages.</p>
        {create.isError && <p className="error-text" role="alert">{errorDetail(create.error)}</p>}
        <button type="submit" disabled={!name.trim() || create.isPending} aria-busy={create.isPending}>Create project</button>
      </form>
    </section>
  );
}

/** `#/argus/projects[/<id>[/results|settings|rules|runs|review|workbench|calibration]]`: one Argus project. */
export function ArgusProject({ params, search }: { params: string[]; search: string }) {
  const [id, tab = ""] = params;
  const isNew = id === "new";
  useEffect(() => {
    if (!id) window.location.replace(projectHref(PROJECT_IDS[0]));
  }, [id]);
  const project = useQuery({ ...projectQuery(id ?? ""), enabled: !!id && !isNew });
  const summary = useQuery(projectsQuery).data?.find((p) => p.project_id === id);

  if (!id) return <><header className="page-bar" /><p className="muted loading" role="status">Loading…</p></>;
  if (isNew) return <NewProject />;
  if (project.error?.message.startsWith("404")) {
    return <section className="scr"><ScreenHead title="Projects" /><p className="scr-empty">This project does not exist. <a href={projectHref(PROJECT_IDS[0])}>Open the first project</a>.</p></section>;
  }
  if (project.isError) {
    return <section className="scr"><ScreenHead title="Projects" /><p className="error-text" role="alert">The project could not be loaded: {project.error.message}.</p></section>;
  }
  const p = project.data;
  if (!p) return <><header className="page-bar" /><p className="muted loading" role="status">Loading…</p></>;

  return (
    <section className="scr aprj" aria-label={p.name}>
      <ProjectHead project={p} tab={tab} />
      {tab === "" && <Overview project={p} summary={summary} />}
      {tab === "results" && <ArgusProjectResults project={p} search={search} />}
      {tab === "settings" && <ArgusProjectSettings project={p} />}
      {tab === "rules" && <ArgusProjectRules project={p} />}
      {tab === "runs" && <RunHistory search={search} project={p} />}
      {tab === "review" && <ArgusReview runId={null} itemKey={null} project={p} />}
      {tab === "workbench" && <ArgusProjectWorkbench project={p} search={search} />}
      {tab === "calibration" && <ArgusProjectCalibration project={p} />}
      {!PROJECT_TABS.some(([t]) => t === tab) && <p className="scr-empty">There is no such page. <a href={projectHref(p.project_id)}>Back to the overview</a>.</p>}
    </section>
  );
}
