import { useState, type ReactNode } from "react";
import { AgentBoard } from "../../components/AgentBoard";
import { budgetLine, chipLabel, lineDiff, scriptLines, stepState, usd } from "../../lib/agent";
import { stepRows, type Plan } from "../../lib/plans";
import { when } from "../../lib/runs";
import { StatusPill } from "../../components/StatusPill";

const Chip = ({ status }: { status: string }) => <StatusPill status={status} text={chipLabel(status)} />;

/** A folded part of the Steps pane; its content is built only once it is opened. */
export function Fold({ title, children }: { title: string; children: () => ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <details className="ag-fold" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{title}</summary>
      {open && children()}
    </details>
  );
}

/** The record behind a plan, folded under its steps: the board, who approved it and what it cost, the stored steps, the last change. */
export function PlanRecord({ plan }: { plan: Plan }) {
  return (
    <>
      <Fold title="Board">{() => <AgentBoard key={plan.id} planId={plan.id} planStatus={plan.status} idPrefix="agent-board" />}</Fold>
      <Fold title="Approval, models and cost">{() => <Audit plan={plan} />}</Fold>
      {plan.previous_scripts.length > 0 && <Fold title="What the new steps changed">{() => <Diff plan={plan} />}</Fold>}
      <Fold title="Steps as ARP stores them">
        {() => (
          <pre className="mono agent-script" aria-label="Plan steps, read-only">
            {scriptLines(plan.script).map((l) => (
              <span key={l.n} className="agent-script-line"><span className="agent-ln" aria-hidden="true">{l.n}</span><span>{l.text}{"\n"}</span></span>
            ))}
          </pre>
        )}
      </Fold>
    </>
  );
}

/** Each planned step against the stored calls, then, after a re-plan, the previous script against this one. */
function Diff({ plan }: { plan: Plan }) {
  const prev = plan.previous_scripts.at(-1);
  const diff = prev ? lineDiff(prev.script, plan.script) : null;
  return (
    <>
      <h3 className="agent-stage-h">Steps</h3>
      <ol className="agent-diff-steps">
        {stepRows(plan).map(({ step, call }) => {
          const state = stepState(plan.status, call !== null);
          return (
            <li key={step.seq}>
              <span className="muted">Step {step.seq}</span> <span className="mono">{step.kind}</span>{" "}
              <span className={`agent-step-state agent-step-${state}`}>{state}</span>
              {call && <> <Chip status={call.status} /></>}
            </li>
          );
        })}
      </ol>
      {prev && diff ? (
        <>
          <h3 className="agent-stage-h mono" aria-label={`${diff.removed} lines removed, ${diff.added} added`}>-{diff.removed} +{diff.added}</h3>
          <p className="muted agent-diff-caption">Steps version {prev.version} against version {plan.version}</p>
          <pre className="mono agent-diff" aria-label={`Steps diff, version ${prev.version} to ${plan.version}`}>
            {diff.lines.map((l, k) => (
              <span key={k} className={l.op === "-" ? "agent-diff-del" : l.op === "+" ? "agent-diff-add" : undefined}><span>{l.op}</span><span>{l.text}{"\n"}</span></span>
            ))}
          </pre>
        </>
      ) : (
        <p className="muted">No re-plan yet, so there are no earlier steps to compare.</p>
      )}
    </>
  );
}

/** Who approved the plan and when, what it spent, and one row per stored call. */
function Audit({ plan }: { plan: Plan }) {
  const calls = plan.calls ?? [];
  return (
    <>
      <p className="agent-audit-line">
        {plan.approved_by ? (
          <>Approved by <strong>{plan.approved_by}</strong>{plan.approved_at && <> on <time dateTime={plan.approved_at}>{when(plan.approved_at)}</time></>}</>
        ) : (
          "Not approved yet."
        )}
      </p>
      {plan.spent_usd !== undefined && <p className="agent-audit-line">{budgetLine(plan.spent_usd, plan.budget_usd)}</p>}
      {calls.length === 0 ? (
        <p className="muted">No step has started yet.</p>
      ) : (
        <ol className="agent-audit" aria-label="Calls">
          {calls.map((c) => (
            <li key={c.seq} className="agent-audit-row">
              <div className="agent-audit-head">
                <span className="muted">Step {c.seq}</span> <span className="mono">{c.kind}</span> <Chip status={c.status} />
              </div>
              <dl className="agent-audit-fields">
                <dt>Run</dt><dd className="mono">{c.run_id ?? "–"}</dd>
                <dt>Started</dt><dd>{c.started_at ? <time dateTime={c.started_at}>{when(c.started_at)}</time> : "–"}</dd>
                <dt>Model</dt><dd className="mono">{c.model ?? "–"}</dd>
                <dt>Cost</dt><dd>{usd(c.estimated_cost_usd)}</dd>
                <dt>Params</dt><dd><code className="agent-params">{JSON.stringify(c.params)}</code></dd>
              </dl>
            </li>
          ))}
        </ol>
      )}
    </>
  );
}
