import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { api } from "../../api/client";
import { typedApi, unwrap } from "../../api/typedClient";
import { AskBox, EXAMPLES } from "../../components/desk/AskBox";
import { DeskAnswer } from "../../components/desk/DeskAnswer";
import { RecentQuestions } from "../../components/desk/RecentQuestions";
import { ToolRow } from "../../components/desk/ToolRow";
import { errorDetail } from "../../lib/barrier";
import { PanelShowContext, PanelShownContext, useContextSelection, type PanelSelection } from "../../lib/contextPanel";
import { flowScope, runScope } from "../../lib/deskOrigin";
import { problem } from "../../lib/deskRows";
import { useLeaveQuestion } from "../../lib/useLeaveQuestion";
import type { DeskQuestionScope, DeskScopeItem, DeskUpload } from "../../types";
import "../../styles/rdLabDesk.css";
import { Icon } from "../../components/Icon";

type Named = DeskQuestionScope["companies"][number];
type Item = Pick<DeskScopeItem, "kind" | "ref">;
/** A name that fits several companies: the question waits until the person says which one is meant. */
interface Unclear { question: string; meant: Named[]; open: DeskQuestionScope["ambiguous"] }

const company = (c: Named): Item => ({ kind: "company", ref: c.company_id });

/** #/argus/desk, #/argus/desk/<chatId> and #/argus/desk/recent. One question, one answer per company: the companies come from
 * the question, and every question stands on its own. The ask box stays put while the part below it changes. */
export function ResearchDesk({ view }: { view: string | null }) {
  const [text, setText] = useState("");
  const [typed, setTyped] = useState(false); // the box holds what a person typed, not an example or the question of an open chat
  const { question: leaving, release } = useLeaveQuestion(typed && text.trim() !== "", () => {}, undefined, { typed: true });
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [unclear, setUnclear] = useState<Unclear | null>(null);
  const [readsAll, setReadsAll] = useState<{ chatId: number; total: number } | null>(null);
  const [attached, setAttached] = useState<number | null>(null); // the chat that holds the attached report
  const origin = useOrigin();
  const input = useRef<HTMLTextAreaElement>(null);
  const upload = useAttached(attached);
  const chatId = view === "recent" ? null : view;
  const showPanel = useContext(PanelShowContext);
  const panelShown = useContext(PanelShownContext);
  const atStart = !unclear && !trouble && !busy && attached === null && view === null; // the page with the examples

  useEffect(() => { setTrouble(null); setUnclear(null); setAttached(null); }, [view]);
  const asked = useQuery({ queryKey: ["desk-chat", chatId], queryFn: () => api.getDeskChat(chatId!), enabled: chatId !== null, retry: false }).data?.turns.at(-1)?.question;
  useEffect(() => { setTyped(false); setText(chatId === null ? "" : asked ?? ""); }, [chatId, asked]);

  const reset = () => { setTyped(false); setText(""); setTrouble(null); setUnclear(null); setAttached(null); };

  const start = async (question: string, scope: Item[], total: number | null) => {
    const own: Item[] = upload?.status === "ready" ? [{ kind: "upload", ref: String(upload.id) }] : [];
    if (!scope.length && !own.length) return setTrouble("ARP has no report yet. Attach one and ask again.");
    const id = own.length ? attached! : (await api.createDeskChat()).id;
    await api.putDeskScope(id, [...scope, ...own]);
    await api.postDeskTurn(id, question, "quick");
    setAttached(null);
    setTyped(false);
    release(); // asking empties the box
    setReadsAll(total === null ? null : { chatId: id, total });
    window.location.hash = `#/argus/desk/${id}`;
  };
  const guarded = async (job: () => Promise<void>) => {
    setBusy(true);
    setTrouble(null);
    setUnclear(null);
    await job().catch((e: Error) => setTrouble(problem(e.message)));
    setBusy(false);
  };
  const ask = (question: string) => guarded(async () => {
    const found = unwrap(await typedApi.POST("/api/desk/question-scope", { body: { question } }));
    if (found.ambiguous.length) return setUnclear({ question, meant: found.companies, open: found.ambiguous });
    if (found.named) return start(question, found.companies.map(company), null);
    if (upload) return start(question, [], null); // a question that names nobody is about the attached report
    if (origin?.scope.length) return start(question, origin.scope.map(({ kind, ref }) => ({ kind, ref })), null);
    return start(question, found.companies.map(company), found.total);
  });
  const mean = ({ question, meant, open }: Unclear, c: Named) => {
    const next = { question, meant: [...meant, c], open: open.slice(1) };
    if (next.open.length) setUnclear(next);
    else void guarded(() => start(question, next.meant.map(company), null));
  };
  const attach = (file: File) => guarded(async () => {
    const { id } = await api.createDeskChat();
    await api.uploadDeskFile(id, file);
    setAttached(id);
  });

  return (
    <div className="page desk-page scr-page">
      {leaving}
      <header className="scr-head page-bar"><h1>Research Desk</h1></header>
      <nav className="desk-nav" aria-label="Research Desk">
        {atStart && !panelShown && <button type="button" className="secondary" data-opens-panel="" aria-label="Steps and sources" onClick={() => showPanel()}><Icon name="Source" /><span className="desk-long">Steps and sources</span><span className="desk-short">Sources</span></button>}
        <a className="button-link" href="#/argus/desk/recent" aria-current={view === "recent" ? "page" : undefined}>Recent questions</a>
        <a className="button-link" href="#/argus/desk" onClick={reset}><Icon name="Add" />New question</a>
      </nav>
      {unclear ? (
        <Below text={`“${unclear.open[0].term}” can mean ${unclear.open[0].companies.length === 2 ? "two" : unclear.open[0].companies.length} companies. Which one?`} tone="act">
          {unclear.open[0].companies.map((c) => <button key={c.company_id} type="button" className="secondary" onClick={() => mean(unclear, c)}>{c.name}</button>)}
        </Below>
      ) : trouble ? <Below text={trouble} tone="act" />
        : busy ? <Below text="One moment" tone="work" />
        : attached !== null ? <Attached upload={upload} onRemove={() => setAttached(null)} />
        : view === "recent" ? <RecentQuestions />
        : chatId ? <DeskAnswer key={chatId} chatId={chatId} readsAll={String(readsAll?.chatId) === chatId ? readsAll!.total : null} />
        : <><ToolRow text={origin?.error ?? origin?.banner} tone={origin?.error ? "act" : undefined} /><Start onPick={(question) => { setTyped(false); setText(question); input.current?.focus(); }} /></>}
      <AskBox text={text} onText={(t) => { setTyped(true); setText(t); }} canAsk={!busy && !origin?.loading && (attached === null || upload?.status === "ready")} onAsk={() => void ask(text.trim())} onFile={(f) => void attach(f)} input={input} />
    </div>
  );
}

