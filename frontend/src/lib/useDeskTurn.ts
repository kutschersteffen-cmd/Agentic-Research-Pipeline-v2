import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { DeskStage } from "../types";

const RETRY_MS = 2000;

/** A chat with its last turn. While the turn runs, its stages follow the event stream; once the stream closes the turn is
 * read again, and if it still runs (an idle proxy closed the stream) the stream is followed again. */
export function useDeskTurn(chatId: string) {
  const chat = useQuery({ queryKey: ["desk-chat", chatId], queryFn: () => api.getDeskChat(chatId), retry: false });
  const turnId = chat.data?.turns.at(-1)?.id;
  const turn = useQuery({ queryKey: ["desk-turn", turnId], queryFn: () => api.getDeskTurn(turnId!), enabled: turnId !== undefined, retry: false });
  const [live, setLive] = useState<{ turnId: number; stages: DeskStage[] } | null>(null);
  const running = turn.data?.status === "running";
  const { refetch, dataUpdatedAt } = turn;
  useEffect(() => {
    if (!running || turnId === undefined) return;
    const stop = new AbortController();
    let again: number | undefined;
    const read = (ended: string | null) => {
      if (!stop.signal.aborted) again = window.setTimeout(() => void refetch(), ended ? 0 : RETRY_MS);
    };
    const stages = new Map<string, DeskStage>();
    api.deskTurnEvents(turnId, (s) => { stages.set(s.name, s); setLive({ turnId, stages: [...stages.values()] }); }, stop.signal).then(read, () => read(null));
    return () => { stop.abort(); window.clearTimeout(again); };
  }, [running, turnId, refetch, dataUpdatedAt]);
  return {
    chat: chat.data, turn: turn.data, stages: live?.turnId === turnId && live ? live.stages : turn.data?.stages ?? [],
    error: (chat.error ?? turn.error) as Error | null,
  };
}
