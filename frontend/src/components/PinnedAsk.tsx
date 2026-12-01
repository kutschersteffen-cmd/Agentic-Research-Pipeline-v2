import "./pinnedAsk.css";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { askErrorText } from "../lib/askError";
import type { AgentAsk } from "../types";
import { AskCard } from "./AskCards";

/** Ask ARP pinned beside a page: one thread, questions at the bottom, and an answer window that is always there
 * (empty it says what to ask). Answers are the Agent screen's `/api/agent/asks`, so every question also appears
 * there as a thread. */
export function PinnedAsk({ about, canAsk, suggestions, prefill }: { about: string; canAsk: boolean; suggestions: string[]; prefill?: { text: string } }) {
  const [asks, setAsks] = useState<AgentAsk[]>([]);
  const [asking, setAsking] = useState<string | null>(null);
  const [error, setError] = useState<{ question: string; text: string } | null>(null);
  const [text, setText] = useState("");
  const log = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (!prefill) return;
    setText(prefill.text);
    field.current?.focus();
  }, [prefill]);
  const threadId = asks.at(-1)?.thread_id ?? null;

  useEffect(() => {
    const el = log.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [asks, asking]);

  async function ask(question: string) {
    const q = question.trim();
    if (!q || asking !== null || !canAsk) return;
    setAsking(q);
    setError(null);
    try {
      const a = await api.agentPost<AgentAsk>("/api/agent/asks", threadId ? { question: q, thread_id: threadId } : { question: q });
      setAsks((xs) => [...xs, a]);
      setText("");
    } catch (e) {
      setError({ question: q, text: askErrorText(e) });
    } finally {
      setAsking(null);
    }
  }

  return (
    <aside className="ask-panel" aria-label="Ask ARP">
      <header className="ask-panel-head">
        <span className="ask-panel-dot" aria-hidden="true" />
        <div>
          <h2>Ask ARP</h2>
          <p className="muted">about {about}</p>
        </div>
        {threadId && <a href={`#/agent/ask/${encodeURIComponent(threadId)}`}>Open thread</a>}
      </header>
      <div ref={log} className="ask-panel-window" role="log" aria-live="polite" aria-label="Answers" tabIndex={0}>
        {asks.length === 0 && asking === null && (
          <div className="ask-panel-empty">
            <p className="muted">{canAsk ? `Answers appear here, with their sources. Ask about ${about}.` : "Your role can read answers but not ask questions."}</p>
            {canAsk && (
              <ul>
                {suggestions.map((s) => (
                  <li key={s}>
                    <button type="button" className="secondary" onClick={() => void ask(s)}>{s}</button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {asks.map((a) => (
          <div key={a.id} className="ask-turn">
            <p className="ask-question">{a.question}</p>
            {a.error ? <p className="ask-card error-text">{a.error}</p> : a.response && <AskCard response={a.response} />}
          </div>
        ))}
        {asking !== null && (
          <div className="ask-turn">
            <p className="ask-question">{asking}</p>
            <p className="ask-card muted" role="status">Working…</p>
          </div>
        )}
        {error && (
          <div className="ask-turn">
            <p className="ask-question">{error.question}</p>
            <p className="error-text" role="alert">{error.text}</p>
          </div>
        )}
      </div>
      <form
        className="ask-panel-form"
        onSubmit={(e) => {
          e.preventDefault();
          void ask(text);
        }}
      >
        <input ref={field} type="text" aria-label={`Ask about ${about}`} placeholder={`Ask about ${about}`} value={text} disabled={!canAsk} onChange={(e) => setText(e.target.value)} autoComplete="off" enterKeyHint="send" />
        <button type="submit" disabled={!canAsk || asking !== null || !text.trim()}>Ask</button>
      </form>
    </aside>
  );
}
