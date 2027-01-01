import { createContext, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { projectQuery } from "./argusProjects";
import type { AgentTurn, EarlierRead, TurnContext } from "../types";
import { askContext, formatQuestion, type AskPage, type OutputFormatId } from "./askContext";
import { askErrorText } from "./askError";
import type { PanelTab } from "./contextPanel";
import { plainKey } from "./keys";
import { usePoll } from "./poll";
import { queryKeys } from "./queryClient";

export type ThinkingLevel = "minimal" | "low" | "medium" | "high";

/** A question on its way, or one that failed and waits for another try. `at` is the chat it was asked in: a thread's id, or `new:<n>` before
 * the first answer. It stays with that chat while the person reads another one. */
export type AskInFlight = {
  at: string; question: string; abort: AbortController; jobId?: string; status: string | null; reads: EarlierRead[]; text: string;
  error: { text: string; stopped: boolean; technical?: string } | null;
};
const NO_READS: EarlierRead[] = [];
export const isNewChat = (at: string) => at.startsWith("new:");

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
  const opened = askContext(hash, title);
  const project = useQuery({ ...projectQuery(opened.context.project_id ?? ""), enabled: Boolean(opened.context.project_id) }).data;
  const here = opened.kind === "Project" ? { ...opened, label: project?.name ?? "Argus" } : opened; // a project's title once it is loaded
  const [pinned, setPinned] = useState<AskPage | null>(null); // the page a chat keeps once it has a question
  const page = pinned ?? here;
  const [view, setView] = useState<"chat" | "chats">("chat");
  const [stored, setTurns] = useState<AgentTurn[]>([]);
  const [threadId, setThreadId] = useState<string>();
  const [draft, setDraft] = useState("");
  const [skillId, setSkillId] = useState<string | null>(null);
  const [maxTurns, setMaxTurns] = useState<number>(1);
  const [thinkingLevel, setThinkingLevel] = useState<ThinkingLevel | null>(null);
  const [outputFormat, setOutputFormat] = useState<OutputFormatId>("auto");
  const [flights, setFlights] = useState<AskInFlight[]>([]); // at most one for each chat
  const [missed, setMissed] = useState<string | null>(null); // a question that failed while another chat was open
  const [loadError, setLoadError] = useState<string | null>(null);
  const [focusTick, setFocusTick] = useState(0); // bumped to put the cursor in the composer
  const [at, setAt] = useState("new:0"); // the open chat, as in `AskInFlight.at`; a stored one from the click on, before its turns are there
  const open = useRef(at); // the same, for a request that answers later
  const news = useRef(0);
  const answered = useRef<AgentTurn[]>([]); // this visit's answers: a thread read just before one was stored lacks it

  const flight = flights.find((f) => f.at === at);
  const asking = flight && !flight.error ? flight.question : null;
  const error = flight?.error ? { question: flight.question, ...flight.error } : null;
  // ARP stores a calculation or plan turn while it still runs: until the answer is here the question in flight stands for it.
  const turns = asking !== null && flight?.jobId ? stored.filter((t) => t.turn_id !== flight.jobId) : stored;

  // A code or plan turn runs as a job: one the stream did not wait for (the API restarted, the chat was reloaded) is read
  // from the stored turn every 2 s until the job has written its outcome.
  const pending = (threadId ?? at) !== at ? undefined : turns.find((t) => t.status === "running" && (t.route === "code" || t.route === "plan" || t.route === "assignment"));
  const pendingId = pending?.turn_id;
  usePoll(async () => {
    if (!pendingId) return;
    const mine = open.current;
    const settled = await api.getAgentTurn(pendingId);
    if (mine !== open.current || settled.status === "running") return;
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

  function goTo(chat: string) {
    open.current = chat;
    setAt(chat);
    setLoadError(null);
    setMissed(null);
  }

  /** Adds a turn to the open chat, or replaces it there. */
  const putTurn = (turn: AgentTurn) =>
    setTurns((xs) => (xs.some((t) => t.turn_id === turn.turn_id) ? xs.map((t) => (t.turn_id === turn.turn_id ? turn : t)) : [...xs, turn]));

  async function sendFormatted(formatted: string): Promise<boolean> {
    if (asking !== null || !canAsk) return false;
    const mine: AskInFlight = { at: open.current, question: formatted, abort: new AbortController(), status: null, reads: [], text: "", error: null };
    const change = (fn: (f: AskInFlight) => Partial<AskInFlight>) =>
      setFlights((fs) => fs.map((f) => (f.abort === mine.abort ? { ...f, ...fn(f) } : f)));
    setPinned(page);
    setMissed(null);
    setFlights((fs) => [...fs.filter((f) => f.at !== mine.at), mine]);
    const reqBody = {
      question: formatted,
      context: page.context,
      thread_id: isNewChat(mine.at) ? undefined : mine.at,
      ...(skillId ? { skill: skillId } : {}),
      ...(maxTurns > 1 ? { max_turns: maxTurns } : {}),
      ...(thinkingLevel ? { thinking_level: thinkingLevel } : {}),
    };
    try {
      const postIsMocked = "mock" in api.postAgentTurn;
      const turn = !postIsMocked && typeof api.streamAgentTurn === "function"
        ? await api.streamAgentTurn(reqBody, {
            onStatus: (ev) => change((f) => ({ jobId: ev.turn_id ?? f.jobId, status: ev.label || f.status })),
            onRead: (read) => change((f) => ({ reads: [...f.reads, read] })),
            onDelta: (chunk) => change((f) => ({ text: f.text + chunk })),
          }, mine.abort.signal)
        : await api.postAgentTurn(reqBody);
      answered.current.push(turn);
      setFlights((fs) => fs.filter((f) => f.abort !== mine.abort));
      if (open.current !== mine.at) return false;
      putTurn(turn);
      setThreadId(turn.thread_id);
      open.current = turn.thread_id;
      setAt(turn.thread_id);
      return true;
    } catch (e) {
      const stopped = mine.abort.signal.aborted;
      const text = stopped ? "You stopped this answer." : askErrorText(e);
      const technical = (e as { technical?: unknown }).technical;
      change(() => ({ error: { text, stopped, ...(typeof technical === "string" && !stopped ? { technical } : {}) } }));
      if (open.current !== mine.at && !stopped) setMissed(`“${formatted}” was not answered: ${text}`);
      return false;
    } finally {
      void queryClient.invalidateQueries({ queryKey: queryKeys.agentLists }); // also when the person moved on: the chat is in the list
    }
  }

  /** Stops the open chat's question in flight, or the job of its running turn. */
  async function stop() {
    const jobId = asking !== null ? flight?.jobId : pendingId;
    if (asking !== null) flight?.abort.abort();
    if (!jobId) return;
    const mine = open.current;
    try {
      const stopped = await api.stopAgentTurn(jobId);
      setFlights((fs) => fs.filter((f) => f.jobId !== jobId)); // the stored turn says it was stopped
      if (mine !== open.current) return;
      putTurn(stopped);
      setThreadId(stopped.thread_id);
      open.current = stopped.thread_id;
      setAt(stopped.thread_id);
    } catch (e) {
      if (mine === open.current) setLoadError(askErrorText(e));
    } finally {
      void queryClient.invalidateQueries({ queryKey: queryKeys.agentLists });
    }
  }

  /** The question as it was sent, once more. */
  const retry = (question: string) => sendFormatted(question);

  const newChat = () => startAt(`new:${++news.current}`);
  /** Back to a new chat whose first question has no answer yet: its `at` in `unanswered`. */
  const openUnanswered = (chat: string) => startAt(chat);

  function startAt(chat: string) {
    goTo(chat);
    setTurns([]);
    setThreadId(undefined);
    setPinned(null);
    setView("chat");
    setFocusTick((n) => n + 1);
  }

  async function openThread(id: string) {
    const from = threadId ?? open.current;
    goTo(id);
    try {
      const loaded = await api.getTurnThread(id);
      if (open.current !== id) return;
      const late = answered.current.filter((t) => t.thread_id === id && !loaded.some((l) => l.turn_id === t.turn_id));
      setTurns([...loaded, ...late]);
      setThreadId(id);
      setPinned(page);
      setView("chat");
      setFocusTick((n) => n + 1);
    } catch (e) {
      if (open.current !== id) return;
      goTo(from); // the chat that was open still is
      setLoadError(askErrorText(e));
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
    view, setView, page, threadId, turns, asking, working: asking !== null || pendingId !== undefined, streamStatus: flight?.status ?? null,
    streamReads: flight?.reads ?? NO_READS, streamText: flight?.text ?? "", error, loadError, missed,
    unanswered: flights.filter((f) => isNewChat(f.at)), at, canAsk, draft, setDraft, focusTick,
    skillId, setSkillId, maxTurns, setMaxTurns, thinkingLevel, setThinkingLevel, outputFormat, setOutputFormat,
    show, putTurn, newChat, openUnanswered, openThread, about, askNow,
    adoptPage: () => setPinned(turns.length > 0 ? here : null),
    ask: send, retry, stop,
  };
}
