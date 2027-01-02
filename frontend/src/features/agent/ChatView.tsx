import { Fragment, Suspense, useCallback, useMemo, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { typedApi, unwrap } from "../../api/typedClient";
import { ReadResult, ReadSection, RichText } from "../../components/TurnCard";
import { reportOf, type Report } from "../../lib/report";
import { askErrorText } from "../../lib/askError";
import { canAccept, pressedText } from "../../lib/agent";
import { calculationFile } from "../../lib/turnExport";
import { queryKeys } from "../../lib/queryClient";
import { useFocusAfter } from "../../lib/useFocusAfter";
import type { AskChatState } from "../../lib/useAskChat";
import type { AgentTurn, Exploration } from "../../types";
import { AnswerFigure, CompaniesTable } from "./AnswerFigure";
import { cleanQuestion, dataRows, exportedTurn, figureNumber, figureOf, figuresOf, isDiscarded, leftOut, longDate, readsOf, singleValue, sourcesOf, states, stepsOf, unsaidFormulas, withName } from "./answer";
import { DisclosureNote, ExportMenu } from "./ExportMenu";
import { Icon } from "../../components/Icon";
import { AnswerVotes, LiveCompanies } from "../stewardiq";
import { StepsLine } from "./StepsLine";
import { formatQuestion, type OutputFormatId } from "../../lib/askContext";
import { LiveNames, valuesIn, type ShowNamesOf } from "../../lib/liveNames";
import { ProvenanceBar, type ProvenanceSummary } from "./ProvenanceBar";
import { UiBlockRenderer, type OutputProposal, type UiBlock } from "./UiBlockRenderer";

/** Where an answer can go next: a presentation or a research plan about the same question. */
export type NextStep = { mode: "Present" | "Plan"; question: string; explorationId?: string; turnId?: string };

type Actions = {
  canAsk: boolean;
  /** Opens source `i` of turn `turnId` in the side panel. */
  onCite: (turnId: string, i: number) => void;
  onNext: (n: NextStep) => void;
  onRetry: (question: string) => void;
  onPin?: (block: UiBlock) => void;
};
/** `onTurn` puts a turn that changed in the place of the one shown. */
type TurnActions = Actions & { onTurn: (turn: AgentTurn) => void };

/** A stored calculation; the key is shared, so an accept shows in the conversation and in the Steps pane at once. */
export const useExploration = (id: string | null) =>
  useQuery({ queryKey: queryKeys.exploration(id ?? ""), queryFn: () => api.getExploration(id!), enabled: id !== null });

export const Question = ({ text }: { text: string }) => <p className="ag-q">{cleanQuestion(text).text}</p>;

function NextRow({ question, explorationId, turnId, onNext, children }: { question: string; explorationId?: string; turnId?: string; onNext: Actions["onNext"]; children?: ReactNode }) {
  return (
    <div className="ag-next">
      <button type="button" className="secondary ag-btn" onClick={() => onNext({ mode: "Present", question, explorationId, turnId })}><Icon name="Analytics" />Make a presentation</button>
      <button type="button" className="secondary ag-btn" onClick={() => onNext({ mode: "Plan", question, explorationId, turnId })}>Turn into a research plan</button>
      {children}
    </div>
  );
}

/** The numbers after an answer's last word; each opens its source beside the chat. */
function Cites({ count, onCite }: { count: number; onCite: (i: number) => void }) {
  return Array.from({ length: Math.min(count, 9) }, (_, i) => (
    <button key={i} type="button" className="ag-cite" aria-label={`Show source ${i + 1}`} onClick={() => onCite(i)}>{i + 1}</button>
  ));
}

/** The written answer with the numbers of its sources. */
function Written({ text, sources, onCite, report }: { text: string | null | undefined; report?: Report | null; sources: number; onCite: (i: number) => void }) {
  const cites = <Cites count={sources} onCite={onCite} />;
  if (text?.trim()) return <RichText text={text} end={cites} report={report} />;
  return sources > 0 ? <p>{sources === 1 ? "Source" : "Sources"} {cites}</p> : null;
}

function CheckFigures({ numbers, left = false }: { numbers: number[]; left?: boolean }) {
  if (numbers.length === 0) return null;
  return <p className="ag-check">ARP did not find these figures in the data it read: {numbers.join(", ")}. {left ? "It left out the sentences that hold them." : "Check them before you use the answer."}</p>;
}

/** A failed or stopped answer: the question stays, one click asks it again. */
function Unanswered({ text, stopped, onRetry }: { text: string; stopped: boolean; onRetry?: () => void }) {
  return (
    <>
      <p className={stopped ? undefined : "error-text"} role={stopped ? "status" : "alert"}>{text}</p>
      {onRetry && <div className="ag-next"><button type="button" className="ag-btn" onClick={onRetry}><Icon name="Refresh" />Try again</button></div>}
    </>
  );
}

/** A name that can mean several: one click asks the question again with the name the person picked. */
function Choose({ question, choice, onPick }: { question: string; choice: NonNullable<AgentTurn["choice"]>; onPick?: (question: string) => void }) {
  return (
    <>
      <p role="status">Which one do you mean by “{choice.typed}”?</p>
      <ul className="ag-choose" aria-label={`Names for ${choice.typed}`}>
        {choice.names.map((name) => <li key={name}>{onPick ? <button type="button" className="secondary ag-btn" onClick={() => onPick(withName(question, choice.typed, name))}>{name}</button> : name}</li>)}
      </ul>
    </>
  );
}

const sentence = (text: string) => (/[.!?]$/.test(text.trim()) ? text.trim() : `${text.trim()}.`);
const isFlat = (v: unknown) => v === null || typeof v !== "object";
const isTable = (v: unknown) => Array.isArray(v) && v.every((row) => !isFlat(row) && Object.values(row as object).every(isFlat));

/** What the code returned, when it is no figure: a table or facts where it has that shape, one value in words, anything else as stored. */
function CalculationResult({ result, id }: { result: unknown; id: string }) {
  const csvName = `calculation-${id.slice(0, 8)}.csv`;
  if (result === null || result === undefined) return <p className="ag-lead">The calculation returned no value.</p>;
  if (isFlat(result)) return <p className="ag-result">{typeof result === "number" ? figureNumber(result) : String(result)}</p>;
  if (isTable(result)) return <div className="ag-read"><ReadResult result={{ rows: result }} csvName={csvName} calculation={id} /></div>;
  if (!Array.isArray(result) && Object.values(result).every((v) => isFlat(v) || isTable(v)) && Object.values(result).filter((v) => !isFlat(v)).length <= 1) {
    return <div className="ag-read"><ReadResult result={result} csvName={csvName} calculation={id} /></div>;
  }
  return <pre className="mono ag-code" aria-label="The result of the calculation" tabIndex={0}>{JSON.stringify(result, null, 2)}</pre>;
}

/** The result of a calculation ARP wrote its own code for. It counts only once a person accepted it. */
export function Calculation({ exploration: e, turn, canAsk, onCite, onNext, onRetry }: { exploration: Exploration; turn: AgentTurn } & Actions) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function decide(call: (id: string) => Promise<Exploration>) {
    setBusy(true);
    setError(null);
    try {
      queryClient.setQueryData(queryKeys.exploration(e.id), await call(e.id));
      void queryClient.invalidateQueries({ queryKey: queryKeys.agentLists });
      await new Promise((shown) => setTimeout(shown)); // the query tells the page on the next tick: the focus goes to the new line
    } catch (err) {
      setError(askErrorText(err));
    } finally {
      setBusy(false);
    }
  }
  const outcome = `calculation-${e.id}`; // the line that says how it ended
  useFocusAfter(busy, outcome);
  const retry = canAsk ? () => onRetry(turn.question) : undefined;
  if (isDiscarded(e)) {
    return (
      <>
        <p id={outcome} tabIndex={-1}>You discarded this result. It is not used anywhere.</p>
        {retry && <div className="ag-next"><button type="button" className="secondary ag-btn" onClick={retry}>Calculate again</button></div>}
      </>
    );
  }
  if (e.status !== "done") return <Unanswered text={e.status === "timeout" ? "The calculation took too long. Your question is saved." : `${sentence(e.error ?? "The calculation failed")} Your question is saved.`} stopped={false} onRetry={retry} />;
  const figure = figureOf(null, e.result);
  const open = canAccept(e);
  const file = <ExportMenu turn={calculationFile({ ...turn, narrative: e.narrative, narrative_unverified: e.narrative_unverified, result: e.result as AgentTurn["result"] }, e)} />;
  return (
    <>
      <Written text={e.narrative} sources={sourcesOf([], e).length} onCite={(i) => onCite(turn.turn_id, i)} />
      <CheckFigures numbers={e.narrative_unverified} />
      <DisclosureNote turn={turn} />
      {figure ? <AnswerFigure figure={figure} actions={file} />
        : <CalculationResult result={e.result} id={e.id} />}
      {error && <p className="error-text" role="alert">{error}</p>}
      {!figure && (open || !canAsk) && <div className="ag-next">{file}</div>}
      {open ? (
        <div className="ag-dec" data-box="decision">
          <p id={outcome} tabIndex={-1}><b>Accept this calculation?</b><br />ARP wrote its own code for it. Nobody has reviewed the result.</p>
          {canAsk && (
            <>
              <button type="button" className="secondary ag-btn" disabled={busy} aria-busy={busy} onClick={() => void decide(api.discardExploration)}>Discard</button>
              <button type="button" className="ag-btn" disabled={busy} aria-busy={busy} onClick={() => void decide(api.acceptExploration)}><Icon name="Approve" />Accept</button>
            </>
          )}
        </div>
      ) : (
        <>
          <p className="ag-lead" id={outcome} tabIndex={-1}>Accepted by {e.accepted_by}.</p>
          {canAsk && <NextRow question={e.question} explorationId={e.id} onNext={onNext}>{!figure && file}</NextRow>}
        </>
      )}
    </>
  );
}