const READS = [
  { icon: "Document", name: "Reports", what: "Annual reports and filings on file" },
  { icon: "Results", name: "Extracted values", what: "Reviewed values with their page" },
  { icon: "Upload", name: "Attached reports", what: "Only for this question" },
] as const;

/** The start page: what to ask, with two questions that fill the field (they send nothing), and in the right panel what the desk reads. */
function Start({ onPick }: { onPick: (question: string) => void }) {
  const selection = useMemo<PanelSelection>(() => ({
    title: "Steps and sources", tabs: {},
    panes: [{
      id: "steps", label: "Steps",
      content: (
        <>
          <p className="muted">The desk reads these when it answers.</p>
          <ul className="desk-reads">
            {READS.map((r) => <li key={r.name}><Icon name={r.icon} /><b>{r.name}</b><small>{r.what}</small></li>)}
          </ul>
        </>
      ),
    }],
  }), []);
  useContextSelection(selection);
  return (
    <section className="desk-body desk-start">
      <h2>What do you want to know from the reports?</h2>
      <p className="muted">Name the companies and ask. Every value comes with its page.</p>
      <table className="desk-examples">
        <thead><tr><th scope="col">Example</th><th scope="col">Answer</th></tr></thead>
        <tbody>
          {EXAMPLES.map((e) => (
            <tr key={e.question} onClick={() => onPick(e.question)}>
              <td><button type="button" className="link-button" onClick={(ev) => { ev.stopPropagation(); onPick(e.question); }}>{e.question}</button></td>
              <td className="muted">{e.answer}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Below(props: Parameters<typeof ToolRow>[0]) {
  return <><ToolRow {...props} /><section className="desk-body" /></>;
}

function Attached({ upload, onRemove }: { upload: DeskUpload | undefined; onRemove: () => void }) {
  const remove = <button type="button" className="secondary" onClick={onRemove}><Icon name="Remove" />Remove</button>;
  if (!upload || upload.status === "reading") return <Below text={upload ? `Reading ${upload.filename}` : "Reading the report"} tone="work">{remove}</Below>;
  if (upload.status === "failed") return <Below text={`${upload.filename} could not be used: ${upload.error ?? "it could not be read"}. Attach another file.`} tone="act">{remove}</Below>;
  return <Below text={`${upload.detected_company_name ? `${upload.detected_company_name}, ` : ""}${upload.filename} attached`}>{remove}</Below>;
}

/** The attached report's record, read again while ARP still reads the file. */
function useAttached(chatId: number | null): DeskUpload | undefined {
  return useQuery({
    queryKey: ["desk-uploads", chatId], queryFn: () => api.listDeskUploads(chatId!), enabled: chatId !== null,
    refetchInterval: (q) => (q.state.data?.at(-1)?.status === "reading" ? 2000 : false),
  }).data?.at(-1);
}

/** Handed over from an extraction (`?flow=`) or a run (`?run=`): a question that names no company reads theirs. */
function useOrigin(): { scope: DeskScopeItem[]; banner?: string; error?: string; loading?: boolean } | null {
  const query = new URLSearchParams(useLocation().search);
  const flowId = query.get("flow");
  const runId = query.get("run");
  const flow = useQuery({ queryKey: ["argus-flow", flowId], queryFn: () => api.getArgusFlow(flowId!), enabled: !runId && flowId !== null, retry: false });
  if (runId) return runScope(runId);
  if (flow.error) return { scope: [], error: flow.error.message.startsWith("404") ? "That extraction was not found." : errorDetail(flow.error) };
  if (flow.data) return flowScope(flow.data);
  return flowId ? { scope: [], loading: true } : null;
}
