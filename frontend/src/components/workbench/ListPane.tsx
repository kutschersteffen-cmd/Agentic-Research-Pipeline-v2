import { useState } from "react";
import { ARGUS_SCREENS, currentHref, sidebarGroupsFor } from "../../lib/sidebar";
import { WORKSPACES, type WorkspaceId } from "../../lib/processes";
import { checkHref, flowHref, flowStepOf } from "../../lib/argusFlow";
import { screenMeta, WORKSPACE_DONE_WHEN } from "../../lib/workbenchGuidance";

const EXTRACTION_STEPS = [
  { label: "Universe & Filings", step: 1 },
  { label: "Profile", step: 3 },
  { label: "Launch & Check", step: "check" as const },
] as const;

/** The list pane of an area (spec research-workbench, slice 1): the area's name, then its screens in groups.
 * For Argus Extraction, the linked vertical step tree appears directly beneath "Extraction" and can be collapsed. */
export function ListPane({ workspace, hash, onPick }: { workspace: WorkspaceId; hash: string; onPick: () => void }) {
  const w = WORKSPACES.find((x) => x.id === workspace)!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));
  const [stepsOpen, setStepsOpen] = useState(true);

  const parts = hash.replace(/^#\/?/, "").split("/");
  const isArgusExtraction = workspace === "argus" && here === "#/argus/new";
  const flowId = isArgusExtraction && parts[1] && !ARGUS_SCREENS.has(parts[1]) ? decodeURIComponent(parts[1]) : null;
  const activeStepIdx = flowStepOf(parts[2]);

  return (
    <aside className="wb-list" aria-label={w.name} onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2><a href={`#/${w.id}`}>{w.name}</a></h2>
        {groups.map((g) => (
          <div key={g.title}>
            {g.title !== w.name && g.title !== w.short && <h3>{g.title}</h3>}
            <ul>
              {g.links.map(([href, label]) => {
                const showExtractionTree = workspace === "argus" && href === "#/argus/new" && isArgusExtraction;
                const active = here === href;
                const meta = screenMeta(href);
                return (
                  <li key={href}>
                    <div className="wb-list-row">
                      <div className="wb-proc-step" data-active={active ? "true" : undefined}>
                        <span className="wb-proc-dot" data-state={active ? "active" : "idle"} aria-hidden="true" />
                        <div className="wb-proc-main">
                          <a className="wb-proc-link" href={href} aria-current={active ? "page" : undefined}>{label}</a>
                          {meta && <span className="wb-proc-meta">{meta}</span>}
                        </div>
                      </div>
                      {showExtractionTree && (
                        <button
                          type="button"
                          className="wb-tree-toggle"
                          aria-label={stepsOpen ? "Collapse extraction steps" : "Expand extraction steps"}
                          aria-expanded={stepsOpen}
                          onClick={() => setStepsOpen((v) => !v)}
                        >
                          {stepsOpen ? "▾" : "▸"}
                        </button>
                      )}
                    </div>
                    {showExtractionTree && stepsOpen && (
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
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
      <div className="wb-done-when">
        <strong>Done when</strong>
        {WORKSPACE_DONE_WHEN[workspace]}
      </div>
    </aside>
  );
}