function CalculationTurn({ turn, ...actions }: { turn: AgentTurn } & Actions) {
  const { data, error } = useExploration(turn.exploration_id);
  if (error) return <p className="error-text" role="alert">{askErrorText(error)}</p>;
  if (!data) return <p className="ag-lead loading" role="status">Loading the calculation…</p>;
  // The turn's own words where it has some: they answer the question as it was asked.
  return <Calculation exploration={{ ...data, narrative: turn.narrative ?? data.narrative }} turn={turn} {...actions} />;
}

function ReadAnswer({ turn: t, canAsk, onCite, onNext, onRetry, onPin }: { turn: AgentTurn } & Actions) {
  const reads = readsOf(t);
  const narrative = t.narrative?.trim() || null;
  const figures = figuresOf(reads);
  const files = exportedTurn(t);
  const report = reads.map((r) => reportOf(r.result)).findLast(Boolean);
  const chart = figures.findLastIndex((f) => f !== null); // the last series read is the one the answer is about
  const exportAt = chart >= 0 ? chart : null;
  const unsaid = (names: string[] = []) => names.filter((n) => !narrative?.includes(n));
  const unverified = t.narrative_unverified ?? [];
  const left = !unverified.some((n) => narrative?.replace(/,/g, "").includes(String(n))); // answers stored before 28 December 2026 still hold them
  const lastProv = (reads[reads.length - 1]?.result as { provenance?: ProvenanceSummary } | undefined)?.provenance;
  const uiBlocks = ((t.ui_blocks ?? []) as unknown as UiBlock[]);
  const hasDashChart = uiBlocks.some((b) => b.kind === "dashboard_chart");
  const displayBlocks = uiBlocks.filter((b) => {
    if (hasDashChart && b.block_id === "out-table-0" && b.kind === "data_table") return false;
    if (reads.length > 0 && b.block_id === "out-kpi-grid" && b.kind === "kpi_grid") return false;
    return true;
  });
  const outputProposal = (t as AgentTurn & { output_proposal?: OutputProposal | null }).output_proposal ?? null;
  const tainted = Boolean((t as AgentTurn & { tainted?: boolean }).tainted);
  return (
    <>
      <Written text={narrative} report={report} sources={sourcesOf(reads).length} onCite={(i) => onCite(t.turn_id, i)} />
      <CheckFigures numbers={unverified} left={left} />
      <DisclosureNote turn={t} />
      {tainted && <p className="ag-action-warn" role="status">! External document text read in this turn; write actions require 2-click inspection.</p>}
      <ProvenanceBar provenance={lastProv} />
      {(displayBlocks.length > 0 || outputProposal) && (
        <UiBlockRenderer
          blocks={displayBlocks}
          proposal={outputProposal}
          onApplyFormat={canAsk ? (fmtId) => onRetry(formatQuestion(cleanQuestion(t.question).text, fmtId as OutputFormatId)) : undefined}
          onAsk={canAsk ? onRetry : undefined}
          onPin={onPin}
        />
      )}
      {reads.map((r, i) => {
        const figure = figures[i];
        const formulas = unsaidFormulas(r.result, narrative ?? "").map((f) => <p key={f} className="ag-fig-note">{f}</p>);
        if (figure) return <Fragment key={i}><AnswerFigure figure={{ ...figure, missing: unsaid(figure.missing) }} actions={i === exportAt && <ExportMenu turn={files} />} />{formulas}</Fragment>;
        if (r.capability === "query_companies") {
          const compared = dataRows(r.result as Record<string, unknown>);
          if (narrative && compared.length === 1 && Object.keys(compared[0]).length === 3 && states(narrative, Object.values(compared[0])[1])) return <Fragment key={i}>{formulas}</Fragment>; // one company's one figure: the sentence says it
          if (narrative && compared.length === 0 && Object.keys((r.result as { why_no_value?: object }).why_no_value ?? {}).length > 0) return null; // the text says why
          if (compared.length > 0) return <Fragment key={i}><CompaniesTable rows={compared} notes={leftOut(r.result, narrative ?? "")} />{formulas}</Fragment>;
        }
        if (narrative && r.capability === "read_annual_report") return null; // the passages stand under Sources, in full
        if (narrative && chart >= 0) return null; // a lookup on the way to the figure: its data is under Sources
        const single = singleValue(r.result);
        if (single) return <p key={i} className="ag-result"><small>{single.label}</small> {single.value}</p>;
        return <div key={i} className="ag-read"><ReadResult result={r.result} capability={r.capability} csvName={`${r.capability}-${t.turn_id.slice(0, 8)}.csv`} written={narrative !== null} /></div>;
      })}
      {!!report?.companies?.length && <Suspense fallback={<p className="ag-lead loading" role="status">Loading votes…</p>}><AnswerVotes companies={report.companies} /></Suspense>}
      {t.choice && <Choose question={t.question} choice={t.choice} onPick={canAsk ? onRetry : undefined} />}
      {canAsk ? <NextRow question={cleanQuestion(t.question).text} turnId={t.turn_id} onNext={onNext}>{exportAt === null && <ExportMenu turn={t} />}</NextRow>
        : exportAt === null && <div className="ag-next"><ExportMenu turn={t} /></div>}
    </>
  );
}

