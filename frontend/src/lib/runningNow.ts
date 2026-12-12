import type { RunManifest } from "../types";
import { STAGES, type CallSummary, type CompanyProgress, type RunProgress, type Stage } from "./runTrace";
import { decisionRunType, runTypeLabel } from "./runs";
import { WORKSPACES } from "./processes";

// What the Home page's "Running now" box shows for one running run (spec app-a1b-layout, slice 1): its title, a step bar
// and the tail of its log. Pure functions of the run, its `/progress` and its `/calls`.

type Segment = "done" | "now" | "failed" | "todo";
export type StepBar = { segments: Segment[]; text: string; failed: boolean };

const MAX_UNTRACED_SEGMENTS = 10;
const LOG_LINES = 3;

/** A run is traced when some company has a stage that started. */
export const isTraced = (p: RunProgress | undefined): p is RunProgress =>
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

/** The company whose calls the log shows: the first with a running stage, else the last one. */
export const logCompany = (p: RunProgress): CompanyProgress | undefined =>
  p.companies.find((c) => STAGES.some((s) => c.stages[s]?.status === "running")) ?? p.companies.at(-1);

const two = (n: number) => String(n).padStart(2, "0");
const clock = (iso: string) => {
  const d = new Date(iso);
  return `${two(d.getHours())}:${two(d.getMinutes())}`;
};

/** The last three calls, oldest first: `{time, text}` with `text` as `extract · Nucor · revenue · failed`. */
export function logLines(calls: CallSummary[], company: string): { time: string; text: string }[] {
  return [...calls]
    .sort((a, b) => (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : 0))
    .slice(-LOG_LINES)
    .map((c) => ({ time: clock(c.created_at), text: [c.stage, company, c.field_id, c.error && "failed"].filter(Boolean).join(" · ") }));
}

/** A run's title: `<workspace>: <run type>[, <schema name>]`, and where it links (the Monitor for extraction runs). */
export function runTitle(run: RunManifest): { text: string; href: string } {
  const type = decisionRunType(run);
  const workspace = WORKSPACES.find((w) => w.runTypes.includes(type))?.name ?? "Agent";
  const schema = run.params?.schema_name;
  const id = encodeURIComponent(run.run_id);
  return {
    text: `${workspace}: ${runTypeLabel(type)}${typeof schema === "string" && schema ? `, ${schema}` : ""}`,
    href: type === "extraction" || type === "transition_plan" ? `#/argus/monitor/${id}` : `#/history/${id}`,
  };
}
