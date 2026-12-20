import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { reviewApi, reviewKey } from "../features/stewardiq/review/review";
import { inboxRows } from "./inbox";
import { useRuns } from "./hubData";
import { ratingListQuery, reviewItemsQuery } from "./sharedQueries";

/** The Inbox rows, from its queries: the review items, the ratings, the runs and StewardIQ's review queue. `loaded`: all answered. */
export function useInboxRows() {
  const items = useQuery(reviewItemsQuery);
  const ratings = useQuery(ratingListQuery);
  const actions = useQuery({
    queryKey: ["semantic", "actions", "PENDING_APPROVAL"],
    queryFn: () => api.listOntologyActions("PENDING_APPROVAL").catch(() => []),
    staleTime: 15_000,
  });
  const queue = useQuery({ queryKey: reviewKey, queryFn: reviewApi.queue });
  const { runs } = useRuns();
  const second = queue.data?.items?.length ?? 0;
  const rows = useMemo(() => inboxRows(items.data ?? [], Array.isArray(ratings.data) ? ratings.data : [], runs ?? [], Array.isArray(actions.data) ? actions.data : [], second), [items.data, ratings.data, runs, second, actions.data]);
  return { rows, loaded: !items.isPending && !ratings.isPending && !queue.isPending, failed: items.isError || ratings.isError };
}

/** How many things need the person, as one number for every screen: the rows the Inbox shows (the rail badge counts the same).
 * `null` until all of them answered, or when they failed: no count rather than a wrong one. */
export function useNeedsYouCount(): number | null {
  const { rows, loaded, failed } = useInboxRows();
  return loaded && !failed ? rows.length : null;
}
