import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { queryKeys } from "./queryClient";
import { useMe } from "./reviewer";
import { waitsForSecond } from "./reviewRows";

/** How many values of a run wait for the signed-in person, as the run's Review page lists them (what waits for a second person
 * is not counted). undefined: no run, or not known yet. */
export function useOpenValues(runId: string | null): number | undefined {
  const me = useMe();
  return useQuery({
    queryKey: [...queryKeys.reviewItems, "argus", runId],
    queryFn: () => api.listReviewItems(runId!).then((r) => r.items),
    enabled: !!runId,
  }).data?.filter((i) => !waitsForSecond(i, me)).length;
}
