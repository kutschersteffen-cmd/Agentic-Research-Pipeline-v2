import type { RunManifest } from "../types";
import { isToday, type InboxTask } from "./inbox";
import { WORKSPACES, type WorkspaceId } from "./processes";
import { decisionRunType, progressUnit, runTypeLabel } from "./runs";

// What Home's "Runs today" shows of a run.

/** Runs that fill the list of companies and their reports; Data Hub's `runTypes` leaves them out. */
const DATA_HUB_RUNS = ["identity", "discovery"];

/** The workspace a run belongs to, by its run type, as in the Inbox; undefined for a type no workspace lists. */
export const workspaceOf = (run: RunManifest) => WORKSPACES.find((w) => (w.id === "dataHub" ? DATA_HUB_RUNS : w.runTypes).includes(decisionRunType(run)));

export type WorkspaceState = { waiting: number; running: number };

/** The pages that have tasks of their own, and per workspace the page that shows its runs and every other task. Data Hub has none: its
 * identity and discovery runs open in Argus View, so they colour only the workspace. */
const TASK_PAGES = ["#/argus/review", "#/proxybeacon", "#/stewardship/review", "#/transitionBarrier", "#/release", "#/dataHub"];
const RUN_PAGE: Partial<Record<WorkspaceId, string>> = {
  argus: "#/argus/runs", rdLab: "#/rdLab", stewardiq: "#/stewardship/review", transitionIntel: "#/transitionBarrier",
};
function pageOf(id: WorkspaceId, task: InboxTask): string | undefined {
  if (task.id.startsWith("items:security:")) return "#/securityMaster";
  const path = task.href.split("?")[0];
  return TASK_PAGES.find((page) => path === page || path.startsWith(page + "/")) ?? RUN_PAGE[id];
}

/** What waits for the person in a workspace (Inbox tasks) and how many of its runs go now; with `page`, only what that page shows. */
export function workspaceState(id: WorkspaceId, tasks: InboxTask[], runs: RunManifest[], page?: string): WorkspaceState {
  const { name } = WORKSPACES.find((w) => w.id === id)!;
  return {
    waiting: tasks.filter((t) => t.workspace === name && (!page || page === pageOf(id, t))).length,
    running: page && page !== RUN_PAGE[id] ? 0 : runs.filter((r) => r.status === "running" && workspaceOf(r)?.id === id).length,
  };
}

/** The colour and the tooltip of a link in the navigation: amber when something waits for the person, else blue while a run goes. */
export const stateProps = ({ waiting, running }: WorkspaceState) => ({
  "data-state": waiting > 0 ? "waiting" : running > 0 ? "running" : undefined,
  title: [waiting > 0 && `${waiting} waiting for you`, running > 0 && `${running} running`].filter(Boolean).join(", ") || undefined,
});

/** The runs that go now, newest first, then the ones that finished today. */
export function runsToday(runs: RunManifest[]): RunManifest[] {
  const newest = (a: RunManifest, b: RunManifest) => b.updated_at.localeCompare(a.updated_at);
  return [...runs.filter((r) => r.status === "running").sort(newest), ...runs.filter((r) => r.status === "completed" && isToday(r.updated_at)).sort(newest)];
}

/** The name a run was given (its theme or schema), else what kind of run it is. */
export function runName({ params, ...run }: RunManifest): string {
  const given = params?.theme_name ?? params?.schema_name;
  return typeof given === "string" && given ? given : runTypeLabel(decisionRunType({ ...run, params }));
}

/** Where a run and its result are read. */
export function runHref(run: RunManifest): string {
  const [type, id] = [decisionRunType(run), encodeURIComponent(run.run_id)];
  if (type === "theme") return `#/theme/${id}`;
  if (type === "presentation" && run.params?.report_id) return `#/agent?mode=presentation&id=${encodeURIComponent(String(run.params.report_id))}`;
  if (type === "rfp" && run.params?.project_id) return `#/agent?mode=rfp&project=${run.params.project_id}`;
  if (type === "report_draft" && run.params?.report_id) return `#/stewardiq/reports/reports/${encodeURIComponent(String(run.params.report_id))}`;
  return type === "extraction" || type === "transition_plan" ? `#/argus/run/${id}` : `#/argus/runs?run=${id}`;
}

/** Whether the page at `hash` shows this run. Presentations and RFP answers have pages of their own, named after the report or the
 * project; the run of an uploaded RFP does not know its project, so every RFP page counts. */
export function onRunPage(run: RunManifest, hash: string): boolean {
  if (run.run_type === "presentation" && run.params?.report_id) return hash.includes(encodeURIComponent(String(run.params.report_id)));
  if (run.run_type === "report_draft" && run.params?.report_id) return hash.includes(encodeURIComponent(String(run.params.report_id)));
  if (run.run_type !== "rfp") return hash.includes(encodeURIComponent(run.run_id));
  const page = new URLSearchParams(hash.split("?")[1]);
  return page.get("mode") === "rfp" && (!run.params?.project_id || page.get("project") === String(run.params.project_id));
}

/** How far a running run is: `25 of 40 companies` and its share in percent. */
export function runProgress(run: RunManifest): { percent: number; text: string } {
  const [read, all] = [run.completed_count + run.failed_count, run.company_count];
  return all > 0 ? { percent: Math.round((100 * read) / all), text: `${read} of ${all} ${progressUnit(run.run_type)}` } : { percent: 0, text: "Started" };
}
