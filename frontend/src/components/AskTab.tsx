import "./askTab.css";
import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { OUTPUT_FORMATS, suggestionsFor, turnWorkspaceName, type OutputFormatId } from "../lib/askContext";
import { agentHref, sendsComposer } from "../lib/agent";
import { dayMonth } from "../lib/runs";
import { queryKeys } from "../lib/queryClient";
import type { AskChatState, ThinkingLevel } from "../lib/useAskChat";
import type { TurnThread } from "../types";
import { AgentMark } from "./AgentMark";
import { ReadSection, TurnCard } from "./TurnCard";
import { Icon } from "./Icon";
import { LoadError } from "./LoadError";
import { WorkingLine } from "./ElapsedLine";
import { GAP } from "../lib/gap";

const clock = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

/** The Ask tab of the context panel (spec context-panel; the Ask ARP drawer of spec app-a1b-layout, slice 2, moved here): one chat
 * that sends the page it was opened on as context, and the person's earlier chats. State lives in the app shell (`useAskChat`). */
export function AskTab({ chat }: { chat: AskChatState }) {
  const { view, setView } = chat;
  const threads = useQuery({ queryKey: queryKeys.turnThreads, queryFn: () => api.listTurnThreads() });
  return (
    <div className="ask-tab">
      <div className="ask-bar">
        <p className="ask-tab-line"><AgentMark size={24} named working={chat.asking !== null} /> <span>Agent ARP</span></p>
        <div className="ask-tabs">
          <button type="button" aria-pressed={view === "chat"} onClick={() => setView("chat")}>This chat</button>
          <button type="button" aria-pressed={view === "chats"} onClick={() => setView("chats")}>
            Chats{threads.data ? <>{" "}<span>{threads.data.length}</span></> : null}
          </button>
          <a className="ask-full" href={chat.threadId ? agentHref({ kind: "chat", id: chat.threadId }) : "#/agent"} title="Open this chat in Agent ARP">Full</a>
        </div>
      </div>
      {view === "chat" ? <ThisChat chat={chat} /> : <Chats chat={chat} threads={threads.data} error={threads.error} />}
    </div>
  );
}

