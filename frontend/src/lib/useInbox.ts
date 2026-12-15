import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { reviewApi, reviewKey } from "../features/stewardiq/review/review";
import { inboxRows } from "./inbox";
import { useRuns } from "./hubData";
import { ratingListQuery, reviewItemsQuery } from "./sharedQueries";

/** The Inbox rows, from its queries: the review items, the ratings, the runs and StewardIQ's review queue. `loaded`: all answered. */
export function useInboxRows() {
  const items = useQuery(reviewItemsQuery);
  const ratings = useQuery(ratingListQuery);
  const queue = useQuery({ queryKey: reviewKey, queryFn: reviewApi.queue });
  const { runs } = useRuns();
  const second = queue.data?.items?.length ?? 0;
  const rows = useMemo(() => inboxRows(items.data ?? [], Array.isArray(ratings.data) ? ratings.data : [], runs ?? [], second), [items.data, ratings.data, runs, second]);
  return { rows, loaded: !items.isPending && !ratings.isPending && !queue.isPending, failed: items.isError || ratings.isError };
}
