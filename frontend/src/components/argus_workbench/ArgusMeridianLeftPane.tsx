import { useQuery } from "@tanstack/react-query";
import { flowStepOf } from "../../lib/argusFlow";
import { PROJECT_IDS, PROJECT_NAMES, projectHref, projectsQuery } from "../../lib/argusProjects";
import { useRuns } from "../../lib/hubData";
import type { WorkspaceState } from "../../lib/runningNow";
import { ARGUS_SCREENS, currentHref } from "../../lib/sidebar";
import { useWorkspaceStates } from "../../lib/useInbox";
import { useOpenValues } from "../../lib/useOpenValues";
import { PaneGroup, PaneRow } from "../workbench/PaneRows";
import { SETUP_PAGES, extractionPages } from "../workbench/flowSteps";

interface Props {
  hash: string;
  /** The setup of the extraction on screen (or the last one that was), when it has one: its setup pages are reachable. */
  flowId: string | null;
  /** Every open value of Argus, all extractions and projects. */
  inboxCount: number;
  /** That extraction: `run:<run id>` or `flow:<draft id>`. */
  extraction: string;
  onPick: () => void;
}

/** Pages that are about every extraction: the pane's second group. */
const ALL_EXTRACTIONS: [string, string][] = [
  ["#/argus/review", "Open reviews"],
  ["#/argus/runs", "Run history"],
  ["#/argus/desk", "Research Desk"],
];

/** With more projects than this, the last row leads to all of them. */
const PROJECTS_SHOWN = 5;

/** The extraction page a run address stands for. */
const RUN_PAGES: Record<string, string> = { glasbox: "Progress", review: "Review", run: "Results", "run-review": "Results", inspector: "Inspector" };

/** The extraction page that the address shows, null when it is not about that extraction. */
function extractionPage(parts: string[], extraction: string): string | null {
  const [area, second, third] = parts;
  if (area !== "argus" || !second) return null;
  if (second === "settings") return SETUP_PAGES[1];
  if (second === "new" || !ARGUS_SCREENS.has(second)) return SETUP_PAGES[flowStepOf(third)];
  if (second === "glasbox" && !third) return "Progress";
  return third && extraction === `run:${decodeURIComponent(third)}` ? RUN_PAGES[second] ?? null : null;
}

/** Argus's left pane, read from the top down: one extraction (the overview, then its pages in the order of the work),
 * everything across extractions, the projects (Steffen 2026-12-22). A page the extraction has not reached is shown without a link. */
export function ArgusMeridianLeftPane({ hash, flowId, inboxCount, extraction, onPick }: Props) {
  const parts = hash.replace(/^#\/?/, "").split("/");
  const runId = extraction.startsWith("run:") ? extraction.slice(4) : null;
  const here = extractionPage(parts, extraction);
  const onProject = parts[0] === "argus" && parts[1] === "projects" ? parts[2] ?? "" : null; // "": the list of all projects
  // A run that is not that extraction (a theme run) has no page above: it belongs to Run history, as the Inspector's list of runs does.
  const onRun = parts[0] === "argus" && (parts[1] === "run" || parts[1] === "run-review" || parts[1] === "inspector");
  const shared = here || onProject !== null ? null : onRun ? "#/argus/runs" : currentHref(hash, ["#/argus", ...ALL_EXTRACTIONS.map(([href]) => href)]);

  const projects = useQuery(projectsQuery).data;
  // The first four show at once; the ones people added come with the list.
  const projectRows = projects ?? PROJECT_IDS.map((id) => ({ project_id: id, name: PROJECT_NAMES[id], open_review: 0 }));
  // A longer list is cut: the first ones and the open one stay, the rest is one click away on the page of all projects.
  const cut = projectRows.length > PROJECTS_SHOWN;
  const inPane = projectRows.filter((p, i) => !cut || i < PROJECTS_SHOWN - 1 || p.project_id === onProject);
  const waitsElsewhere = projectRows.reduce((n, p) => n + (inPane.includes(p) ? 0 : p.open_review), 0);
  // The same list the extraction's Review page shows, so both say the same number: what waits for a second person is not counted.
  const open = useOpenValues(runId);
  const stateOf = useWorkspaceStates();
  const going = useRuns().runs?.some((r) => r.run_id === runId && r.status === "running");
  const pageState = (page: string): WorkspaceState => ({ waiting: page === "Review" ? open ?? 0 : 0, running: page === "Progress" && going ? 1 : 0 });

  return (
    <aside className="wb-list" aria-label="Argus View" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <nav className="wb-list-body" aria-label="Argus View screens">
        <h2 className="wb-name">Argus View</h2>
        <PaneGroup title="Extraction" add={{ href: "#/argus/new", label: "New extraction" }}>
          <PaneRow name="Overview" to="#/argus" current={shared === "#/argus" && "page"} />
          {extractionPages(flowId, runId).map((p) => <PaneRow key={p.label} name={p.label} to={p.href} count={p.label === "Review" ? open : null} current={here === p.label && "page"} state={pageState(p.label)} />)}
        </PaneGroup>
        <PaneGroup title="All extractions">
          {ALL_EXTRACTIONS.map(([to, name]) => <PaneRow key={to} name={name} to={to} count={to === "#/argus/review" ? inboxCount : null} current={shared === to && "page"} state={stateOf("argus", to)} />)}
        </PaneGroup>
        <PaneGroup title="Projects" add={{ href: "#/argus/projects/new", label: "New project", current: onProject === "new" }} sub>
          {inPane.map((p) => <PaneRow key={p.project_id} name={p.name} to={projectHref(p.project_id)} count={p.open_review} current={onProject === p.project_id && "page"} icon={false} />)}
          {cut && <PaneRow name={`All ${projectRows.length} projects`} to="#/argus/projects" count={waitsElsewhere} current={onProject === "" && "page"} icon={false} />}
        </PaneGroup>
      </nav>
    </aside>
  );
}
