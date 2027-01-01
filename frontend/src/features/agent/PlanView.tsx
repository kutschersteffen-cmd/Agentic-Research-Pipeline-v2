import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { ACTIVE, canReplan, resultHref, reviewHref, stepRows, type CallStatus, type Plan, type ProjectGaps } from "../../lib/plans";
import { planStepDetail, planStepText, PROJECT_STEPS, type Step } from "./answer";
import { Question } from "./ChatView";
import { ExportMenu } from "./ExportMenu";
import type { TurnFile } from "../../lib/turnExport";
import { Icon } from "../../components/Icon";
import { projectsQuery } from "../../lib/argusProjects";
import { FileSteps, FromTask, Gaps, WillRead } from "./PlanTask";

const CALL_TEXT: Record<CallStatus, string> = {
  pending: "Next", running: "Running", awaiting_review: "Your review", done: "Done", failed: "Failed", cancelled: "Stopped",
};
const count = (n: number): string => (n === 1 ? "One step." : `${["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight"][n] ?? n} steps. Each one builds on the steps before.`);

/** What the plan is at, in one line above its steps. */
function planLine(plan: Plan): string {
  const rows = stepRows(plan);
  const at = rows.find((r) => r.status !== "done");
  switch (plan.status) {
    case "draft": {
      const change = plan.previous_scripts.at(-1);
      const asked = change?.version === plan.version - 1 ? change.instruction : undefined; // the newest version came from the person's words
      return asked ? `ARP changed the steps as you asked: “${asked}”. Please check them again.` : count(rows.length);
    }
    case "approved": return "Approved. The plan has not started yet.";
    case "running": return `Approved. Step ${at?.step.seq ?? rows.length} of ${rows.length} is running. You can leave this page, the plan goes on.`;
    case "awaiting_review": return `Step ${at?.step.seq ?? rows.length} of ${rows.length} waits for your review.`;
    case "done": return rows.some((r) => r.step.kind === "list_gaps") ? "The plan is done." : "The plan is done. Each step links to its result.";
    case "cancelled": return "The plan was stopped.";
    case "failed": return `The plan stopped at step ${at?.step.seq ?? rows.length}. The finished steps are kept.`;
  }
}

/** The steps of the plan for the Steps pane. */
export function planSteps(plan: Plan, changing = false): Step[] {
  if (plan.status === "draft") return [{ mark: "ok", text: "Drafted the plan", detail: plan.dry_run.length === 1 ? "1 step" : `${plan.dry_run.length} steps` }, changing ? { mark: "wait", text: "You are changing the steps" } : { mark: "wait", text: "Your approval", detail: "Nothing has run yet" }, { mark: "idle", text: "Run the plan" }];
  const mark: Record<CallStatus, Step["mark"]> = { pending: "idle", running: "run", awaiting_review: "wait", done: "ok", failed: "flag", cancelled: "idle" };
  return [
    { mark: "ok", text: plan.approved_by ? `Approved by ${plan.approved_by}` : "Approved" },
    ...stepRows(plan).map(({ step, status }): Step => ({ mark: mark[status], text: planStepText(step.kind), detail: status === "awaiting_review" ? "Waits for your review" : undefined })),
  ];
}

/** The names behind the schema and theme ids of a plan's steps. Until they are there, or when they cannot be read, the step shows the id. */
function useStepNames(plan: Plan): Record<string, string> {
  const schemas = useQuery({ queryKey: ["argus", "schemas", "list"], queryFn: () => api.listSchemas(), staleTime: 60_000 });
  const themes = useQuery({ queryKey: ["taxonomies"], queryFn: async () => (await api.listTaxonomies()).taxonomies as { taxonomy_id: string; name?: string }[] });
  const projects = useQuery({ ...projectsQuery, enabled: plan.dry_run.some((s) => PROJECT_STEPS.has(s.kind)) });
  const rows = (v: unknown) => (Array.isArray(v) ? v : []);
  return Object.fromEntries([
    ...rows(schemas.data).map((s) => [s.schema_id, s.name]),
    ...rows(projects.data).map((p) => [p.project_id, p.name]),
    ...rows(themes.data).flatMap((t) => (t.name ? [[t.taxonomy_id, t.name]] : [])),
  ]);
}

const stateOf = (plan: Plan, status: CallStatus) => (plan.status === "draft" || plan.status === "approved" ? "Planned" : CALL_TEXT[status]);

/** The plan as a file: its question, what it is at, who approved it, and its steps with their settings. */
export function planFile(plan: Plan, names: Record<string, string> = {}): TurnFile {
  const approved = plan.approved_by ? `Approved by ${plan.approved_by}.` : "Nobody has approved this plan yet.";
  const rows = stepRows(plan).map(({ step, status, call }) => ({
    step: step.seq, task: planStepText(step.kind), settings: planStepDetail(step, names), state: stateOf(plan, status), ...((plan.calls?.length ?? 0) > 0 && { run: call?.run_id ?? null }),
  }));
  return { turn_id: plan.id.replace("plan_", ""), question: plan.brief, route: "plan", narrative: [planLine(plan), approved, plan.error].filter(Boolean).join("\n\n"), checked: false, result: { steps: rows } } as unknown as TurnFile;
}

/** How a person changes the steps of a draft: in words in the chat box, or the stored steps by hand. */
export type PlanChange = "words" | "hand";

/** A research plan in the conversation: its brief, its steps in plain words, and the one decision that is open. The steps are
 * changed either in words, in the chat box, or by hand, here: one at a time, so that neither overwrites the other. */