const proposeTurnChange = (turn_id: string) => typedApi.POST("/api/agent/turns/{turn_id}/propose", { params: { path: { turn_id } } }).then((r) => unwrap(r) as AgentTurn);
const DECIDED: Record<string, (by: string) => string> = {
  EXECUTED: (by) => `Approved by ${by} and written.`, APPROVED: (by) => `Approved by ${by}.`, REJECTED: (by) => `Rejected by ${by}. Nothing was changed.`,
  FAILED: (by) => `Approved by ${by}, but not carried out. Nothing was changed.`,
};

const OWN_WORDS: Record<string, { question: string; nothing: string; button: string }> = {
  suggestion: { question: "Save this suggestion?", nothing: "Nothing is saved yet. It changes no result until a person takes it in the tab Calculations.", button: "Save suggestion" },
  run: { question: "Run them now?", nothing: "Nothing has started yet.", button: "Run calculations" },
  new_field: { question: "Add the field and save this suggestion?", nothing: "Nothing is saved yet. The next extraction also looks for this value in the reports.", button: "Add field and save" },
};

/** A change ARP prepared: what would be different, before and after. It goes to the Inbox for approval only when the person sends it. */
function ProposedChange({ turn, canAsk, onTurn }: { turn: AgentTurn } & TurnActions) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const p = turn.proposal!;
  const outcome = `change-${turn.turn_id}`;
  useFocusAfter(busy, outcome);
  async function send() {
    setBusy(true);
    setError(null);
    try {
      onTurn(await proposeTurnChange(turn.turn_id));
      void queryClient.invalidateQueries({ queryKey: queryKeys.turnThreads });
      void queryClient.invalidateQueries({ queryKey: queryKeys.inbox });
    } catch (e) {
      setError(askErrorText(e));
    } finally {
      setBusy(false);
    }
  }
  const replaces = p.changes.some((c) => c.before);
  const own = OWN_WORDS[p.kind] ?? null; // a suggestion or a run of calculations has words of its own and never goes to the Inbox
  return (
    <>
      <p><b>{p.title}</b><br />{p.subject}</p>
      <table className="ag-table ag-change-table" data-pending={p.state === null || p.state === "PENDING_APPROVAL" || undefined}>
        <thead><tr><th scope="col">Field</th>{replaces && <th scope="col">Now</th>}<th scope="col">New</th></tr></thead>
        <tbody>{p.changes.map((c) => <tr key={c.label}><td>{c.label}</td>{replaces && <td className="ag-change-text">{c.before ? longDate(c.before) : "None"}</td>}<td className="ag-change-text">{longDate(c.after)}</td></tr>)}</tbody>
      </table>
      {error && <p className="error-text" role="alert">{error}</p>}
      {own && p.state !== null ? (
        <p id={outcome} tabIndex={-1}>{pressedText(p)}{p.link && <> <a href={p.link}>Open in Calculations</a></>}</p>
      ) : own ? (
        <div className="ag-dec" data-box="decision">
          <p id={outcome} tabIndex={-1}><b>{own.question}</b><br />{own.nothing}</p>
          {canAsk && <button type="button" className="ag-btn" disabled={busy} aria-busy={busy} onClick={() => void send()}>{own.button}</button>}
        </div>
      ) : p.state === null ? (
        <div className="ag-dec" data-box="decision">
          <p id={outcome} tabIndex={-1}><b>Send this change for approval?</b><br />Nothing is changed yet. An approver decides in the Inbox.</p>
          {canAsk && <button type="button" className="ag-btn" disabled={busy} aria-busy={busy} onClick={() => void send()}>Send for approval</button>}
        </div>
      ) : p.state === "PENDING_APPROVAL" ? (
        <p id={outcome} tabIndex={-1}>Waits for approval. Nothing is changed yet. <a href={`#/inbox?task=${encodeURIComponent(`action:${p.action_id}`)}`}>Open in the Inbox</a></p>
      ) : <p id={outcome} tabIndex={-1}>{DECIDED[p.state](p.decided_by ?? "an approver")}{p.note ? ` ${p.note}` : ""}</p>}
    </>
  );
}

