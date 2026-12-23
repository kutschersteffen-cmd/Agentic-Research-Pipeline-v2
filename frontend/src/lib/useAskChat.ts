import { createContext, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { AgentTurn, EarlierRead, TurnContext } from "../types";
import { askContext, formatQuestion, type AskPage, type OutputFormatId } from "./askContext";
import { askErrorText } from "./askError";
import type { PanelTab } from "./contextPanel";
import { plainKey } from "./keys";
import { usePoll } from "./poll";
import { queryKeys } from "./queryClient";

export type ThinkingLevel = "minimal" | "low" | "medium" | "high";

export type AskChatState = ReturnType<typeof useAskChat>;

type AskAboutOptions = { skill?: string; format?: OutputFormatId; maxTurns?: number; thinkingLevel?: ThinkingLevel };

/** What a page needs to ask: open the panel on `Ask`, or start a chat with a given context and the composer prefilled.
 * Pages rendered without the app shell get no-ops. */
export const AskPanelContext = createContext<{
  show: () => void;
  about: (context: TurnContext, text: string, opts?: AskAboutOptions) => void;
  asking: boolean;
}>({ show: () => undefined, about: () => undefined, asking: false });

/** The Ask chat of the context panel (spec app-a1b-layout, slice 2; spec context-panel), kept in the app shell so it survives
 * page changes and the panel closing: its context, thread, answers and draft. `hash` is the page open (`#/<route>`) and
 * `title` its title; an empty chat asks about that page, a chat with a question keeps the page it was asked on. */
export function useAskChat(canAsk: boolean, hash: string, title: string, showPanel: (tab: PanelTab) => void) {
  const queryClient = useQueryClient();
  const here = askContext(hash, title);
  const [pinned, setPinned] = useState<AskPage | null>(null); // the page a chat keeps once it has a question
  const page = pinned ?? here;
  const [view, setView] = useState<"chat" | "chats">("chat");
  const [turns, setTurns] = useState<AgentTurn[]>([]);
  const [threadId, setThreadId] = useState<string>();
  const [draft, setDraft] = useState("");
  const [skillId, setSkillId] = useState<string | null>(null);
  const [maxTurns, setMaxTurns] = useState<number>(1);
  const [thinkingLevel, setThinkingLevel] = useState<ThinkingLevel | null>(null);
  const [outputFormat, setOutputFormat] = useState<OutputFormatId>("auto");
  const [asking, setAsking] = useState<string | null>(null);
  const [streamStatus, setStreamStatus] = useState<string | null>(null);
  const [streamReads, setStreamReads] = useState<EarlierRead[]>([]); // the data that is there while the text is written
  const [streamText, setStreamText] = useState("");
  const [error, setError] = useState<{ question: string; text: string; stopped?: boolean } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [focusTick, setFocusTick] = useState(0); // bumped to put the cursor in the composer
  const running = useRef<{ abort: AbortController; jobId?: string } | null>(null); // the question in flight, for Stop
  const chat = useRef(0); // bumped when the chat is replaced, so an answer to the old one is dropped

  // A code or plan turn runs as a job: one the stream did not wait for (the API restarted, the chat was reloaded) is read
  // from the stored turn every 2 s until the job has written its outcome.
  const pending = turns.find((t) => t.status === "running" && (t.route === "code" || t.route === "plan"));
  const pendingId = pending?.turn_id;
  usePoll(async () => {
    if (!pendingId) return;
    const mine = chat.current;
    const settled = await api.getAgentTurn(pendingId);
    if (mine !== chat.current || settled.status === "running") return;
    setTurns((xs) => xs.map((t) => (t.turn_id === pendingId ? settled : t)));
  }, 2000, pendingId !== undefined);

  function show() {
    setView("chat");
    showPanel("ask");
    setFocusTick((n) => n + 1);
  }

  // `/` opens the panel on Ask with the composer focused.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "/" || !plainKey(e)) return;
      e.preventDefault();
      show();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  async function send(question: string): Promise<boolean> {
    const q = question.trim();
    if (!q || asking !== null || !canAsk) return false;
    return sendFormatted(formatQuestion(q, outputFormat));
  }

  async function sendFormatted(formatted: string): Promise<boolean> {
    if (asking !== null || !canAsk) return false;
    const mine = chat.current;
    const job: NonNullable<typeof running.current> = { abort: new AbortController() };
    running.current = job;
    setPinned(page);
    setAsking(formatted);
    setStreamStatus(null);
    setStreamReads([]);
    setStreamText("");
    setError(null);
    const reqBody = {
      question: formatted,
      context: page.context,
      thread_id: threadId,
      ...(skillId ? { skill: skillId } : {}),
      ...(maxTurns > 1 ? { max_turns: maxTurns } : {}),
      ...(thinkingLevel ? { thinking_level: thinkingLevel } : {}),
    };
    try {
      const postIsMocked = "mock" in api.postAgentTurn;
      const turn = !postIsMocked && typeof api.streamAgentTurn === "function"
        ? await api.streamAgentTurn(reqBody, {
            onStatus: (ev) => {
              if (ev.turn_id) job.jobId = ev.turn_id;
              if (mine === chat.current && ev.label) setStreamStatus(ev.label);
            },
            onRead: (read) => {
              if (mine === chat.current) setStreamReads((prev) => [...prev, read]);
            },
            onDelta: (chunk) => {
              if (mine === chat.current) setStreamText((prev) => prev + chunk);
            },
          }, job.abort.signal)
        : await api.postAgentTurn(reqBody);
      if (mine !== chat.current) return false;
      setTurns((xs) => [...xs, turn]);
      setThreadId(turn.thread_id);
      return true;
    } catch (e) {
      const stopped = job.abort.signal.aborted;
      if (mine === chat.current) setError({ question: formatted, text: stopped ? "You stopped this answer." : askErrorText(e), stopped });
      return false;
    } finally {
      if (running.current === job) running.current = null;
      void queryClient.invalidateQueries({ queryKey: queryKeys.agentLists }); // also when the person moved on: the chat is in the list
      if (mine === chat.current) {
        setAsking(null);
        setStreamStatus(null);
        setStreamReads([]);
        setStreamText("");
      }
    }
  }

  /** Stops the question in flight, or the job of an opened chat's running turn. */
  async function stop() {
    const job = running.current;
    const jobId = job?.jobId ?? pendingId;
    job?.abort.abort();
    if (!jobId) return;
    const mine = chat.current;
    try {
      const stopped = await api.stopAgentTurn(jobId);
      if (mine !== chat.current) return;
      setTurns((xs) => (xs.some((t) => t.turn_id === jobId) ? xs.map((t) => (t.turn_id === jobId ? stopped : t)) : [...xs, stopped]));
      setThreadId(stopped.thread_id);
      setError(null); // the stored turn says it was stopped
    } catch (e) {
      if (mine === chat.current) setLoadError(askErrorText(e));
    } finally {
      void queryClient.invalidateQueries({ queryKey: queryKeys.agentLists });
    }
  }

  /** The question as it was sent, once more. */
  const retry = (question: string) => sendFormatted(question);

  function newChat() {
    chat.current += 1;
    setTurns([]);
    setThreadId(undefined);
    setError(null);
    setLoadError(null);
    setAsking(null);
    setStreamStatus(null);
    setStreamReads([]);
    setStreamText("");
    setPinned(null);
    setView("chat");
    setFocusTick((n) => n + 1);
  }

  async function openThread(id: string) {
    const mine = ++chat.current;
    setLoadError(null);
    setAsking(null); // a question in flight belongs to the chat that is left
    setStreamStatus(null);
    setStreamReads([]);
    setStreamText("");
    try {
      const loaded = await api.getTurnThread(id);
      if (mine !== chat.current) return;
      setTurns(loaded);
      setThreadId(id);
      setPinned(page);
      setError(null);
      setView("chat");
      setFocusTick((n) => n + 1);
    } catch (e) {
      if (mine === chat.current) setLoadError(askErrorText(e));
    }
  }

  /** A page's `Ask about …` button: a new chat (the old one stays under Chats) with this context and the composer prefilled. */
  function about(context: TurnContext, text: string, opts?: AskAboutOptions) {
    if (turns.length > 0 || asking !== null) newChat();
    setPinned({ ...here, context });
    setDraft(text);
    if (opts?.skill !== undefined) setSkillId(opts.skill);
    if (opts?.format !== undefined) setOutputFormat(opts.format);
    if (opts?.maxTurns !== undefined) setMaxTurns(opts.maxTurns);
    if (opts?.thinkingLevel !== undefined) setThinkingLevel(opts.thinkingLevel);
    show();
  }

  /** The command palette's ask: into the open chat, else as the first question of a new chat about this page. */
  function askNow(question: string) {
    show();
    void send(question);
  }

  return {
    view, setView, page, threadId, turns, asking, working: asking !== null || pendingId !== undefined, streamStatus, streamReads, streamText, error, loadError, canAsk, draft, setDraft, focusTick,
    skillId, setSkillId, maxTurns, setMaxTurns, thinkingLevel, setThinkingLevel, outputFormat, setOutputFormat,
    show, newChat, openThread, about, askNow,
    adoptPage: () => setPinned(turns.length > 0 ? here : null),
    ask: send, retry, stop,
  };
}
