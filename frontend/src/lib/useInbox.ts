import { useQuery } from "@tanstack/react-query";
import { inboxQuery } from "./inbox";
import { reviewSummaryQuery } from "./sharedQueries";

/** The rail's Inbox count: the tasks the person sees under `For you`. */
export function useInboxCount() {
  const inbox = useQuery(inboxQuery);
  // `?.` twice: the rail is on every page, and an answer without a list must not take the app down with it.
  return { count: inbox.data?.you?.length ?? 0, loaded: !!inbox.data, failed: inbox.isError };
}

/** Argus Review's own number: every open value, not one task per run as in the Inbox. Read only where Argus shows it. */
export function useOpenValues(enabled: boolean): number {
  const { data, isError } = useQuery({ ...reviewSummaryQuery, enabled });
  if (isError || !data?.by_kind) return 0;
  return (data.by_kind.value ?? 0) + (data.by_kind.conflict ?? 0) - (data.values_waiting ?? 0); // what the viewer decided waits for somebody else
}

/** The one Needs you number for every screen that is not the rail (Landing): the Inbox's own count, the rail badge's.
 * `null` until it answered, or when it failed: no count rather than a wrong one. */
export function useNeedsYouCount(): number | null {
  const { count, loaded, failed } = useInboxCount();
  return loaded && !failed ? count : null;
}
