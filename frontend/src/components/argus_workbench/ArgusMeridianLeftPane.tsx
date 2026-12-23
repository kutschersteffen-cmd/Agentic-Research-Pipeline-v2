import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { flowStepOf } from "../../lib/argusFlow";
import { waitsForSecond } from "../../lib/reviewRows";
import { PROJECT_IDS, PROJECT_NAMES, projectHref, projectsQuery } from "../../lib/argusProjects";
import { queryKeys } from "../../lib/queryClient";
import { useMe } from "../../lib/reviewer";
import { ARGUS_SCREENS, currentHref } from "../../lib/sidebar";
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
  ["#/argus/docs", "Documents"],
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

function Row({ to, name, count, current }: { to: string | null; name: string; count?: number | null; current: boolean }) {
  if (!to) return <li><span className="ag-nav-off">{name}</span></li>;
  return (
    <li>
      <a className="ag-nav-link" href={to} aria-current={current ? "page" : undefined}>
        <span>{name}</span>
        {count ? <>{" "}<span className="ag-nav-count">{count}</span></> : null}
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
  const me = useMe();
  const open = useQuery({
    queryKey: [...queryKeys.reviewItems, "argus", runId],
    queryFn: () => api.listReviewItems(runId!).then((r) => r.items),
    enabled: !!runId,
  }).data?.filter((i) => !waitsForSecond(i, me)).length;

  return (
    <aside className="wb-list ag-pd-left" aria-label="Argus View" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <h2>Argus View</h2>
      <nav aria-label="Argus View screens">
        <div className="ag-nav-group" role="group" aria-label="Extraction">
          <div className="ag-nav-label">
            <span>Extraction</span>
            <a href="#/argus/new" aria-label="New extraction">New</a>
          </div>
          <ul>
            <Row to="#/argus" name="Overview" current={shared === "#/argus"} />
            {extractionPages(flowId, runId).map((p) => <Row key={p.label} to={p.href} name={p.label} count={p.label === "Review" ? open : null} current={here === p.label} />)}
          </ul>
        </div>

        <div className="ag-nav-group" role="group" aria-label="All extractions">
          <div className="ag-nav-label">All extractions</div>
          <ul>
            {ALL_EXTRACTIONS.map(([to, name]) => <Row key={to} to={to} name={name} count={to === "#/argus/review" ? inboxCount : null} current={shared === to} />)}
          </ul>
        </div>

        <div className="ag-nav-group" role="group" aria-label="Projects">
          <div className="ag-nav-label">
            <span>Projects</span>
            <a href="#/argus/projects/new" aria-label="New project" aria-current={onProject === "new" ? "page" : undefined}>New</a>
          </div>
          <ul>
            {projectRows.map((p) => <Row key={p.project_id} to={projectHref(p.project_id)} name={p.name} count={p.open_review} current={onProject === p.project_id} />)}
          </ul>
        </div>
      </nav>
    </aside>
  );
}
