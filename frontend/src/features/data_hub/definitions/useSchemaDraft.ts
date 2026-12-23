import { queryOptions, useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";

/** The caller's drafts that are not saved yet, read again while one is being written. */
export const schemaDraftsQuery = queryOptions({
  queryKey: ["schema-drafts"], queryFn: () => api.listSchemaDrafts(), retry: false,
  refetchInterval: (q) => (q.state.data?.drafts.some((d) => d.status === "running") ? 3000 : false),
});

/** One draft, polled while it is drafting (the same query the dialog and the draft pane share). */
export function useSchemaDraft(draftId: string | null) {
  return useQuery({
    queryKey: ["schema-draft", draftId],
    queryFn: () => api.getSchemaDraft(draftId!),
    enabled: !!draftId,
    retry: false,
    refetchInterval: (q) => (q.state.data?.status === "running" ? 1500 : false),
  });
}