function ThisChat({ chat }: { chat: AskChatState }) {
  const {
    page, turns, asking, streamStatus, streamReads, streamText, error, canAsk, draft, setDraft, focusTick,
    skillId, setSkillId, maxTurns, setMaxTurns, thinkingLevel, setThinkingLevel, outputFormat, setOutputFormat,
  } = chat;
  const skillsQuery = useQuery({
    queryKey: ["agent", "skills"],
    queryFn: () => api.listAgentSkills().catch(() => []),
    staleTime: 60_000,
  });
  const log = useRef<HTMLDivElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  // `/`, an `Ask about …` button, "New chat" and choosing a chat end with the composer ready; a page load does not take the focus.
  useEffect(() => {
    if (focusTick > 0) composer.current?.focus();
  }, [focusTick]);
  useEffect(() => {
    const last = log.current?.lastElementChild; // the newest question goes to the top, so its answer reads from the start
    if (log.current && last) log.current.scrollTop += last.getBoundingClientRect().top - log.current.getBoundingClientRect().top;
  }, [turns, asking, streamStatus, streamReads, streamText, error]);

  async function send(question: string) {
    if (await chat.ask(question)) setDraft("");
  }

  return (
    <>
      <div className="ask-context">
        <div>
          <b>{page.label}</b>{" "}
          <span>{page.kind}</span>{" "}
        </div>
        <button type="button" onClick={chat.adoptPage}>Use this page</button>
      </div>
      <div ref={log} className="ask-log" role="log" aria-live="polite" aria-label="Answers" tabIndex={0}>
        {turns.length === 0 && asking === null && !error && (
          <div className="ask-empty">
            <p>Asks about {page.label}. Answers cite their source; nothing changes without your approval.</p>
            {canAsk && (
              <ul>
                {suggestionsFor(page).map((s) => (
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
            {asking !== null ? (
              <>
                <WorkingLine className="ask-working">{streamStatus || "Question sent, waiting for ARP"}</WorkingLine>
                {streamReads.map((r, i) => <ReadSection key={`${r.capability}-${i}`} read={r} />)}
                {streamText && <div className="ask-stream-preview">{streamText}</div>}
              </>
            ) : (
              <p className={error!.stopped ? "muted" : "error-text"} role={error!.stopped ? "status" : "alert"}>{error!.text}</p>
            )}
          </div>
        )}
      </div>
      {chat.missed && <p className="error-text" role="alert">{chat.missed}</p>}
      <form
        className="ask-composer"
        onSubmit={(e) => {
          e.preventDefault();
          void send(draft);
        }}
      >
        {canAsk && (() => {
          const activeOpts = (skillId ? 1 : 0) + (maxTurns !== 1 ? 1 : 0) + (thinkingLevel ? 1 : 0);
          return (
            <div className="ask-controls">
              <select
                className="ask-format-select"
                aria-label="Output format"
                value={outputFormat}
                onChange={(e) => setOutputFormat(e.target.value as OutputFormatId)}
              >
                {OUTPUT_FORMATS.map((f) => (
                  <option key={f.id} value={f.id}>{f.label}</option>
                ))}
              </select>
              <details className="ask-opts">
                <summary className="ask-opts-btn">
                  Options{activeOpts > 0 ? ` (${activeOpts})` : ""}
                </summary>
                <div className="ask-opts-body">
                  <label>
                    <span>Skill</span>
                    <select aria-label="Skill" value={skillId ?? ""} onChange={(e) => setSkillId(e.target.value || null)}>
                      <option value="">Skill: Auto</option>
                      {(Array.isArray(skillsQuery.data) ? skillsQuery.data : []).map((s) => (
                        <option key={s.id} value={s.id}>{s.id}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    <span>Max turns</span>
                    <select aria-label="Max turns" value={maxTurns} onChange={(e) => setMaxTurns(Number(e.target.value))}>
                      <option value={1}>1 turn</option>
                      <option value={3}>3 turns</option>
                      <option value={5}>5 turns (deep)</option>
                    </select>
                  </label>
                  <label>
                    <span>Thinking</span>
                    <select
                      aria-label="Thinking"
                      value={thinkingLevel ?? ""}
                      onChange={(e) => setThinkingLevel((e.target.value || null) as ThinkingLevel | null)}
                    >
                      <option value="">Thinking: Auto</option>
                      <option value="minimal">Thinking: Minimal (fastest)</option>
                      <option value="low">Thinking: Low</option>
                      <option value="medium">Thinking: Medium</option>
                      <option value="high">Thinking: High (deep)</option>
                    </select>
                  </label>
                </div>
              </details>
            </div>
          );
        })()}
        <textarea
          ref={composer}
          aria-label="Question"
          placeholder={`Ask about ${page.label}`}
          rows={3}
          value={draft}
          disabled={!canAsk}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (sendsComposer({ key: e.key, shiftKey: e.shiftKey, isComposing: e.nativeEvent.isComposing })) {
              e.preventDefault();
              void send(draft);
            }
          }}
        />
        <div className="ask-composer-foot">
          <span>{canAsk ? "Enter sends, Shift Enter for a new line" : "Your role can read answers but not ask questions."}</span>
          {asking !== null ? <button type="button" onClick={() => void chat.stop()}><Icon name="Stop" />Stop</button> : <button type="submit" disabled={!canAsk || !draft.trim()}><Icon name="Send" />Ask</button>}
        </div>
      </form>
    </>
  );
}

function Chats({ chat, threads, error }: { chat: AskChatState; threads: TurnThread[] | undefined; error: unknown }) {
  return (
    <div className="ask-chats">
      <button type="button" className="ask-new" onClick={chat.newChat}><Icon name="Add" />New chat about this page</button>
      {chat.loadError && <p className="error-text" role="alert">{chat.loadError}</p>}
      {Boolean(error) && <LoadError what="Chats" error={error} />}
      {threads?.length === 0 && <p className="muted">No chats yet.</p>}
      <ul>
        {(threads ?? []).map((t) => (
          <li key={t.thread_id}>
            <button type="button" onClick={() => void chat.openThread(t.thread_id)}>
              <b>{t.title}</b>
              <span>{turnWorkspaceName(t.workspace)}{GAP}{dayMonth(t.updated_at)} {clock(t.updated_at)}</span>
              <span>{t.turns} question{t.turns === 1 ? "" : "s"}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
