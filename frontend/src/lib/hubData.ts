import { useQuery } from "@tanstack/react-query";
import { runListQuery } from "./sharedQueries";
import { apiMessage } from "./apiError";

// The live run list the start page, the top bar and the landing page read.

/** The shared run list (`queryKeys.allRuns`); `useRunBeat` in AppEntry refreshes it. Null until the first answer: a count
 * nobody received is unknown, never zero. A failed fetch sets `error` and leaves the last answer in `runs`. */
export function useRuns() {
  const list = useQuery(runListQuery);
  return { runs: list.data ?? null, error: list.error ? apiMessage(list.error) : null, retry: () => list.refetch() };
}