/** A company analysis: its state first, so that nobody takes a draft for an approved one, then the text, which marks the source of each sentence itself. */
function Analysis({ turn: t, work, onCite }: { turn: AgentTurn; work: NonNullable<AgentTurn["assignment"]> } & Actions) {
  const unverified = t.narrative_unverified ?? [];
  const by = `${work.decided_by ?? "an approver"} on ${longDate(work.decided_at ?? "")}`;
  return (
    <>
      {work.state === "to_approve" ? <p className="ag-check">Draft, not approved. An approver decides in the <a href={`#/inbox?task=${encodeURIComponent(`assignment:${t.turn_id}`)}`}>Inbox</a>.</p>
        : work.state === "approved" ? <p className="ag-lead">Approved by {by}.</p>
          : <p className="ag-check">Sent back by {by}: {work.decision_note} ARP wrote a new version below.</p>}
      <RichText text={t.narrative ?? ""} />
      {unverified.length > 0 && <p className="ag-check">ARP left out the sentences with these figures, because the sources they name do not hold them: {unverified.join(", ")}.</p>}
      <DisclosureNote turn={t} />
      <div className="ag-next">
        {sourcesOf(readsOf(t)).length > 0 && <button type="button" className="secondary ag-btn" onClick={() => onCite(t.turn_id, 0)}>Show the data read</button>}
        <ExportMenu turn={t} />
      </div>
    </>
  );
}

