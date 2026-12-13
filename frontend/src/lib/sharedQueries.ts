import { queryOptions } from "@tanstack/react-query";
import { api } from "../api/client";
import { listAllRuns } from "./poll";
import { queryKeys } from "./queryClient";

// Reads that several screens share. `staleTime: Infinity`: a mount never fetches what is cached; a route change, a
// decision (`arp:decided`), the beat (runs) and an invalidation after a write are what refresh them (spec frontend-polling).
export const runListQuery = queryOptions({ queryKey: queryKeys.allRuns, queryFn: listAllRuns, staleTime: Infinity });
export const waitingQuery = queryOptions({ queryKey: queryKeys.waiting, queryFn: () => api.getWaiting(), staleTime: Infinity });
export const reviewItemsQuery = queryOptions({
  queryKey: queryKeys.reviewItems,
  queryFn: () => api.listReviewItems().then((r) => r.items),
  staleTime: Infinity,
});
export const simulatedSchemaQuery = queryOptions({ queryKey: queryKeys.simulatedSchema, queryFn: () => api.getSimulatedSchema(), staleTime: Infinity });
