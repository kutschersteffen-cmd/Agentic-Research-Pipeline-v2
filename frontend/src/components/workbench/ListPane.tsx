import { useState, type ReactNode } from "react";
import { ARGUS_SCREENS, currentHref, sidebarGroupsFor } from "../../lib/sidebar";
import { WORKSPACES, type WorkspaceId } from "../../lib/processes";
import { checkHref, flowHref, flowStepOf } from "../../lib/argusFlow";
import { screenMeta, WORKSPACE_DONE_WHEN, type ScreenDotState } from "../../lib/workbenchGuidance";

const EXTRACTION_STEPS = [
  { label: "Universe & Filings", step: 1 },
  { label: "Profile", step: 3 },
  { label: "Launch & Check", step: "check" as const },
] as const;

/** Renders a workspace's Left Panel screen groups with `.wb-proc-step` dots, mono subtitles, and optional nested child under one screen. */
export function WorkspaceScreenLinks({
  workspace,
  hash,
  statusDots,
  underHref,
  underToggleLabel,
  underContent,
}: {
  workspace: WorkspaceId;
  hash: string;
  statusDots?: Record<string, ScreenDotState>;
  underHref?: string;
  underToggleLabel?: { collapse: string; expand: string };
  underContent?: ReactNode;
}) {
  const w = WORKSPACES.find((x) => x.id === workspace)!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));
  const [open, setOpen] = useState(true);

  return (
    <>
      {groups.map((g) => (
        <div key={g.title}>
          {g.title !== w.name && g.title !== w.short && <h3>{g.title}</h3>}
          <ul>
            {g.links.map(([href, label]) => {
              const active = here === href;
              const meta = screenMeta(href);
              const dotState = statusDots?.[href] ?? (active ? "active" : "idle");
              const hasUnder = !!underContent && underHref === href;
              return (
                <li key={href}>
                  <div className="wb-list-row">
                    <div className="wb-proc-step" data-active={active ? "true" : undefined}>
                      <span className="wb-proc-dot" data-state={dotState} aria-hidden="true" />
                      <div className="wb-proc-main">
                        <a className="wb-proc-link" href={href} aria-current={active ? "page" : undefined}>{label}</a>
                        {meta && <span className="wb-proc-meta">{meta}</span>}
                      </div>
                    </div>
                    {hasUnder && underToggleLabel && (
                      <button
                        type="button"
                        className="wb-tree-toggle"
                        aria-label={open ? underToggleLabel.collapse : underToggleLabel.expand}
                        aria-expanded={open}
                        onClick={() => setOpen((v) => !v)}
                      >
                        {open ? "▾" : "▸"}
                      </button>
                    )}
                  </div>
                  {hasUnder && open && underContent}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </>
  );
}

/** The list pane of an area (spec research-workbench, slice 1): the area's name, then its screens in groups.
 * For Argus Extraction, the linked vertical step tree appears directly beneath "Extraction" and can be collapsed. */
export function ListPane({
  workspace,
  hash,
  onPick,
  statusDots,
}: {
  workspace: WorkspaceId;
  hash: string;
  onPick: () => void;
  statusDots?: Record<string, ScreenDotState>;
}) {
  const w = WORKSPACES.find((x) => x.id === workspace)!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));

  const parts = hash.replace(/^#\/?/, "").split("/");
  const isArgusExtraction = workspace === "argus" && here === "#/argus/new";
  const flowId = isArgusExtraction && parts[1] && !ARGUS_SCREENS.has(parts[1]) ? decodeURIComponent(parts[1]) : null;
  const activeStepIdx = flowStepOf(parts[2]);

  const extractionTree = isArgusExtraction ? (
    <ol className="wb-step-tree" aria-label="Extraction steps">
      {EXTRACTION_STEPS.map((st, idx) => {
        const done = flowId !== null && idx < activeStepIdx;
        const current = idx === activeStepIdx;
        const stepUrl = flowId
          ? st.step === "check" ? checkHref(flowId) : flowHref(flowId, st.step)
          : undefined;
        return (
          <li key={st.label} data-state={done ? "done" : current ? "now" : "wait"} aria-current={current ? "step" : undefined}>
            <span className="wb-step-dot" aria-hidden="true">{done ? "✓" : ""}</span>
            {stepUrl ? <a href={stepUrl}>{st.label}</a> : <span>{st.label}</span>}
          </li>
        );
      })}
    </ol>
  ) : undefined;

  return (
    <aside className="wb-list" aria-label={w.name} onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2><a href={`#/${w.id}`}>{w.name}</a></h2>
        <WorkspaceScreenLinks
          workspace={workspace}
          hash={hash}
          statusDots={statusDots}
          underHref="#/argus/new"
          underToggleLabel={{ collapse: "Collapse extraction steps", expand: "Expand extraction steps" }}
          underContent={extractionTree}
        />
      </div>
      <div className="wb-done-when">
        <strong>Done when</strong>
        {WORKSPACE_DONE_WHEN[workspace]}
      </div>
    </aside>
  );
}