function Answer({ turn: t, ...actions }: { turn: AgentTurn } & TurnActions) {
  if (t.status === "failed" && t.choice) return <Choose question={t.question} choice={t.choice} onPick={actions.canAsk ? actions.onRetry : undefined} />;
  if (t.status === "failed") {
    const stopped = t.error === "stopped";
    return <Unanswered text={stopped ? "You stopped this answer." : `${sentence(t.error ?? "ARP could not answer this")} Your question is saved.`} stopped={stopped} onRetry={actions.canAsk ? () => actions.onRetry(t.question) : undefined} />;
  }
  if (t.route === "documents") {
    return <><p>ARP reads the documents for this in the Research Desk.</p><div className="ag-next"><a className="button-link secondary ag-btn" href={`#/argus/desk/${t.desk_chat_id}`}>Open the Research Desk</a></div></>;
  }
  if (t.status === "running") return <p className="ag-work loading" role="status">{t.route === "plan" ? "ARP is drafting the plan." : t.route === "assignment" ? "ARP is writing the company analysis. The steps are under Steps." : "ARP is working. The steps are under Steps."}</p>;
  if (t.route === "plan") {
    return (
      <>
        <p>This needs several steps, so ARP drafted a research plan. Nothing has run yet.</p>
        <div className="ag-next"><a className="button-link ag-btn" href={`#/agent/${encodeURIComponent(t.plan_id ?? "")}`}>Review the plan</a></div>
      </>
    );
  }
  if (t.assignment) return <Analysis turn={t} work={t.assignment} {...actions} />;
  if (t.route === "act" && t.proposal) return <ProposedChange turn={t} {...actions} />;
  if (t.route === "code" && t.exploration_id) return <CalculationTurn turn={t} {...actions} />;
  return <ReadAnswer turn={t} {...actions} />;
}

