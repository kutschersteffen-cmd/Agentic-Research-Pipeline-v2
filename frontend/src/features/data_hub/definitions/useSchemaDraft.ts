import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";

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
