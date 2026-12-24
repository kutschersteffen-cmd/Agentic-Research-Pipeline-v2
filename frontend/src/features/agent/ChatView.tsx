import { useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { ReadResult, ReadSection, RichText } from "../../components/TurnCard";
import { askErrorText } from "../../lib/askError";
import { canAccept } from "../../lib/agent";
import { queryKeys } from "../../lib/queryClient";
import { useFocusAfter } from "../../lib/useFocusAfter";
import type { AskChatState } from "../../lib/useAskChat";
import type { AgentTurn, Exploration } from "../../types";
import { AnswerFigure } from "./AnswerFigure";
import { cleanQuestion, exportedTurn, figureNumber, figureOf, figuresOf, isDiscarded, readsOf, singleValue, sourcesOf } from "./answer";
import { DisclosureNote, ExportMenu } from "./ExportMenu";
import { Icon } from "../../components/Icon";

/** Where an answer can go next: a presentation or a research plan about the same question. */
export type NextStep = { mode: "Present" | "Plan"; question: string; explorationId?: string };

type Actions = {
  canAsk: boolean;
  /** Opens source `i` of turn `turnId` in the side panel. */
  onCite: (turnId: string, i: number) => void;
  onNext: (n: NextStep) => void;
  onRetry: (question: string) => void;
};

/** A stored calculation; the key is shared, so an accept shows in the conversation and in the Steps pane at once. */
export const useExploration = (id: string | null) =>
  useQuery({ queryKey: queryKeys.exploration(id ?? ""), queryFn: () => api.getExploration(id!), enabled: id !== null });

export const Question = ({ text }: { text: string }) => <p className="ag-q">{cleanQuestion(text).text}</p>;

function NextRow({ question, explorationId, onNext, children }: { question: string; explorationId?: string; onNext: Actions["onNext"]; children?: ReactNode }) {
  return (
    <div className="ag-next">
      <button type="button" className="secondary ag-btn" onClick={() => onNext({ mode: "Present", question, explorationId })}><Icon name="Analytics" />Make a presentation</button>
      <button type="button" className="secondary ag-btn" onClick={() => onNext({ mode: "Plan", question, explorationId })}>Turn into a research plan</button>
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
function Written({ text, sources, onCite }: { text: string | null | undefined; sources: number; onCite: (i: number) => void }) {
  const cites = <Cites count={sources} onCite={onCite} />;
  if (text?.trim()) return <RichText text={text} end={cites} />;
  return sources > 0 ? <p>{sources === 1 ? "Source" : "Sources"} {cites}</p> : null;
}

function CheckFigures({ numbers }: { numbers: number[] }) {
  if (numbers.length === 0) return null;
  return <p className="ag-check">ARP did not find these figures in the data it read: {numbers.join(", ")}. Check them before you use the answer.</p>;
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

const sentence = (text: string) => (/[.!?]$/.test(text.trim()) ? text.trim() : `${text.trim()}.`);
const isFlat = (v: unknown) => v === null || typeof v !== "object";
const isTable = (v: unknown) => Array.isArray(v) && v.every((row) => !isFlat(row) && Object.values(row as object).every(isFlat));

/** What the code returned, when it is no figure: a table or facts where it has that shape, one value in words, anything else as stored. */
function CalculationResult({ result, id }: { result: unknown; id: string }) {
  const csvName = `calculation-${id.slice(0, 8)}.csv`;
  if (result === null || result === undefined) return <p className="ag-lead">The calculation returned no value.</p>;
  if (isFlat(result)) return <p className="ag-result">{typeof result === "number" ? figureNumber(result) : String(result)}</p>;
  if (isTable(result)) return <div className="ag-read"><ReadResult result={{ rows: result }} csvName={csvName} /></div>;
  if (!Array.isArray(result) && Object.values(result).every((v) => isFlat(v) || isTable(v)) && Object.values(result).filter((v) => !isFlat(v)).length <= 1) {
    return <div className="ag-read"><ReadResult result={result} csvName={csvName} /></div>;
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
  return (
    <>
      <Written text={e.narrative} sources={sourcesOf([], e).length} onCite={(i) => onCite(turn.turn_id, i)} />
      <CheckFigures numbers={e.narrative_unverified} />
      <DisclosureNote turn={turn} />
      {figure ? <AnswerFigure figure={figure} actions={<ExportMenu turn={turn} />} />
        : <CalculationResult result={e.result} id={e.id} />}
      {error && <p className="error-text" role="alert">{error}</p>}
      {canAccept(e) ? (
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
          {canAsk && <NextRow question={e.question} explorationId={e.id} onNext={onNext}>{!figure && <ExportMenu turn={turn} />}</NextRow>}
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

function ReadAnswer({ turn: t, canAsk, onCite, onNext }: { turn: AgentTurn } & Actions) {
  const reads = readsOf(t);
  const narrative = t.narrative?.trim() || null;
  const figures = figuresOf(reads);
  const files = exportedTurn(t);
  const chart = figures.findLastIndex((f) => f !== null); // the last series read is the one the answer is about
  const exportAt = chart >= 0 ? chart : null;
  return (
    <>
      <Written text={narrative} sources={sourcesOf(reads).length} onCite={(i) => onCite(t.turn_id, i)} />
      <CheckFigures numbers={t.narrative_unverified ?? []} />
      <DisclosureNote turn={t} />
      {reads.map((r, i) => {
        const figure = figures[i];
        if (figure) return <AnswerFigure key={i} figure={figure} actions={i === exportAt && <ExportMenu turn={files} />} />;
        if (narrative && chart >= 0) return null; // a lookup on the way to the figure: its data is under Sources
        const single = singleValue(r.result);
        if (single) return <p key={i} className="ag-result"><small>{single.label}</small> {single.value}</p>;
        return <div key={i} className="ag-read"><ReadResult result={r.result} capability={r.capability} csvName={`${r.capability}-${t.turn_id.slice(0, 8)}.csv`} written={narrative !== null} /></div>;
      })}
      {canAsk && <NextRow question={cleanQuestion(t.question).text} onNext={onNext}>{exportAt === null && <ExportMenu turn={t} />}</NextRow>}
    </>
  );
}

function Answer({ turn: t, ...actions }: { turn: AgentTurn } & Actions) {
  if (t.status === "failed") {
    const stopped = t.error === "stopped";
    return <Unanswered text={stopped ? "You stopped this answer." : `${sentence(t.error ?? "ARP could not answer this")} Your question is saved.`} stopped={stopped} onRetry={actions.canAsk ? () => actions.onRetry(t.question) : undefined} />;
  }
  if (t.route === "documents") {
    return <><p>ARP reads the documents for this in the Research Desk.</p><div className="ag-next"><a className="button-link secondary ag-btn" href={`#/argus/desk/${t.desk_chat_id}`}>Open the Research Desk</a></div></>;
  }
  if (t.status === "running") return <p className="ag-work loading" role="status">{t.route === "plan" ? "ARP is drafting the plan." : "ARP is working. The steps are under Steps."}</p>;
  if (t.route === "plan") {
    return (
      <>
        <p>This needs several steps, so ARP drafted a research plan. Nothing has run yet.</p>
        <div className="ag-next"><a className="button-link ag-btn" href={`#/agent/${encodeURIComponent(t.plan_id ?? "")}`}>Review the plan</a></div>
      </>
    );
  }
  if (t.route === "code" && t.exploration_id) return <CalculationTurn turn={t} {...actions} />;
  return <ReadAnswer turn={t} {...actions} />;
}

/** A chat, oldest question first, with the question in flight at its end. The newest turn fills the view, so its question stands at the top
 * and the answer grows below it. */
export function ChatView({ chat, ...actions }: { chat: AskChatState } & Actions) {
  const { turns, asking, error, streamStatus, streamReads, streamText } = chat;
  return (
    <>
      {turns.map((t) => (
        <article key={t.turn_id} className="ag-turn">
          <Question text={t.question} />
          <Answer turn={t} {...actions} />
        </article>
      ))}
      {(asking !== null || error) && (
        <article className="ag-turn">
          <Question text={asking ?? error!.question} />
          {asking !== null ? (
            <>
              <p className="ag-work loading" role="status">{streamStatus ?? "ARP is working."}</p>
              {streamText && <RichText text={streamText} />}
              {streamReads.map((r, i) => {
                const figure = figuresOf(streamReads)[i];
                return figure ? <AnswerFigure key={i} figure={figure} /> : <div key={i} className="ag-read"><ReadSection read={r} /></div>;
              })}
            </>
          ) : (
            <Unanswered text={error!.stopped ? error!.text : `${sentence(error!.text)} Nothing was saved. Try again to send your question once more.`} stopped={error!.stopped === true} onRetry={actions.canAsk ? () => actions.onRetry(error!.question) : undefined} />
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
  desk_chat_id: null, desk_turn_id: null, refine_turn_id: null, skill: null, earlier_reads: [], steps: [],
});
