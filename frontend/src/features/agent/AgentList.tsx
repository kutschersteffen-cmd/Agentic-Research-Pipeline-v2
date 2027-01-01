import { LineIcon } from "../../components/LineIcon";
import { Icon, PaneIcon } from "../../components/Icon";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { usePresentations } from "../../components/PresentThread";
import { useRefineThreads } from "../../components/RefineThread";
import { agentHref, agentSelection, modeOfSearch, threadRows, waitingRows } from "../../lib/agent";
import { safeDecode } from "../../lib/nav";
import { queryKeys } from "../../lib/queryClient";
import { waitingRfps } from "../../lib/rfp";
import type { AskChatState } from "../../lib/useAskChat";
import "./agentPage.css";
import { cleanQuestion } from "./answer";
import { Mark, MARK_OF_ROW } from "./StepList";

const POLL_MS = 5000;
const list = <T,>(name: string, queryFn: () => Promise<T[]>) => ({ queryKey: [...queryKeys.agentLists, name], queryFn });

/** The left pane of Agent ARP: the search over the whole app, a new chat, what waits for the person, every chat, and the documents ARP writes. It reads its own lists, so
 * it is the same on every page of the area. */
export function AgentList({ hash, search, chat, onSearch, onPick }: { hash: string; search: string; chat: AskChatState; onSearch: () => void; onPick: () => void }) {
  const inbox = useQuery({ ...list("inbox", api.getAgentInbox), refetchInterval: POLL_MS });
  const rfps = useQuery({ ...list("rfps", api.listRfpProjects), refetchInterval: POLL_MS });
  const chats = useQuery({ queryKey: queryKeys.turnThreads, queryFn: () => api.listTurnThreads(), refetchInterval: (q) => (q.state.data?.some((t) => t.status === "running") ? POLL_MS : false) });
  const plans = useQuery({ ...list("plans", api.listPlans), refetchInterval: (q) => (q.state.data?.some((p) => p.status === "running") ? POLL_MS : false) });
  const asks = useQuery(list("asks", api.listAskThreads));
  const explorations = useQuery(list("explorations", api.listExplorations));
  const refines = useRefineThreads();
  const presentations = usePresentations();

  const [, tab, ...params] = hash.replace(/^#/, "").split("/").map(safeDecode);
  const page = tab === "agent" ? modeOfSearch(search) : null;
  const selected = tab === "agent" ? agentSelection(params) : null;
  const current = selected ? agentHref(selected) : page === "rfp" ? `#/agent${search}` : null;
  const waiting = [...waitingRows(inbox.data ?? [], chats.data), ...waitingRfps(chat.canAsk ? rfps.data ?? [] : [])]; // a viewer decides no answers
  const waits = new Set(waiting.map((w) => w.key));
  const rows = threadRows({ chats: chats.data, asks: asks.data, plans: plans.data, explorations: explorations.data, refines: refines.threads, presentations: presentations.rows })
    .filter((r) => !waits.has(`${r.kind}:${r.id}`));
  // An RFP's changes stand on its own page.
  const hrefOf = (r: (typeof rows)[number]) => (r.kind === "refine" && r.id.startsWith("rfp/") ? `#/agent?mode=rfp&project=${r.id.slice(4)}` : agentHref({ kind: r.kind, id: r.id }));
  const failed = [inbox, rfps, chats, plans, asks, explorations].some((q) => q.isError) || refines.error || presentations.error;
  const link = (href: string, text: string, on: boolean) => <li><a href={href} aria-current={on ? "page" : undefined}><PaneIcon page={text} /><span>{text}</span></a></li>;

  return (
    <aside className="wb-list ag-list" aria-label="Agent ARP" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <h2><LineIcon name="Agent ARP" size={16} />Agent ARP</h2>
      <button type="button" className="secondary ag-search" aria-keyshortcuts="Control+K Meta+K" onClick={onSearch}><Icon name="Search" />Search<kbd aria-hidden="true">Ctrl K</kbd></button>
      {chat.canAsk && <a className="button-link secondary ag-new" href="#/agent" onClick={() => { chat.newChat(); chat.setDraft(""); }}><Icon name="Add" />New chat</a>}
      {failed && <p className="error-text wb-note" role="alert">Some chats could not be loaded. Reload the page to try again.</p>}
      <h3>Waiting for you</h3>
      {waiting.length === 0 ? <p className="wb-note">Nothing is waiting.</p> : (
        <ul className="ag-waiting">
          {waiting.map((w) => (
            <li key={w.key}><a href={w.href} title={`${w.what}: ${w.title}`} aria-current={w.href === current ? "page" : undefined}><Mark mark="wait" /><span>{w.title}</span></a></li>
          ))}
        </ul>
      )}
      <h3>Chats</h3>
      <div className="ag-chats">
        {rows.length === 0 && chat.unanswered.length === 0 ? <p className="wb-note">No chats yet.</p> : (
          <ul>
            {chat.unanswered.map((f) => { // the first question of a new chat, until its answer gives the chat an address
              const text = cleanQuestion(f.question).text;
              return <li key={f.at}><a href="#/agent" title={text} aria-current={tab === "agent" && current === null && page === null && chat.at === f.at ? "page" : undefined} onClick={() => chat.openUnanswered(f.at)}><Mark mark={f.error ? "flag" : "run"} /><span>{text}</span></a></li>;
            })}
            {rows.map((r) => {
              const href = hrefOf(r);
              const running = chat.working && r.kind === "chat" && r.id === chat.threadId;
              return <li key={`${r.kind}:${r.id}`}><a href={href} title={r.title} aria-current={href === current ? "page" : undefined}><Mark mark={running ? "run" : MARK_OF_ROW[r.state]} /><span>{r.title}</span></a></li>;
            })}
          </ul>
        )}
      </div>
      <h3>Documents</h3>
      <ul>
        {link("#/agent?mode=presentation", "Presentations", selected === null && page === "Present")}
        {link("#/agent?mode=rfp", "RFP answers", selected === null && page === "rfp" && ![...waiting.map((w) => w.href), ...rows.map(hrefOf)].includes(current ?? ""))}
        {link("#/reports", "Standard reports", tab === "reports")}
        {link("#/agent?mode=tasks", "Tasks", selected === null && page === "tasks")}
        {link("#/backgroundAgents", "Background agents", tab === "backgroundAgents" || page === "agents")}
      </ul>
    </aside>
  );
}
