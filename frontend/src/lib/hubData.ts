import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { runListQuery } from "./sharedQueries";

// The two live counts the start page, the top bar and the landing page read.

/** The shared run list (`queryKeys.allRuns`); `useRunBeat` in AppEntry refreshes it. Null until the first answer: a count
 * nobody received is unknown, never zero. A failed fetch sets `error` and leaves the last answer in `runs`. */
export function useRuns() {
  const list = useQuery(runListQuery);
  return { runs: list.data ?? null, error: list.error ? list.error.message : null, retry: () => list.refetch() };
}

/** `GET /api/waiting`'s total, loaded once; null until it answers or when it fails. */
export function useWaitingTotal() {
  const [total, setTotal] = useState<number | null>(null);
  useEffect(() => {
    api.getWaiting().then((w) => setTotal(w.total), () => setTotal(null));
  }, []);
  return total;
}
