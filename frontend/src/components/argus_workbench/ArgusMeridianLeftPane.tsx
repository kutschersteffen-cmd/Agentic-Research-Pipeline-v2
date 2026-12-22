import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { flowStepOf } from "../../lib/argusFlow";
import { PROJECT_IDS, PROJECT_NAMES, projectHref, projectsQuery } from "../../lib/argusProjects";
import { label } from "../../lib/argusStart";
import { queryKeys } from "../../lib/queryClient";
import { ARGUS_SCREENS, currentHref } from "../../lib/sidebar";
import type { ArgusDraft, RunManifest } from "../../types";
import { SETUP_PAGES, studyPages } from "../workbench/flowSteps";

interface Props {
  hash: string;
  runs: RunManifest[];
  drafts: ArgusDraft[];
  /** The active study's extraction, when it has one: its setup pages are reachable. */
  flowId: string | null;
  /** Every open value of Argus, all studies and projects. */
  inboxCount: number;
  /** The active study: `run:<run id>` or `flow:<draft id>`. */
  selectValue: string;
  onSelectContext: (value: string) => void;
  onPick: () => void;
}

/** Pages that are about every study: the pane's second group. */
const ALL_STUDIES: [string, string][] = [
  ["#/argus/review", "Open reviews"],
  ["#/argus/runs", "Run history"],
  ["#/argus/desk", "Research Desk"],
  ["#/argus/docs", "Documents"],
];

/** The study page a run address stands for. */
const RUN_PAGES: Record<string, string> = { glasbox: "Progress", review: "Review", run: "Results", "run-review": "Results", inspector: "Inspector" };

/** The entry of the active study that the address shows, null when the page is not about that study. */
function studyPage(parts: string[], selectValue: string): string | null {
  const [area, second, third] = parts;
  if (area !== "argus" || !second) return null;
  if (second === "settings") return SETUP_PAGES[1];
  if (second === "new" || !ARGUS_SCREENS.has(second)) return SETUP_PAGES[flowStepOf(third)];
  if (second === "glasbox" && !third) return "Progress";
  return third && selectValue === `run:${decodeURIComponent(third)}` ? RUN_PAGES[second] ?? null : null;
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

/** Argus's left pane, read from the top down by what an entry covers: the overview, the active study and its pages, everything
 * across studies, the projects (Steffen 2026-12-22). A page the study has not reached is shown without a link. */
export function ArgusMeridianLeftPane({ hash, runs, drafts, flowId, inboxCount, selectValue, onSelectContext, onPick }: Props) {
  const studies = runs.filter((r) => r.run_type === "extraction"); // a study is an extraction run, not a theme or RFP run
  const parts = hash.replace(/^#\/?/, "").split("/");
  const runId = selectValue.startsWith("run:") ? selectValue.slice(4) : null;
  const here = studyPage(parts, selectValue);
  const onProject = parts[0] === "argus" && parts[1] === "projects" ? parts[2] ?? PROJECT_IDS[0] : null;
  // A run that is not the active study (a theme run) has no page above: it belongs to Run history, as the Inspector's list of runs does.
  const onRun = parts[0] === "argus" && (parts[1] === "run" || parts[1] === "run-review" || parts[1] === "inspector");
  const shared = here || onProject ? null : onRun ? "#/argus/runs" : currentHref(hash, ["#/argus", ...ALL_STUDIES.map(([href]) => href)]);

  const projects = useQuery(projectsQuery).data;
  // The first four show at once; the ones people added come with the list.
  const projectRows = projects ?? PROJECT_IDS.map((id) => ({ project_id: id, name: PROJECT_NAMES[id], open_review: 0 }));
  // The same list the study's Review page shows, so both say the same number.
  const open = useQuery({
    queryKey: [...queryKeys.reviewItems, "argus", runId],
    queryFn: () => api.listReviewItems(runId!).then((r) => r.items),
    enabled: !!runId,
  }).data?.length;

  const unlisted = selectValue.startsWith("flow:") && !drafts.some((d) => `flow:${d.flow_id}` === selectValue);

  return (
    <aside className="wb-list ag-pd-left" aria-label="Argus View" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <h2>Argus View</h2>
      <nav aria-label="Argus View screens">
        <ul>
          <Row to="#/argus" name="Overview" current={shared === "#/argus"} />
        </ul>

        <div className="ag-nav-group" role="group" aria-label="Active study">
          <div className="ag-nav-label">
            <label htmlFor="ag-active-study">Active study</label>
            <a href="#/argus/new" aria-label="New study">New</a>
          </div>
          <select id="ag-active-study" className="ag-pd-select" aria-label="Switch active Argus study or run" value={selectValue} onChange={(e) => onSelectContext(e.target.value)}>
            {studies.length === 0 && drafts.length === 0 && !unlisted && <option value="">No active study</option>}
            {unlisted && <option value={selectValue}>New draft</option>}
            {studies.length > 0 && (
              <optgroup label="Extraction runs">
                {/* the newest 20, and the one the address names even when it is older */}
                {studies.filter((r, i) => i < 20 || selectValue === `run:${r.run_id}`).map((r) => (
                  <option key={r.run_id} value={`run:${r.run_id}`}>
                    {label(r)} · {r.status.replace(/_/g, " ")} · {r.run_id.replace(/^extraction_/, "")}
                  </option>
                ))}
              </optgroup>
            )}
            {drafts.length > 0 && (
              <optgroup label="Draft studies">
                {drafts.map((d) => (
                  <option key={d.flow_id} value={`flow:${d.flow_id}`}>
                    Draft · {d.companies.length > 0 ? `${d.companies.length} ${d.companies.length === 1 ? "company" : "companies"}` : "no companies yet"} · {d.flow_id.slice(0, 6)}
                  </option>
                ))}
              </optgroup>
            )}
          </select>
          <ul>
            {studyPages(flowId, runId).map((p) => <Row key={p.label} to={p.href} name={p.label} count={p.label === "Review" ? open : null} current={here === p.label} />)}
          </ul>
        </div>

        <div className="ag-nav-group" role="group" aria-label="All studies">
          <div className="ag-nav-label">All studies</div>
          <ul>
            {ALL_STUDIES.map(([to, name]) => <Row key={to} to={to} name={name} count={to === "#/argus/review" ? inboxCount : null} current={shared === to} />)}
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
