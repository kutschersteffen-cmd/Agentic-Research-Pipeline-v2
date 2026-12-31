import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { RunName } from "../components/argus/RunName";
import { ScreenHead } from "../components/argus/ScreenHead";
import { errorDetail } from "../lib/barrier";
import { KIND_LABEL, costShares, dollars, droppedText, isConflict } from "../lib/runReview";
import { useMe } from "../lib/reviewer";
import { runListQuery } from "../lib/sharedQueries";
import type { ReviewSuggestion, RunReviewSuggestions } from "../types";
import "../styles/argusRunSuggestions.css";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";
import { GAP } from "../lib/gap";

const POLL_MS = 2000;

/** `#/argus/run-review/<run_id>`: up to five suggestions for the next run of this run's schema (spec run-review-agent). */
export function ArgusRunSuggestions({ runId }: { runId: string }) {
  const me = useMe();
  const canAct = !!me && me.role !== "viewer";
  const client = useQueryClient();
  const key = ["run-review", runId];
  const review = useQuery({
    queryKey: key,
    queryFn: () => api.getRunReviewSuggestions(runId),
    refetchInterval: (q) => (q.state.data?.status === "running" ? POLL_MS : false),
  });
  const start = useMutation({
    mutationFn: () => api.startRunReviewSuggestions(runId),
    onSuccess: (data) => client.setQueryData(key, data),
  });
  const runCost = useQuery(runListQuery).data?.find((r) => r.run_id === runId)?.estimated_cost_usd ?? 0;
  const data = review.data;
  const finished = data?.status === "done" || data?.status === "failed";

  return (
    <section className="scr rs">
      <ScreenHead title="Run review" what={<RunName runId={runId} />}>
        <a className="button-link secondary" href={`#/argus/run/${encodeURIComponent(runId)}`}><Icon name="Back" />Back to the run</a>
        {finished && canAct && <button type="button" className="secondary" disabled={start.isPending} aria-busy={start.isPending} onClick={() => start.mutate()}>Review again</button>}
      </ScreenHead>
      {start.isError && <p className="decision-error" role="alert">{errorDetail(start.error)}</p>}
      {review.isError && <LoadError what="The run review" error={review.error} />}
      {review.isPending && <p className="muted loading" role="status">Loading…</p>}
      {data && (
        <div className="rs-grid">
          <div className="rs-main">
            <Status data={data} canAct={canAct} starting={start.isPending} onStart={() => start.mutate()} />
            {data.status === "done" && data.suggestions.map((s) => <Card key={s.id} runId={runId} s={s} canAct={canAct} />)}
          </div>
          <aside className="rs-side">
            {finished && (
              <section aria-labelledby="rs-looked">
                <h2 id="rs-looked">What I looked at</h2>
                <ul className="rs-looked">
                  {data.looked_at.map((row) => <li key={row.label}><span>{row.label}</span><b className="mono">{row.count}</b></li>)}
                </ul>
              </section>
            )}
            <CostByStage rows={data.cost_by_stage} runCost={runCost} />
          </aside>
        </div>
      )}
    </section>
  );
}

function Status({ data, canAct, starting, onStart }: { data: RunReviewSuggestions; canAct: boolean; starting: boolean; onStart: () => void }) {
  if (data.status === "none") {
    return (
      <div className="rs-start">
        <p>Suggestions for the next run, from this run's values, decisions and trace.</p>
        {canAct && <button type="button" disabled={starting} aria-busy={starting} onClick={onStart}>Suggest changes</button>}
      </div>
    );
  }
  if (data.status === "running") return <p className="rs-running loading" role="status">Reading the run…</p>;
  if (data.status === "failed") return <p className="decision-error" role="alert">{data.error}</p>;
  if (data.suggestions.length > 0) return null;
  return (
    <div className="rs-empty">
      <p>No changes to suggest for this run.</p>
      {data.dropped > 0 && <p className="muted">{droppedText(data.dropped)}</p>}
    </div>
  );
}

function Card({ runId, s, canAct }: { runId: string; s: ReviewSuggestion; canAct: boolean }) {
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const open = s.state === "open";

  const record = async (state: "applied" | "dismissed") => {
    const saved = await api.setReviewSuggestionState(runId, s.id, state);
    client.setQueryData<RunReviewSuggestions>(["run-review", runId], (old) => old && { ...old, suggestions: old.suggestions.map((x) => (x.id === saved.id ? saved : x)) });
  };
  const act = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const apply = () => act(async () => {
    if (s.action.method === "LINK") {
      await record("applied").catch(() => undefined); // the link opens even when the note could not be saved
      window.location.hash = s.action.path;
      return;
    }
    await api.sendSuggestionAction(s.action);
    await record("applied");
  });

  return (
    <article className={`rs-card${open ? " rs-open" : ""}`} aria-labelledby={`rs-${s.id}`}>
      <p className="rs-kind">{KIND_LABEL[s.kind]}</p>
      <h2 id={`rs-${s.id}`}>{s.title}</h2>
      <p>{s.why}</p>
      <h3>Evidence</h3>
      <ul className="rs-evidence">
        {s.evidence.map((e) => <li key={e.id}>{e.href ? <a href={e.href}>{e.text}</a> : e.text}</li>)}
      </ul>
      <p className="rs-effect">Expected effect: {s.expected_effect}</p>
      {open && canAct && (
        <div className="rs-buttons">
          <button type="button" className="rs-primary" disabled={busy} aria-busy={busy} onClick={() => void apply()}>{s.action.label}</button>
          <button type="button" className="secondary" disabled={busy} aria-busy={busy} onClick={() => void act(() => record("dismissed"))}>Dismiss</button>
        </div>
      )}
      {error && <p className="decision-error" role="alert">{errorDetail(new Error(error))}</p>}
      {error && isConflict(error) && <p className="muted">Use Review again for fresh suggestions.</p>}
      {s.state === "applied" && <p className="rs-state">Applied by {s.state_by}{s.kind === "settings" && <>{GAP}choose it as the settings template on Extraction Profile</>}</p>}
      {s.state === "dismissed" && <p className="rs-state">Dismissed by {s.state_by}</p>}
    </article>
  );
}

/** The cost by stage. Without one recorded, `runCost`, the total of the run list, stands alone: no row of zeros for what nobody measured. */
function CostByStage({ rows, runCost }: { rows: RunReviewSuggestions["cost_by_stage"]; runCost: number }) {
  const shares = costShares(rows);
  const total = rows.reduce((sum, r) => sum + r.cost_usd, 0);
  return (
    <section aria-labelledby="rs-cost">
      <h2 id="rs-cost">Cost by stage</h2>
      {total > 0 ? (
        <>
          <div className="rs-bar" aria-hidden="true">
            {rows.map((r, i) => <i key={r.stage} className={`rs-seg rs-seg-${i}`} style={{ width: `${shares[i]}%` }} data-stage={r.stage} />)}
          </div>
          <ul className="rs-costs">
            {rows.map((r) => <li key={r.stage}><span>{r.label}</span><span className="mono">{dollars(r.cost_usd)}</span><span className="mono">{r.calls} calls</span><span className="mono">{r.seconds} s</span></li>)}
          </ul>
          <p className="rs-total">Total <b className="mono">{dollars(total)}</b></p>
        </>
      ) : runCost > 0 ? <p className="muted">The run cost {dollars(runCost)}. It was not recorded by stage.</p>
        : <p className="muted">No model cost recorded for this run.</p>}
    </section>
  );
}