const NO_VALUES = new Set<string>();
/** The companies in the texts of one answer. While it is still written (no `turn`), only a full name counts. */
function Names({ show, turn, children }: { show: ShowNamesOf | null; turn?: AgentTurn; children: ReactNode }) {
  const said = useMemo(() => (turn ? valuesIn([turn.result, turn.earlier_reads]) : NO_VALUES), [turn]);
  const value = useMemo(() => show && ((text: string) => show(text, said)), [show, said]);
  return <LiveNames value={value}>{children}</LiveNames>;
}

/** A chat, oldest question first, with the question in flight at its end. The newest turn fills the view, so its question stands at the top
 * and the answer grows below it. */
export function ChatView({ chat, onAudit, ...actions }: { chat: AskChatState; /** Opens what ARP did for an answer, step by step. */ onAudit?: (turn: string) => void } & Actions) {
  const { turns, asking, error, streamStatus, streamReads, streamText } = chat;
  const [names, setNames] = useState<ShowNamesOf | null>(null); // until the engagements are there, an answer stands as it was written
  const onNames = useCallback((show: ShowNamesOf | null) => setNames(() => show), []);
  return (
    <>
      {turns.length > 0 && <Suspense fallback={null}><LiveCompanies onShow={onNames} /></Suspense>}
      {turns.map((t) => (
        <article key={t.turn_id} className="ag-turn">
          <Question text={t.question} />
          {t.status === "done" && t.route === "read" && <StepsLine steps={stepsOf(t)} />}
          <Names show={names} turn={t}><Answer turn={t} {...actions} onTurn={chat.putTurn} /></Names>
          {onAudit && t.status !== "running" && <p className="ag-audit-open"><button type="button" id={`audit-${t.turn_id}`} className="link-button" onClick={() => onAudit(t.turn_id)}>Audit trail</button></p>}
        </article>
      ))}
      {(asking !== null || error) && (
        <article className="ag-turn">
          <Question text={asking ?? error!.question} />
          {asking !== null ? (
            <>
              <p className="ag-work loading" role="status">{streamStatus ?? "ARP is working."}</p>
              {streamText && <Names show={names}><RichText text={streamText} /></Names>}
              {streamReads.map((r, i) => {
                const figure = figuresOf(streamReads)[i];
                return figure ? <AnswerFigure key={i} figure={figure} /> : <div key={i} className="ag-read"><ReadSection read={r} /></div>;
              })}
            </>
          ) : (
            <Unanswered text={error!.stopped ? error!.text : `${sentence(error!.text)} Nothing was saved.${/try again/i.test(error!.text) ? "" : " Try again to send your question once more."}`} stopped={error!.stopped === true} onRetry={actions.canAsk ? () => actions.onRetry(error!.question) : undefined} />
          )}
        </article>
      )}
    </>
  );
}

/** A calculation without a chat, as the turn its exports and buttons work on. */
export const turnOfExploration = (e: Exploration): AgentTurn => ({
  turn_id: e.id, thread_id: "", route: "code", question: e.question, standalone_question: e.question, reason: "", status: "done", capability: null,
  result: e.result, narrative: e.narrative, narrative_unverified: e.narrative_unverified, error: e.error, exploration_id: e.id, plan_id: null,
  desk_chat_id: null, desk_turn_id: null, refine_turn_id: null, skill: null, earlier_reads: [], steps: [], choice: null, proposal: null, assignment: null,
  ui_blocks: [], output_proposal: null, tainted: false,
});
