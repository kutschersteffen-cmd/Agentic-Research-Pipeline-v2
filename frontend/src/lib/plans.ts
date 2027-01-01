/** Research Orchestrator plans as /api/plans serves them (plain dicts on the backend, so typed here). */
export type PlanStatus = "draft" | "approved" | "running" | "awaiting_review" | "done" | "failed" | "cancelled";
export type CallStatus = "pending" | "running" | "awaiting_review" | "done" | "failed" | "cancelled";

export interface DryRunStep { seq: number; kind: string; params: Record<string, unknown>; depends_on: number | null }
interface PreviousScript { version: number; script: string; error: string | null; /** What the person asked for in words. */ instruction?: string; replanned_at: string; replanned_by: string | null }
export interface PlanCall {
  seq: number; kind: string; params: Record<string, unknown>; status: CallStatus; run_id: string | null; result_ref: string | null;
  result?: unknown; // what a finished step returned
  // GET /api/plans/{id} only: when the call started, and its run's model and cost (null without a run).
  started_at?: string; model?: string | null; estimated_cost_usd?: number | null;
}
/** The task file a plan was drafted from, and who does each of its steps. */
export interface PlanTask {
  task_id: string; name: string; version: number;
  file_steps: { number: number; text: string; who: "arp" | "person" | "missing"; plan_steps: string[]; note: string }[];
}
/** What a finished `list_gaps` step returns. */
export interface CompanyGap {
  company_id: string; company: string; state: "no_report" | "not_read" | "read"; waiting: number; not_approved: number; nothing_found: number; not_disclosed: number;
}
export interface ProjectGaps { project_id: string; year: number | null; ready: number; gaps: CompanyGap[] }

export interface Plan {
  id: string;
  brief: string;
  script: string;
  dry_run: DryRunStep[];
  status: PlanStatus;
  approved_by: string | null;
  approved_at: string | null;
  error: string | null;
  version: number;
  previous_scripts: PreviousScript[];
  calls?: PlanCall[];
  created_at: string;
  /** The ask whose `Draft a plan` drafted it, and that ask's question and thread. */
  source_ask_id: string | null;
  source_ask: { question: string; thread_id: string } | null;
  /** The accepted exploration whose `Turn into a plan…` drafted it, and that exploration's question. */
  source_exploration_id: string | null;
  source_exploration: { question: string } | null;
  budget_usd?: number | null; // the plan budget, once the API serves it (agent-panel-code-mode slice 5)
  spent_usd?: number;
  task?: PlanTask | null; // GET /api/plans/{id} only
}

export const ACTIVE: ReadonlySet<PlanStatus> = new Set(["running", "awaiting_review"]);

/** Re-planning is offered only on a failed plan, and only when the owner asks. */
export const canReplan = (plan: Plan): boolean => plan.status === "failed";

/** One row per planned step: the stored call once the run reached it, else `pending`. */
export function stepRows(plan: Plan): { step: DryRunStep; status: CallStatus; call: PlanCall | null }[] {
  const bySeq = new Map((plan.calls ?? []).map((c) => [c.seq, c]));
  const rows = plan.dry_run.map((step) => {
    const call = bySeq.get(step.seq) ?? null;
    return { step, status: call?.status ?? ("pending" as CallStatus), call };
  });
  // Calls the dry run doesn't show (a data-dependent loop, or steps kept at re-planning): list those too.
  const planned = new Set(plan.dry_run.map((s) => s.seq));
  for (const call of plan.calls ?? []) {
    if (!planned.has(call.seq)) rows.push({ step: { seq: call.seq, kind: call.kind, params: call.params, depends_on: null }, status: call.status, call });
  }
  return rows.sort((a, b) => a.step.seq - b.step.seq);
}

/** The report builder with the report a step made (`result_ref` is `report:<id>`); null for any other result. */
const reportHref = (ref: string | null | undefined): string | null =>
  ref?.startsWith("report:") ? `#/agent?mode=presentation&id=${encodeURIComponent(ref.slice("report:".length))}` : null;

/** Where a finished step's result is shown: its run in Run History, or the screen that owns a run-less result. */
export function resultHref(call: PlanCall): string | null {
  if (call.run_id) return `#/history/${encodeURIComponent(call.run_id)}`;
  return reportHref(call.result_ref);
}

const REVIEW_TYPE: Record<string, string> = {
  universe_build: "theme",
  document_discovery: "discovery",
  extraction: "extraction",
  read_reports: "extraction",
};

/** Where a step waiting for review is reviewed; null for a kind with no review screen. */
export function reviewHref(call: PlanCall): string | null {
  const type = REVIEW_TYPE[call.kind];
  if (type && call.run_id) return `#/review/${type}/${encodeURIComponent(call.run_id)}`;
  return reportHref(call.result_ref);
}

/** The page of a task file, at one version or the newest. */
export const taskHref = (taskId: string, version?: number): string => `#/agent?mode=tasks&id=${encodeURIComponent(taskId)}${version ? `&version=${version}` : ""}`;

/** Why a company is on the list of what is missing. */
export function gapText(g: CompanyGap): string {
  if (g.state === "no_report") return "No report found";
  if (g.state === "not_read") return "Report not read yet";
  const values = (n: number) => `${n} ${n === 1 ? "value" : "values"}`;
  const fields = (n: number) => `${n} ${n === 1 ? "field" : "fields"}`;
  return [
    g.waiting > 0 && `${values(g.waiting)} waiting for a decision`,
    g.not_approved > 0 && `${values(g.not_approved)} accepted by ARP, not yet approved by a person`,
    g.not_disclosed > 0 && `${fields(g.not_disclosed)} not in the report, confirmed`,
    g.nothing_found > 0 && `${fields(g.nothing_found)}: nothing found`,
  ].filter(Boolean).join(". ");
}
