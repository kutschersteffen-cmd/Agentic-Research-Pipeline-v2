import "./run/run.css";
import { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { PAGES, searchHref } from "../theme-builder/address";
import { Failure, ListWindow, Loading, Note, Pill, Progress, Section, SidePanel, StepPage, count, usePick, useRights } from "../theme-builder/parts";
import { EXPOSURE, RatingCells, RatingHeads, ReviewTag } from "../theme-builder/RatingCells";
import { NOT_READ, continueRun, decideCompany, refOf, retryRun, useCompanyList, useRatings, useRunView, useThemeAction, type CompanyRating, type RunView, type ThemeState } from "../theme-builder/themeApi";
import { RatingEvidence } from "../theme-builder/RatingEvidence";
import { Icon } from "../../components/Icon";
import { FunnelDots } from "./funnel/FunnelDots";
import { bucketOf, fitsOrWaits, runBuckets, runNumbers, wasRead, type Bucket } from "./funnel/funnelState";
import { AllRuns } from "./run/AllRuns";
import { SEARCH_NAME } from "./run/names";
import { ContinueRun } from "./run/ContinueRun";
import { ModelCalls } from "./run/ModelCalls";
import { ValuesRun } from "./run/ValuesRun";
import type { TabProps } from "./tabs";
import { lastError } from "../../lib/storing";

const TITLE = PAGES[2][1];
const QUESTION = "Which companies do we check?";

type Row = RunView["rows"][number];

const STATUS: Record<Row["status"], { tone?: "good" | "warn" | "bad"; text: string; now: (r: Row) => string }> = {
  done: { tone: "good", text: "Done", now: (r) => (r.not_read ? NOT_READ[r.not_read] : "Rating found") },
  unclear: { tone: "warn", text: "Unclear", now: (r) => `Rating found, confidence ${(r.confidence ?? 0).toFixed(2)}` },
  belongs: { tone: "good", text: "Done", now: () => "Decided: it belongs to the theme" },
  left_out: { text: "Left out", now: () => "Decided: left out" },
  no_report: { tone: "warn", text: "Not read", now: () => "No report found" },
  failed: { tone: "bad", text: "Failed", now: (r) => r.error ?? "The filing could not be read" },
  waiting: { text: "In progress", now: () => "Being read, or next in line" },
  stopped: { tone: "warn", text: "Stopped", now: () => "Not read" },
};
/** What a filter that left a company out is called on the page. */
export const LEFT_OUT_BY: Record<NonNullable<Row["left_out_by"]>, string> = { region: "region", sector: "sector", industry_code: "industry code", segments: "reported segments", chain: "supply chain", no_report: "no report" };
const FINISHED = new Set<Row["status"]>(["done", "unclear", "belongs", "left_out"]);

/** After a run the companies that need or had a person come first, then the unread ones. A decision does not move a row. */
const ORDER: Row["status"][][] = [["unclear", "belongs", "left_out"], ["failed"], ["no_report"], ["stopped", "waiting"], ["done"]];
const rank = (r: Row) => ORDER.findIndex((group) => group.includes(r.status));

function introOf(run: RunView, finished: number, unclear: number) {
  if (run.state === "running") return "ARP reads the filings now. You can leave this page, ARP goes on.";
  if (run.state === "stopping") return "The run is stopping. Companies that are finished keep their results.";
  if (run.state === "stopped") return "The run was stopped. What was finished is kept.";
  if (run.state === "failed") return "The run ended before every filing was read. What was finished is kept.";
  if (finished === 0) return `The run ended, but no company was read.${run.has_results ? "" : " There are no results yet."}`;
  return unclear ? "The run is finished." : "The run is finished and every assignment is decided.";
}

/** The tab Run: the newest run, company by company, and the decision on companies it was not sure about. */
export function RunTab({ theme }: TabProps) {
  const run = useRunView(refOf(theme));
  if (run.isPending) return <StepPage title={TITLE} theme={theme} question={QUESTION}><Loading /></StepPage>;
  if (!run.data) {
    return (
      <StepPage title={TITLE} theme={theme} question={QUESTION}>
        <Failure of={run.error} />
        <Note action={<a className="button-link" href={searchHref(refOf(theme), "search")}>Go to Search</a>}>There is no run yet. Choose a search and start it.</Note>
      </StepPage>
    );
  }
  return <RunProgress theme={theme} run={run.data} question={QUESTION} />;
}

const BUCKET: Record<Bucket, { text: string; tone?: "good" | "warn" | "bad" }> = {
  waiting: { text: "In progress" }, read: { text: "Done", tone: "good" }, notFound: { text: "Not read" },
  failed: { text: "Failed", tone: "bad" }, stopped: { text: "Stopped", tone: "warn" }, noReport: { text: "No report", tone: "warn" },
};
const BUCKETS = Object.keys(BUCKET) as Bucket[];

/** Whether each report read so far fits or needs a person: the funnel moves a dot on for each. */
const fitsOf = (run: RunView) => new Map(run.rows.filter(wasRead).map((r) => [r.company_id, fitsOrWaits(r)]));

/** The words about the small models and about the search by meaning. */
function Phase({ run }: { run: RunView }) {
  return (
    <>
      {run.phase === "meaning" && <p className="muted">Comparing the reports with the theme by meaning.</p>}
      {run.small_models_failed > 0 && <p className="muted">Reranker and NLI did not run for {count(run.small_models_failed, "company", "companies")}. The large model read {run.small_models_failed === 1 ? "it" : "them"}.</p>}
    </>
  );
}

function RunProgress({ theme, run, question }: { theme: ThemeState; run: RunView; question: string }) {
  const ref = refOf(theme);
  const qc = useQueryClient();
  const { canEdit } = useRights();
  const { picked, pick, close } = usePick<string>();
  const [limiting, setLimiting] = useState(false);
  const [calls, setCalls] = useState(false);
  const [show, setShow] = useState<Bucket | "all">("all");
  const refresh = () => qc.invalidateQueries({ queryKey: ["theme-builder"] });
  const control = useMutation({
    mutationFn: async (what: "stop" | "continue") => { await (what === "stop" ? api.cancelRun(run.run_id) : api.resumeRun(run.run_id)); },
    onSuccess: refresh,
  });
  const goOn = useMutation({ mutationFn: (limit: number) => continueRun(ref, limit), onSuccess: () => { setLimiting(false); return refresh(); } });
  const retry = useThemeAction((ids: string[]) => retryRun(ref, ids, run));
  const decide = useThemeAction((d: { id: string; decision: "belongs" | "left_out" | "open" }) => decideCompany(ref, d.id, d.decision), (_, d) => {
    const next = d.decision === "open" ? undefined : unclear.find((r) => r.company_id !== d.id);
    if (next) pick(next.company_id); else close();
  });
  const going = run.state === "running" || run.state === "stopping";
  const finished = run.rows.filter((r) => FINISHED.has(r.status)).length;
  const done = run.rows.filter((r) => r.status !== "waiting" && r.status !== "stopped").length;
  const nothingRead = run.state === "finished" && finished === 0;
  const rows = going ? run.rows : [...run.rows].sort((a, b) => rank(a) - rank(b));
  const failed = run.state === "finished" ? run.rows.filter((r) => r.status === "failed") : [];
  const missing = run.rows.filter((r) => r.status === "no_report").length;
  const unclear = [...rows, ...run.earlier].filter((r) => r.status === "unclear");
  const editable = canEdit && theme.ratings.state !== "in_review" && theme.ratings.state !== "approved";
  const company = unclear.find((r) => r.company_id === picked);
  const ratings = new Map(useRatings(ref, theme.ratings.submission).data?.map((r) => [r.company_id, r]));
  const table = { ratings, picked, onPick: pick, decidable: editable && !going, onUndo: editable ? (id: string) => decide.mutate({ id, decision: "open" }) : undefined, busy: decide.isPending };
  const listed = useCompanyList(ref).data?.total ?? 0;
  const numbers = useMemo(() => runNumbers(run, listed), [run, listed]);
  const fits = useMemo(() => fitsOf(run), [run]);
  const counts = runBuckets(run.rows);
  const choice = show !== "all" && counts[show] ? show : "all";
  const shown = choice === "all" ? rows : rows.filter((r) => bucketOf(r) === choice);
  const costStop = run.state === "stopped" && run.stopped_for_cost && run.cost_limit_usd != null;
  const outside = listed - run.rows.length;
  return (
    <StepPage title={TITLE} theme={theme} question={question} intro={introOf(run, finished, unclear.length)} actions={<>
      {!going && canEdit && <a className={nothingRead ? "button-link" : "button-link secondary"} href={searchHref(ref, "search")}>Change the search</a>}
      {going && canEdit && <button type="button" className="secondary" disabled={run.state === "stopping" || control.isPending} aria-busy={run.state === "stopping" || control.isPending} onClick={() => control.mutate("stop")}><Icon name="Stop" />Stop run</button>}
      {(run.state === "stopped" || run.state === "failed") && canEdit && !limiting && (costStop
        ? <button type="button" onClick={() => setLimiting(true)}>Continue run</button>
        : <button type="button" disabled={control.isPending} aria-busy={control.isPending} onClick={() => control.mutate("continue")}>Continue run</button>)}
      {run.values && run.state === "finished" && <a className="button-link" href={searchHref(ref, "review")}>Next: Review</a>}
      {!run.values && run.state === "finished" && (unclear.length > 0 || !run.has_results
        ? <button type="button" disabled>Next: Result</button>
        : <a className="button-link" href={searchHref(ref, "result")}>Next: Result</a>)}
    </>}>
      <Failure of={lastError(control, retry)} />
      {run.state === "failed" && run.error && <Note tone="bad">{run.error}</Note>}
      <div className="tl-run-line">
        <strong>{done} of {run.rows.length} done</strong>
        <span className="muted">{going ? "You can leave this page, ARP goes on." : run.state === "stopped" ? "Stopped. What was finished is kept." : ""}</span>
        <span className="muted mono tl-run-cost">{run.cost_usd.toFixed(2)}{run.cost_limit_usd != null && ` of ${run.cost_limit_usd}`} USD</span>
      </div>
      {going && <Progress done={done} of={run.rows.length} label="Companies done" />}
      <Phase run={run} />
      {costStop && (
        <Note tone="warn">The run reached its limit of {run.cost_limit_usd} USD. {done} of {count(run.rows.length, "company", "companies")} {done === 1 ? "is" : "are"} done.</Note>
      )}
      {limiting && <ContinueRun cost={run.cost_usd} limit={run.cost_limit_usd} busy={goOn.isPending} error={goOn.error} onContinue={(limit) => goOn.mutate(limit)} onCancel={() => setLimiting(false)} />}
      <FunnelDots runId={run.run_id} numbers={numbers} fits={fits} running={going} searchName={run.search ? SEARCH_NAME[run.search] : "This run"} />
      {run.values && <ValuesRun theme={ref} line={run.values} editable={editable} />}
      {outside > 0 && <p className="muted">{outside.toLocaleString("en")} {outside === 1 ? "company is" : "companies are"} not part of this run. They keep their result or wait for a report.</p>}
      {unclear.length > 0 && !going && (
        <Note tone="warn" action={editable && <button type="button" className="secondary" onClick={() => pick(unclear[0].company_id)}>Decide</button>}>
          {unclear.length === 1 ? "1 assignment is unclear. Decide it" : `${unclear.length} assignments are unclear. Decide them`} before you go on.
        </Note>
      )}
      <Note action={failed.length > 0 && canEdit
        ? <button type="button" className="secondary" disabled={retry.isPending} aria-busy={retry.isPending} onClick={() => retry.mutate(failed.map((r) => r.company_id))}><Icon name="Refresh" />Read failed companies again</button>
        : (run.state === "stopped" || run.state === "failed") && finished > 0 && <a className="button-link secondary" href={searchHref(ref, "result")}>See results so far</a>}
      >
        {finished === run.rows.length && unclear.length > 0 ? `${finished} checked, ${unclear.length} to decide.` : <>{finished} of {count(run.rows.length, "company is", "companies are")} done.</>}{failed.length > 0 && ` ${count(failed.length, "filing", "filings")} could not be read.`}
        {missing > 0 && ` ${count(missing, "company was", "companies were")} not read because no report was found.`}
      </Note>
      {missing > 0 && canEdit && <a className="button-link secondary tl-upload" href={`#/rdLab/companies/${encodeURIComponent(ref.taxonomyId)}/${ref.version}`}><Icon name="Upload" />Upload report</a>}
      <Section title="Result by company" actions={!calls && <button type="button" className="secondary" onClick={() => setCalls(true)}>Model calls</button>}>
        <div className="seg" role="group" aria-label="Which companies">
          <button type="button" aria-pressed={choice === "all"} onClick={() => setShow("all")}>All {run.rows.length}</button>
          {BUCKETS.filter((k) => counts[k] > 0).map((k) => <button key={k} type="button" aria-pressed={choice === k} onClick={() => setShow(k)}>{BUCKET[k].text} {counts[k]}</button>)}
        </div>
        <RunTable label="Result by company" rows={shown} {...table} />
      </Section>
      {calls && <ModelCalls run={run} live={going} onClose={() => setCalls(false)} />}
      {run.earlier.length > 0 && <Section title="From earlier runs"><RunTable label="Checked before" rows={run.earlier} {...table} /></Section>}
      <AllRuns theme={ref} live={going} />
      {company && <DecidePanel key={company.company_id} theme={theme} row={company} busy={decide.isPending} error={decide.error} onClose={close} onDecide={(decision) => decide.mutate({ id: company.company_id, decision })} />}
    </StepPage>
  );
}

function RunTable({ label, rows, ratings, picked, decidable, busy, onPick, onUndo }: {
  label: string; rows: Row[]; ratings: Map<string, CompanyRating>; picked: string | null; decidable: boolean; busy: boolean; onPick: (id: string) => void; onUndo?: (id: string) => void;
}) {
  return (
    <ListWindow rows={rows} name={(r) => r.name} find="Find a company">{(shown) => (
      <table className="tb-table phone-rows" aria-label={label}>
        <thead><tr><th>Company</th><RatingHeads /><th className="tb-w-review">Status</th><th className="tb-w-action"><span className="visually-hidden">Action</span></th></tr></thead>
        <tbody>
          {shown.map((r) => (
            <tr key={r.company_id} aria-selected={picked === r.company_id}>
              <td>{r.name}</td>
              {r.left_out_by ? <td colSpan={3}>Not in Results</td>
                : FINISHED.has(r.status) && ratings.has(r.company_id) ? <RatingCells of={ratings.get(r.company_id)!} /> : <td colSpan={3}>{STATUS[r.status].now(r)}</td>}
              <td>{r.left_out_by ? <Pill>Left out: {LEFT_OUT_BY[r.left_out_by]}</Pill>
                : r.status === "unclear" && ratings.has(r.company_id) ? <ReviewTag of={ratings.get(r.company_id)!} /> : <Pill tone={BUCKET[bucketOf(r)].tone}>{BUCKET[bucketOf(r)].text}</Pill>}</td>
              <td data-do>
                {decidable && r.status === "unclear" && <button type="button" className="secondary" aria-label={`Decide ${r.name}`} onClick={() => onPick(r.company_id)}>Decide</button>}
                {onUndo && (r.status === "belongs" || r.status === "left_out") && <button type="button" className="secondary" disabled={busy} aria-busy={busy} aria-label={`Undo the decision on ${r.name}`} onClick={() => onUndo(r.company_id)}><Icon name="Undo" />Undo</button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    )}</ListWindow>
  );
}

function DecidePanel({ theme, row, busy, error, onDecide, onClose }: { theme: ThemeState; row: Row; busy: boolean; error: unknown; onDecide: (d: "belongs" | "left_out") => void; onClose: () => void }) {
  const ratings = useRatings(refOf(theme), theme.ratings.submission);
  const rating = ratings.data?.find((r) => r.company_id === row.company_id);
  return (
    <SidePanel title={row.name} onClose={onClose}>
      <h3>Does it belong to the theme?</h3>
      <p>Proposed exposure: {EXPOSURE[(row.rating ?? "None") as CompanyRating["rating"]]}. Confidence {Math.round((row.confidence ?? 0) * 100)}%.</p>
      {rating && <RatingEvidence rating={rating} reason="Why it is unclear" />}
      <Failure of={error ?? ratings.error} />
      <div className="tb-actions">
        <button type="button" disabled={busy} aria-busy={busy} onClick={() => onDecide("belongs")}>It belongs</button>
        <button type="button" className="secondary" disabled={busy} aria-busy={busy} onClick={() => onDecide("left_out")}>Leave out</button>
      </div>
    </SidePanel>
  );
}
