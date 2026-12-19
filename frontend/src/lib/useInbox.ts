import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { inboxRows } from "./inbox";
import { useRuns } from "./hubData";
import { ratingListQuery, reviewItemsQuery } from "./sharedQueries";

/** The Inbox rows, from review items, draft ratings and pending ontology action proposals. */
export function useInboxRows() {
  const items = useQuery(reviewItemsQuery);
  const ratings = useQuery(ratingListQuery);
  const actions = useQuery({
    queryKey: ["semantic", "actions", "PENDING_APPROVAL"],
    queryFn: () => api.listOntologyActions("PENDING_APPROVAL").catch(() => []),
    staleTime: 15_000,
  });
  const { runs } = useRuns();
  const rows = useMemo(
    () => inboxRows(
      items.data ?? [],
      Array.isArray(ratings.data) ? ratings.data : [],
      runs ?? [],
      Array.isArray(actions.data) ? actions.data : [],
    ),
    [items.data, ratings.data, runs, actions.data],
  );
  return { rows, items: items.data ?? [], loaded: !items.isPending && !ratings.isPending, failed: items.isError || ratings.isError };
}
