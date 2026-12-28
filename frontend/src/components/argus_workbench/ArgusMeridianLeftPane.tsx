import { PageIcon, PaneIcon } from "../Icon";
import { useQuery } from "@tanstack/react-query";
import { flowStepOf } from "../../lib/argusFlow";
import { PROJECT_IDS, PROJECT_NAMES, projectHref, projectsQuery } from "../../lib/argusProjects";
import { useRuns } from "../../lib/hubData";
import { stateProps, type WorkspaceState } from "../../lib/runningNow";
import { ARGUS_SCREENS, currentHref } from "../../lib/sidebar";
import { useWorkspaceStates } from "../../lib/useInbox";
import { useOpenValues } from "../../lib/useOpenValues";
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

/** A row with a count gets no tooltip: the count is of values, the tooltip of tasks. */
function Row({ to, name, count, current, sub = false, state }: { to: string | null; name: string; count?: number | null; current: boolean; sub?: boolean; state?: WorkspaceState }) {
  if (!to) return <li><span className="ag-nav-off"><span><PageIcon page={name} />{name}</span></span></li>;
  return (
    <li>
      <a className="ag-nav-link" href={to} {...(state && stateProps(state))} {...(count != null && { title: undefined })} aria-current={current ? "page" : undefined}>
        <span>{!sub && <PaneIcon page={name} />}{name}</span>
        {count ? <>{" "}<span className="ag-nav-count">{count.toLocaleString("en-US")}</span></> : null}
      </a>
    </li>
  );
}

/** Argus's left pane, read from the top down: one extraction (the overview, then its pages in the order of the work),
 * everything across extractions, the projects (Steffen 2026-12-22). A page the extraction has not reached is shown without a link. */
export function ArgusMeridianLeftPane({ hash, flowId, inboxCount, extraction, onPick }: Props) {
  const parts = hash.replace(/^#\/?/, "").split("/");
  const runId = extraction.startsWith("run:") ? extraction.slice(4) : null;
  const here = extractionPage(parts, extraction);
  const onProject = parts[0] === "argus" && parts[1] === "projects" ? parts[2] ?? PROJECT_IDS[0] : null;
  // A run that is not that extraction (a theme run) has no page above: it belongs to Run history, as the Inspector's list of runs does.
  const onRun = parts[0] === "argus" && (parts[1] === "run" || parts[1] === "run-review" || parts[1] === "inspector");
  const shared = here || onProject ? null : onRun ? "#/argus/runs" : currentHref(hash, ["#/argus", ...ALL_EXTRACTIONS.map(([href]) => href)]);

  const projects = useQuery(projectsQuery).data;
  // The first four show at once; the ones people added come with the list.
  const projectRows = projects ?? PROJECT_IDS.map((id) => ({ project_id: id, name: PROJECT_NAMES[id], open_review: 0 }));
  // The same list the extraction's Review page shows, so both say the same number: what waits for a second person is not counted.
  const open = useOpenValues(runId);
  const stateOf = useWorkspaceStates();
  const going = useRuns().runs?.some((r) => r.run_id === runId && r.status === "running");
  const pageState = (page: string): WorkspaceState => ({ waiting: page === "Review" ? open ?? 0 : 0, running: page === "Progress" && going ? 1 : 0 });

  return (
    <aside className="wb-list ag-pd-left" aria-label="Argus View" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <h2 className="wb-name">Argus View</h2>
      <nav aria-label="Argus View screens">
        <div className="ag-nav-group" role="group" aria-label="Extraction">
          <div className="ag-nav-label">
            <span>Extraction</span>
            <a href="#/argus/new" aria-label="New extraction">New</a>
          </div>
          <ul>
            <Row to="#/argus" name="Overview" current={shared === "#/argus"} />
            {extractionPages(flowId, runId).map((p) => <Row key={p.label} to={p.href} name={p.label} count={p.label === "Review" ? open : null} current={here === p.label} state={pageState(p.label)} />)}
          </ul>
        </div>

        <div className="ag-nav-group" role="group" aria-label="All extractions">
          <div className="ag-nav-label">All extractions</div>
          <ul>
            {ALL_EXTRACTIONS.map(([to, name]) => <Row key={to} to={to} name={name} count={to === "#/argus/review" ? inboxCount : null} current={shared === to} state={stateOf("argus", to)} />)}
          </ul>
        </div>

        <div className="ag-nav-group" role="group" aria-label="Projects">
          <div className="ag-nav-label">
            <span>Projects</span>
            <a href="#/argus/projects/new" aria-label="New project" aria-current={onProject === "new" ? "page" : undefined}>New</a>
          </div>
          <ul className="wb-sub">
            {projectRows.map((p) => <Row key={p.project_id} to={projectHref(p.project_id)} name={p.name} count={p.open_review} current={onProject === p.project_id} sub />)}
          </ul>
        </div>
      </nav>
    </aside>
  );
}
