import "./askDrawer.css";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { SUGGESTIONS, turnWorkspaceName } from "../lib/askContext";
import { sendsComposer } from "../lib/agent";
import { dayMonth } from "../lib/runs";
import { queryKeys } from "../lib/queryClient";
import type { AskDrawerState } from "../lib/useAskDrawer";
import type { TurnThread } from "../types";
import { AgentMark } from "./AgentMark";
import { TurnCard } from "./TurnCard";

const clock = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

/** The Ask ARP drawer on the right of every app page (spec app-a1b-layout, slice 2): one chat that sends the page it was
 * opened on as context, and the person's earlier chats. State lives in the app shell (`useAskDrawer`); this is rendered
 * only while the drawer is open. */
export function AskDrawer({ drawer }: { drawer: AskDrawerState }) {
  const { view, setView, close } = drawer;
  const threads = useQuery({ queryKey: queryKeys.turnThreads, queryFn: () => api.listTurnThreads() });
  // Opening, "New chat" and choosing a chat all end on This chat with the composer ready.
  useEffect(() => {
    if (view === "chat") drawer.composer.current?.focus();
  }, [view, drawer.composer]);
  return (
    <aside className="ask-drawer" aria-label="Ask ARP">
      <header className="ask-drawer-head">
        <AgentMark size={24} named working={drawer.asking !== null} />
        <h2>Ask ARP</h2>
        <div className="ask-drawer-tabs">
          <button type="button" aria-pressed={view === "chat"} onClick={() => setView("chat")}>This chat</button>
          <button type="button" aria-pressed={view === "chats"} onClick={() => setView("chats")}>
            Chats{threads.data ? <>{" "}<span>{threads.data.length}</span></> : null}
          </button>
        </div>
        <button type="button" className="ask-drawer-close" onClick={close}>Close <kbd>Esc</kbd></button>
      </header>
      {view === "chat" ? <ThisChat drawer={drawer} /> : <Chats drawer={drawer} threads={threads.data} failed={threads.isError} />}
    </aside>
  );
}

function ThisChat({ drawer }: { drawer: AskDrawerState }) {
  const { page, turns, asking, error, canAsk, composer } = drawer;
  const [text, setText] = useState("");
  const log = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = log.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns, asking, error]);

  async function send(question: string) {
    if (await drawer.ask(question)) setText("");
  }

  return (
    <>
      <div className="ask-context">
        <div>
          <b>{page.label}</b>{" "}
          <span>{page.kind}</span>{" "}
        </div>
        <button type="button" onClick={drawer.adoptPage}>Use this page</button>
      </div>
      <div ref={log} className="ask-log" role="log" aria-live="polite" aria-label="Answers" tabIndex={0}>
        {turns.length === 0 && asking === null && !error && (
          <div className="ask-empty">
            <p>Asks about {page.label}. Answers cite their source; nothing changes without your approval.</p>
            {canAsk && (
              <ul>
                {SUGGESTIONS[page.kind].map((s) => (
                  <li key={s}><button type="button" onClick={() => void send(s)}>{s}</button></li>
                ))}
              </ul>
            )}
          </div>
        )}
        {turns.map((t) => (
          <div key={t.turn_id} className="ask-turn">
            <p className="ask-question">{t.question}</p>
            <p className="ask-answerer"><AgentMark size={16} named /> ARP</p>
            <TurnCard turn={t} />
          </div>
        ))}
        {(asking !== null || error) && (
          <div className="ask-turn">
            <p className="ask-question">{asking ?? error!.question}</p>
            {asking !== null ? <p className="ask-working" role="status">Working…</p> : <p className="error-text" role="alert">{error!.text}</p>}
          </div>
        )}
      </div>
      <form
        className="ask-composer"
        onSubmit={(e) => {
          e.preventDefault();
          void send(text);
        }}
      >
        <textarea
          ref={composer}
          aria-label="Question"
          placeholder={`Ask about ${page.label}`}
          rows={3}
          value={text}
          disabled={!canAsk}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (sendsComposer({ key: e.key, shiftKey: e.shiftKey, isComposing: e.nativeEvent.isComposing })) {
              e.preventDefault();
              void send(text);
            }
          }}
        />
        <div className="ask-composer-foot">
          <span>{canAsk ? "Enter sends, Shift Enter for a new line" : "Your role can read answers but not ask questions."}</span>
          <button type="submit" disabled={!canAsk || asking !== null || !text.trim()}>Ask</button>
        </div>
      </form>
    </>
  );
}

function Chats({ drawer, threads, failed }: { drawer: AskDrawerState; threads: TurnThread[] | undefined; failed: boolean }) {
  return (
    <div className="ask-chats">
      <button type="button" className="ask-new" onClick={drawer.newChat}>New chat about this page</button>
      {drawer.loadError && <p className="error-text" role="alert">{drawer.loadError}</p>}
      {failed && <p className="error-text" role="alert">Chats could not be loaded.</p>}
      {threads?.length === 0 && <p className="muted">No chats yet.</p>}
      <ul>
        {(threads ?? []).map((t) => (
          <li key={t.thread_id}>
            <button type="button" onClick={() => void drawer.openThread(t.thread_id)}>
              <b>{t.title}</b>
              <span>{turnWorkspaceName(t.workspace)} · {dayMonth(t.updated_at)} {clock(t.updated_at)}</span>
              <span>{t.turns} question{t.turns === 1 ? "" : "s"}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
