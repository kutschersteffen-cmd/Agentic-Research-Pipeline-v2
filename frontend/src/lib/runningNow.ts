import type { RunManifest } from "../types";
import { STAGES, type CompanyProgress, type RunProgress, type Stage } from "./runTrace";
import { decisionRunType, runTypeLabel } from "./runs";
import { WORKSPACES } from "./processes";

// What Home's "Running now" table shows for one running run: its title and where it stands. Pure functions of the run and its `/progress`.

type Segment = "done" | "now" | "failed" | "todo";
export type StepBar = { segments: Segment[]; text: string; failed: boolean };

const MAX_UNTRACED_SEGMENTS = 10;

/** A run is traced when some company has a stage that started. */
const isTraced = (p: RunProgress | undefined): p is RunProgress =>
  !!p && p.companies.some((c) => STAGES.some((s) => c.stages[s]?.status && c.stages[s].status !== "not_reached"));

const some = (cs: CompanyProgress[], stage: Stage, status: string) => cs.some((c) => c.stages[stage]?.status === status);

/** The stage a traced run is in: the last one running in any company, else the first failed one, else the first one
 * not finished in every company (the last stage when all are). */
function currentStage(cs: CompanyProgress[]): { index: number; failed: boolean } {
  const running = STAGES.map((s) => some(cs, s, "running")).lastIndexOf(true);
  if (running >= 0) return { index: running, failed: false };
  const failed = STAGES.findIndex((s) => some(cs, s, "failed"));
  if (failed >= 0) return { index: failed, failed: true };
  const open = STAGES.findIndex((s) => !cs.every((c) => ["done", "skipped"].includes(c.stages[s]?.status)));
  return { index: open >= 0 ? open : STAGES.length - 1, failed: false };
}

/** The step bar of a running or pending run, with its text (`extract 3/5`, `companies 4/10` or `queued`). */
export function stepBar(run: RunManifest, progress: RunProgress | undefined): StepBar {
  const traced = isTraced(progress);
  const count = traced ? STAGES.length : Math.min(run.company_count, MAX_UNTRACED_SEGMENTS);
  if (run.status === "pending") return { segments: Array(count).fill("todo"), text: "queued", failed: false };
  if (traced) {
    const { index, failed } = currentStage(progress.companies);
    const at = (i: number): Segment => (i < index ? "done" : i > index ? "todo" : failed ? "failed" : "now");
    return { segments: STAGES.map((_, i) => at(i)), text: failed ? `${STAGES[index]} failed` : `${STAGES[index]} ${index + 1}/${STAGES.length}`, failed };
  }
  const finished = run.completed_count + run.failed_count;
  const done = Math.round((finished / run.company_count) * count);
  return {
    segments: Array.from({ length: count }, (_, i): Segment => (i < done ? "done" : i === done ? "now" : "todo")),
    text: `companies ${finished}/${run.company_count}`,
    failed: false,
  };
}

/** The workspace a run belongs to, by its run type; undefined for a type no workspace lists. */
export const workspaceOf = (run: RunManifest) => WORKSPACES.find((w) => w.runTypes.includes(decisionRunType(run)));

/** A run's title: `<workspace>: <run type>[, <schema name>]`, and where it links (the Monitor for extraction runs). */
export function runTitle(run: RunManifest): { text: string; href: string } {
  const type = decisionRunType(run);
  const workspace = workspaceOf(run)?.name ?? "Agent";
  const schema = run.params?.schema_name;
  const id = encodeURIComponent(run.run_id);
  return {
    text: `${workspace}: ${runTypeLabel(type)}${typeof schema === "string" && schema ? `, ${schema}` : ""}`,
    href: type === "extraction" || type === "transition_plan" ? `#/argus/run/${id}` : `#/argus/runs?run=${id}`,
  };
}
