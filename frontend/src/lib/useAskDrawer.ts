import { createContext, useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { AgentTurn } from "../types";
import { askContext, pageTitle, type AskPage } from "./askContext";
import { askErrorText } from "./askError";
import { modalOpen, plainKey } from "./keys";
import { dropOverlay, pushOverlay, topOverlay } from "./overlays";
import { queryKeys } from "./queryClient";

export type AskDrawerState = ReturnType<typeof useAskDrawer>;

/** What a page needs from the drawer: to open it. Pages rendered without the app shell get a no-op. */
export const AskDrawerContext = createContext<{ show: () => void; asking: boolean }>({ show: () => undefined, asking: false });

/** The Ask ARP drawer's chat (spec app-a1b-layout, slice 2), kept in the app shell so it survives the drawer closing and
 * page changes: its context, its thread, its answers, and the open/closed state with the focus to return to. */
export function useAskDrawer(canAsk: boolean, hash: string) {
  const queryClient = useQueryClient();
  const hashNow = useRef(hash);
  hashNow.current = hash;
  const here = (): AskPage => askContext(hashNow.current, pageTitle()); // the page open now, as `#/<route>`
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<"chat" | "chats">("chat");
  const [page, setPage] = useState<AskPage>(here);
  const [turns, setTurns] = useState<AgentTurn[]>([]);
  const [threadId, setThreadId] = useState<string>();
  const [asking, setAsking] = useState<string | null>(null);
  const [error, setError] = useState<{ question: string; text: string } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const returnTo = useRef<HTMLElement | null>(null);
  const chat = useRef(0); // bumped when the chat is replaced, so an answer to the old one is dropped

  function show() {
    if (open) {
      setView("chat");
      composer.current?.focus();
      return;
    }
    returnTo.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (turns.length === 0) setPage(here());
    setView("chat");
    setOpen(true);
  }

  const close = useCallback(() => {
    setOpen(false);
    if (returnTo.current?.isConnected) returnTo.current.focus();
    returnTo.current = null;
  }, []);

  // `/` opens the drawer, or focuses its composer when it is open.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "/" || !plainKey(e)) return;
      e.preventDefault();
      show();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  // Esc closes the drawer only when it is the overlay opened last (the wait chart may sit above it).
  useEffect(() => {
    if (!open) return;
    pushOverlay("ask");
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || topOverlay() !== "ask" || modalOpen()) return;
      e.preventDefault(); // one Esc closes one panel
      close();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      dropOverlay("ask");
    };
  }, [open, close]);

  async function send(question: string, target: AskPage, thread: string | undefined): Promise<boolean> {
    const q = question.trim();
    if (!q || asking !== null || !canAsk) return false;
    const mine = chat.current;
    setAsking(q);
    setError(null);
    try {
      const turn = await api.postAgentTurn({ question: q, context: target.context, thread_id: thread });
      if (mine !== chat.current) return false;
      setTurns((xs) => [...xs, turn]);
      setThreadId(turn.thread_id);
      void queryClient.invalidateQueries({ queryKey: queryKeys.turnThreads });
      return true;
    } catch (e) {
      if (mine === chat.current) setError({ question: q, text: askErrorText(e) });
      return false;
    } finally {
      if (mine === chat.current) setAsking(null);
    }
  }

  function newChat() {
    chat.current += 1;
    setTurns([]);
    setThreadId(undefined);
    setError(null);
    setAsking(null);
    setPage(here());
    setView("chat");
  }

  async function openThread(id: string) {
    const mine = ++chat.current;
    setLoadError(null);
    try {
      const loaded = await api.getTurnThread(id);
      if (mine !== chat.current) return;
      setTurns(loaded);
      setThreadId(id);
      setError(null);
      setAsking(null);
      setView("chat");
    } catch (e) {
      setLoadError(askErrorText(e));
    }
  }

  /** The command palette's ask: into the open chat, else as the first question of a new chat about this page. */
  function askNow(question: string) {
    const continuing = turns.length > 0;
    const target = continuing ? page : here();
    show();
    setPage(target);
    void send(question, target, continuing ? threadId : undefined);
  }

  return {
    open, view, setView, page, turns, asking, error, loadError, composer, canAsk,
    show, close, newChat, openThread, askNow,
    adoptPage: () => setPage(here()),
    ask: (question: string) => send(question, page, threadId),
  };
}
