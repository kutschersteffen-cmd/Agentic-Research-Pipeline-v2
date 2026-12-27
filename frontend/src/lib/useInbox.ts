import { useQuery } from "@tanstack/react-query";
import { useRuns } from "./hubData";
import { inboxQuery } from "./inbox";
import type { WorkspaceId } from "./processes";
import { workspaceState, type WorkspaceState } from "./runningNow";
import { reviewSummaryQuery } from "./sharedQueries";

/** The rail's Inbox count: the tasks the person sees under `For you`. */
export function useInboxCount() {
  const inbox = useQuery(inboxQuery);
  // `?.` twice: the rail is on every page, and an answer without a list must not take the app down with it.
  return { count: inbox.data?.you?.length ?? 0, loaded: !!inbox.data, failed: inbox.isError };
}

/** What waits and runs in a workspace or on one of its pages. A list nobody received counts as empty: no colour rather than a guess. */
export function useWorkspaceStates(): (id: WorkspaceId, page?: string) => WorkspaceState {
  const tasks = useQuery(inboxQuery).data?.you ?? [];
  const runs = useRuns().runs ?? [];
  return (id, page) => workspaceState(id, tasks, runs, page);
}

/** Argus Review's own number: every open value, not one task per run as in the Inbox. Read only where Argus shows it. */
export function useOpenValues(enabled: boolean): number {
  const { data, isError } = useQuery({ ...reviewSummaryQuery, enabled });
  if (isError || !data?.by_kind) return 0;
  return (data.by_kind.value ?? 0) + (data.by_kind.conflict ?? 0) - (data.values_waiting ?? 0); // what the viewer decided waits for somebody else
}

/** The open review items of one run, the same items its Review page lists. `null` until they are counted, or when that failed.
 * Not the run's own `review_count`: that one keeps every item the run ever sent to review. */
export function useOpenInRun(): (runId: string) => number | null {
  const { data } = useQuery(reviewSummaryQuery);
  return (runId) => (data?.by_run ? data.by_run[runId] ?? 0 : null);
}

/** The one Needs you number for every screen that is not the rail (Landing): the Inbox's own count, the rail badge's.
 * `null` until it answered, or when it failed: no count rather than a wrong one. */
export function useNeedsYouCount(): number | null {
  const { count, loaded, failed } = useInboxCount();
  return loaded && !failed ? count : null;
}
