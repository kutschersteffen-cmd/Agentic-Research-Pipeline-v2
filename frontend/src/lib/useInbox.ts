import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { reviewApi, reviewKey } from "../features/stewardiq/review/review";
import { inboxCountByKind, inboxRows, type InboxKind } from "./inbox";
import { useRuns } from "./hubData";
import { useMe } from "./reviewer";
import { pendingActionsQuery, reviewItemsQuery, reviewSummaryQuery } from "./sharedQueries";

/** The Inbox rows, from its queries: the review items, the runs and StewardIQ's review queue. `loaded`: all answered. */
export function useInboxRows() {
  const items = useQuery(reviewItemsQuery);
  const actions = useQuery(pendingActionsQuery);
  const queue = useQuery({ queryKey: reviewKey, queryFn: reviewApi.queue });
  const { runs } = useRuns();
  const approvesOwn = useMe()?.approves_own;
  const second = queue.data?.items?.length ?? 0;
  const rows = useMemo(() => inboxRows(items.data ?? [], runs ?? [], Array.isArray(actions.data) ? actions.data : [], second, undefined, approvesOwn), [items.data, runs, second, actions.data, approvesOwn]);
  return { rows, loaded: !items.isPending && !queue.isPending, failed: items.isError };
}

const NO_KINDS: Record<InboxKind, number> = { Fields: 0, Classification: 0, Document: 0, Action: 0, Runs: 0, Stewardship: 0 };

/** The rail's Inbox count and its split by kind: what `useInboxRows` would list, counted from the review summary so no item payload is downloaded. */
export function useInboxCount() {
  const summary = useQuery(reviewSummaryQuery);
  const actions = useQuery(pendingActionsQuery);
  const queue = useQuery({ queryKey: reviewKey, queryFn: reviewApi.queue });
  const { runs } = useRuns();
  const second = queue.data?.items?.length ?? 0;
  const byKind = useMemo(
    () => (summary.data?.by_kind ? inboxCountByKind(summary.data, runs ?? [], Array.isArray(actions.data) ? actions.data : [], second) : NO_KINDS),
    [summary.data, runs, second, actions.data],
  );
  const count = useMemo(() => Object.values(byKind).reduce((n, c) => n + c, 0), [byKind]);
  // Argus Review lists every open value, not one row per run as the Inbox does.
  const openValues = (summary.data?.by_kind?.value ?? 0) + (summary.data?.by_kind?.conflict ?? 0) - (summary.data?.values_waiting ?? 0); // what the viewer decided waits for somebody else
  return { count, byKind, openValues, loaded: !summary.isPending && !queue.isPending, failed: summary.isError };
}

/** The one Needs you number for every screen that is not the rail (Landing, Agent): the Inbox's own count, the rail badge's.
 * `null` until all of it answered, or when it failed: no count rather than a wrong one. */
export function useNeedsYouCount(): number | null {
  const { count, loaded, failed } = useInboxCount();
  return loaded && !failed ? count : null;
}
