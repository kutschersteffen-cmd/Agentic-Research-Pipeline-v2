import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { inboxRows } from "./inbox";
import { useRuns } from "./hubData";
import { ratingListQuery, reviewItemsQuery } from "./sharedQueries";

/** The Inbox rows, from its two queries: the review items and the ratings (the runs only date them). `loaded`: both answered. */
export function useInboxRows() {
  const items = useQuery(reviewItemsQuery);
  const ratings = useQuery(ratingListQuery);
  const { runs } = useRuns();
  const rows = useMemo(() => inboxRows(items.data ?? [], Array.isArray(ratings.data) ? ratings.data : [], runs ?? []), [items.data, ratings.data, runs]);
  return { rows, items: items.data ?? [], retry: () => { void items.refetch(); void ratings.refetch(); },
    missing: [items.isError && "Review items", ratings.isError && "Ratings"].filter(Boolean).join(", "),
    loaded: items.isSuccess && ratings.isSuccess, failed: items.isError || ratings.isError };
}
