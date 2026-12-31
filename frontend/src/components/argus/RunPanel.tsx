import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { FailureDetails } from "../FailureDetails";
import { FileLink } from "../FileLink";
import { CallTrace } from "../TraceLines";
import { DotStepper } from "../workbench/DotStepper";
import { useContextSelection, type PanelSelection } from "../../lib/contextPanel";
import { useRunProgress } from "../../lib/runList";
import { queryKeys } from "../../lib/queryClient";
import { canResumeRun, hasFailureDetails, isTrialRun, runTypeLabel, TRIAL_TITLE, when } from "../../lib/runs";
import { reviewHref } from "../../lib/argusFlow";
import { ARGUS_RUN_TYPES, label } from "../../lib/argusStart";
import { dollars } from "../../lib/runReview";
import { runSteps, stageSteps } from "../../lib/runSteps";
import { runPercent } from "../../lib/runTrace";
import { useOpenInRun } from "../../lib/useInbox";
import { useResume } from "../../lib/useResume";
import type { RunManifest } from "../../types";
import { GAP } from "../../lib/gap";

/** The run types with a table of results; the others show their results on pages of their own. */
const RUNS_WITH_FILES: ReadonlySet<string> = new Set(["extraction", "theme", "transition_plan", "transition_barrier_refresh", "discovery"]);

/** The panel's `Run` tab of a run (spec research-workbench, slice 5): its steps, what it covers, how far it is, and what to do with a failed one.
 * `full` adds what Run History shows: the failure details and the CSV. */
export function RunTab({ run, skipped, onSkip, full = false }: { run: RunManifest; skipped: boolean; onSkip: () => void; full?: boolean }) {
  const queryClient = useQueryClient();
  const { busyId, error, resume } = useResume();
  const progress = useRunProgress(run);
  const open = useOpenInRun()(run.run_id);
  const stages = progress.data?.companies ?? [];
  const failed = hasFailureDetails(run.status);
  const resumable = canResumeRun(run.run_type, run.status); // the backend resumes only some run types
  const stopped = run.status === "cancelled" && resumable;
  const retry = () => resume(run.run_id, () => queryClient.invalidateQueries({ queryKey: queryKeys.allRuns }));
  return (
    <div className="run-tab">
      <DotStepper steps={stages.length > 0 ? stageSteps(stages) : runSteps(run, open)} />
      <dl className="run-facts">
        <div><dt>Run</dt><dd className="mono">{run.run_id}</dd></div>
        <div><dt>Type</dt><dd>{runTypeLabel(run.run_type)}{isTrialRun(run) && <> <span title={TRIAL_TITLE}>(trial)</span></>}</dd></div>
        <div><dt>Status</dt><dd>{run.status.replace(/_/g, " ")}</dd></div>
        <div><dt>Scope</dt><dd>{run.company_count} {run.company_count === 1 ? "company" : "companies"}</dd></div>
        <div><dt>Progress</dt><dd>{run.completed_count + run.failed_count} of {run.company_count}{GAP}{runPercent(run)}%{run.failed_count > 0 && `${GAP}${run.failed_count} failed`}</dd></div>
        <div><dt>Needs you</dt><dd>{open ?? "—"}</dd></div>
        <div><dt>Cost</dt><dd>{run.estimated_cost_usd > 0 ? dollars(run.estimated_cost_usd) : "—"}</dd></div>
        <div><dt>Started</dt><dd>{when(run.created_at)}</dd></div>
      </dl>
      {run.error && <p className="error-text">{run.error}</p>}
      {(failed || stopped) && !skipped && (
        <div data-box="decision" className="run-decision">
          <p>{failed ? "This run did not finish." : "This run was stopped."}</p>
          {error && <p className="error-text" role="alert">{error.message}</p>}
          <div className="run-actions">
            {resumable && <button type="button" disabled={busyId !== null} aria-busy={busyId !== null} onClick={() => void retry()}>{failed ? "Retry" : "Resume"}</button>}
            <button type="button" className="secondary" onClick={onSkip}>Skip</button>
          </div>
        </div>
      )}
      <p className="run-links">
        {ARGUS_RUN_TYPES.includes(run.run_type) && <a href={`#/argus/run/${encodeURIComponent(run.run_id)}`}>Open run results</a>}
        {open !== null && open > 0 && (
          <a href={ARGUS_RUN_TYPES.includes(run.run_type) ? reviewHref(run.run_id) : `#/review/${run.run_type}/${encodeURIComponent(run.run_id)}`}>{open} to review</a>
        )}
        {RUNS_WITH_FILES.has(run.run_type) && run.completed_count > 0 && ([["xlsx", "Excel"], ["docx", "Word"], ["pdf", "PDF"]] as const).map(([fmt, name]) => (
          <FileLink key={fmt} url={api.exportRunFileUrl(run.run_id, fmt)} name={`${run.run_id}.${fmt}`}>{name}</FileLink>
        ))}
        {full && RUNS_WITH_FILES.has(run.run_type) && <FileLink url={api.exportRunCsvUrl(run.run_id)} name={`${run.run_id}.csv`}>CSV</FileLink>}
      </p>
      {full && hasFailureDetails(run.status) && <FailureDetails runId={run.run_id} />}
    </div>
  );
}

/** Publishes `run` to the panel: the `Run` tab first, then the run's model calls as the Trace tab. `skipped` runs are the failed ones whose
 * Retry/Skip box was dismissed in this session. */
export function useRunSelection(run: RunManifest | null, full = false) {
  const [skipped, setSkipped] = useState<Set<string>>(new Set());
  const selection = useMemo<PanelSelection | null>(() => run ? {
    title: label(run),
    detail: `${when(run.created_at)}, ${run.status.replace(/_/g, " ")}`,
    tabs: ARGUS_RUN_TYPES.includes(run.run_type) ? { trace: <CallTrace key={run.run_id} runId={run.run_id} last={20} live={run.status === "running"} /> } : {},
    panes: [{ id: "run", label: "Run", content: <RunTab key={run.run_id} run={run} full={full} skipped={skipped.has(run.run_id)} onSkip={() => setSkipped((s) => new Set(s).add(run.run_id))} /> }],
  } : null, [run, full, skipped]);
  useContextSelection(selection);
}
