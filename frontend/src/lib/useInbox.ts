import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { reviewApi, reviewKey } from "../features/stewardiq/review/review";
import { inboxCount, inboxRows } from "./inbox";
import { useRuns } from "./hubData";
import { ratingListQuery, reviewItemsQuery, reviewSummaryQuery } from "./sharedQueries";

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

/** The rail's Inbox count: what `useInboxRows` would list, counted from the review summary so no item payload is downloaded. */
export function useInboxCount() {
  const summary = useQuery(reviewSummaryQuery);
  const ratings = useQuery(ratingListQuery);
  const actions = useQuery({
    queryKey: ["semantic", "actions", "PENDING_APPROVAL"],
    queryFn: () => api.listOntologyActions("PENDING_APPROVAL").catch(() => []),
    staleTime: 15_000,
  });
  const queue = useQuery({ queryKey: reviewKey, queryFn: reviewApi.queue });
  const { runs } = useRuns();
  const second = queue.data?.items?.length ?? 0;
  const count = useMemo(
    () => (summary.data?.by_kind ? inboxCount(summary.data, Array.isArray(ratings.data) ? ratings.data : [], runs ?? [], Array.isArray(actions.data) ? actions.data : [], second) : 0),
    [summary.data, ratings.data, runs, second, actions.data],
  );
  return { count, failed: summary.isError || ratings.isError };
}
