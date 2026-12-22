import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { reviewApi, reviewKey } from "../features/stewardiq/review/review";
import { inboxCountByKind, inboxRows, type InboxKind } from "./inbox";
import { useRuns } from "./hubData";
import { pendingActionsQuery, ratingListQuery, reviewItemsQuery, reviewSummaryQuery } from "./sharedQueries";

/** The Inbox rows, from its queries: the review items, the ratings, the runs and StewardIQ's review queue. `loaded`: all answered. */
export function useInboxRows() {
  const items = useQuery(reviewItemsQuery);
  const ratings = useQuery(ratingListQuery);
  const actions = useQuery(pendingActionsQuery);
  const queue = useQuery({ queryKey: reviewKey, queryFn: reviewApi.queue });
  const { runs } = useRuns();
  const second = queue.data?.items?.length ?? 0;
  const rows = useMemo(() => inboxRows(items.data ?? [], Array.isArray(ratings.data) ? ratings.data : [], runs ?? [], Array.isArray(actions.data) ? actions.data : [], second), [items.data, ratings.data, runs, second, actions.data]);
  return { rows, loaded: !items.isPending && !ratings.isPending && !queue.isPending, failed: items.isError || ratings.isError };
}

const NO_KINDS: Record<InboxKind, number> = { Fields: 0, Classification: 0, Document: 0, Rating: 0, Action: 0, Runs: 0, Stewardship: 0 };

/** The rail's Inbox count and its split by kind: what `useInboxRows` would list, counted from the review summary so no item payload is downloaded. */
export function useInboxCount() {
  const summary = useQuery(reviewSummaryQuery);
  const ratings = useQuery(ratingListQuery);
  const actions = useQuery(pendingActionsQuery);
  const queue = useQuery({ queryKey: reviewKey, queryFn: reviewApi.queue });
  const { runs } = useRuns();
  const second = queue.data?.items?.length ?? 0;
  const byKind = useMemo(
    () => (summary.data?.by_kind ? inboxCountByKind(summary.data, Array.isArray(ratings.data) ? ratings.data : [], runs ?? [], Array.isArray(actions.data) ? actions.data : [], second) : NO_KINDS),
    [summary.data, ratings.data, runs, second, actions.data],
  );
  const count = useMemo(() => Object.values(byKind).reduce((n, c) => n + c, 0), [byKind]);
  // Argus Review lists every open value, not one row per run as the Inbox does.
  const openValues = (summary.data?.by_kind?.value ?? 0) + (summary.data?.by_kind?.conflict ?? 0);
  return { count, byKind, openValues, loaded: !summary.isPending && !ratings.isPending && !queue.isPending, failed: summary.isError || ratings.isError };
}

/** The one Needs you number for every screen that is not the rail (Landing, Agent): the Inbox's own count, the rail badge's.
 * `null` until all of it answered, or when it failed: no count rather than a wrong one. */
export function useNeedsYouCount(): number | null {
  const { count, loaded, failed } = useInboxCount();
  return loaded && !failed ? count : null;
}