export function PlanView({ plan, canAsk, busy, act, changing, onChanging, onDeck }: {
  plan: Plan; canAsk: boolean; busy: boolean; changing: PlanChange | null;
  onChanging: (how: PlanChange | null) => void;
  act: (fn: () => Promise<unknown>) => Promise<boolean>;
  onDeck: () => void;
}) {
  const [edited, setEdited] = useState<string | null>(null); // the stored steps with the person's edits
  const script = edited ?? plan.script;
  const byHand = changing === "hand";
  const names = useStepNames(plan);
  const active = ACTIVE.has(plan.status);
  return (
    <article className="ag-turn">
      <Question text={plan.brief} />
      {plan.source_ask && <p className="ag-lead"><a href={`#/agent/ask/${encodeURIComponent(plan.source_ask.thread_id)}`}>From the question: {plan.source_ask.question}</a></p>}
      {plan.task && <FromTask task={plan.task} />}
      {plan.source_exploration_id && plan.source_exploration && (
        <p className="ag-lead"><a href={`#/agent/exploration/${encodeURIComponent(plan.source_exploration_id)}`}>From the calculation: {plan.source_exploration.question}</a></p>
      )}
      <p className={plan.status === "running" ? "ag-work" : undefined} role="status">{planLine(plan)}</p>
      {stepRows(plan).map(({ step, status, call }) => step.kind === "list_gaps" && status === "done" && <Gaps key={step.seq} result={call!.result as ProjectGaps} />)}
      {plan.task && <><FileSteps task={plan.task} over={["done", "failed", "cancelled"].includes(plan.status)} /><h3>Plan</h3></>}
      {!byHand ? (
        <ol className="ag-plan">
          {stepRows(plan).map(({ step, status, call }) => {
            const href = call && (status === "awaiting_review" ? reviewHref(call) : status === "done" ? resultHref(call) : null);
            return (
              <li key={step.seq}>
                <span className="mono">{step.seq}</span>
                <b>{planStepText(step.kind)}</b>
                <span className={`ag-plan-state ag-plan-${status}`}>{stateOf(plan, status)}</span>
                <small>{planStepDetail(step, names)}{plan.status === "draft" && step.kind === "read_reports" && <WillRead step={step} />}{href && <> <a href={href}>{status === "done" ? "Open the result" : "Review it"}</a></>}</small>
              </li>
            );
          })}
        </ol>
      ) : (
        <form className="ag-edit" onSubmit={async (e) => { e.preventDefault(); if (await act(() => api.editPlan(plan.id, script))) { setEdited(null); onChanging(null); } }}>
          <label htmlFor="agent-edit">Steps as ARP stores them</label>
          <textarea id="agent-edit" className="mono" autoFocus value={script} onChange={(e) => setEdited(e.target.value)} />
          <div className="ag-next">
            <button type="button" className="secondary ag-btn" disabled={busy} onClick={() => { setEdited(null); onChanging("words"); }}>Cancel</button>
            <button type="submit" className="ag-btn" disabled={busy} aria-busy={busy}><Icon name="Save" />Save steps</button>
          </div>
        </form>
      )}
      {!byHand && <div className="ag-next"><ExportMenu turn={planFile(plan, names)} /></div>}
      {plan.status === "failed" && plan.error && <p className="error-text" role="alert">{plan.error}</p>}
      {canAsk && !byHand && (
        plan.status === "draft" && changing ? (
          <div key="change" className="ag-dec" data-box="decision">
            <p><b>What should be different?</b><br />Describe it in the box below. Nothing runs yet.</p>
            <button type="button" className="secondary ag-btn" disabled={busy} onClick={() => onChanging("hand")}><Icon name="Edit" />Edit the stored steps</button>
            <button type="button" className="secondary ag-btn" disabled={busy} onClick={() => onChanging(null)}>Cancel</button>
          </div>
        ) : plan.status === "draft" ? (
          <div className="ag-dec" data-box="decision">
            <p><b>Run this plan?</b><br />Nothing starts before you approve it.</p>
            <button type="button" className="secondary ag-btn" disabled={busy} onClick={() => onChanging("words")}>Change steps</button>
            <button type="button" className="ag-btn" disabled={busy} aria-busy={busy} onClick={() => act(async () => { await api.approvePlan(plan.id); await api.runPlan(plan.id); })}><Icon name="Approve" />Approve and run</button>
          </div>
        ) : (
          <div className="ag-next">
            {plan.status === "approved" && <button type="button" className="ag-btn" disabled={busy} aria-busy={busy} onClick={() => act(() => api.runPlan(plan.id))}><Icon name="Start" />Run the plan</button>}
            {active && <button type="button" className="secondary ag-btn" disabled={busy} aria-busy={busy} onClick={() => act(() => api.cancelPlan(plan.id))}><Icon name="Stop" />Stop the plan</button>}
            {plan.status === "failed" && <button type="button" className="ag-btn" disabled={busy} aria-busy={busy} onClick={() => act(() => api.runPlan(plan.id))}>Continue from this step</button>}
            {canReplan(plan) && <button type="button" className="secondary ag-btn" disabled={busy} aria-busy={busy} onClick={() => act(() => api.replanPlan(plan.id))}>Draft new steps</button>}
            {plan.status === "done" && <button type="button" className="secondary ag-btn" disabled={busy} onClick={onDeck}><Icon name="Analytics" />Make a presentation</button>}
          </div>
        )
      )}
    </article>
  );
}
