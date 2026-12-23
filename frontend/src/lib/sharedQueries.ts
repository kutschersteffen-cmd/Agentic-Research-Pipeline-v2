import { queryOptions } from "@tanstack/react-query";
import { api } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import { listAllRuns } from "./poll";
import { queryKeys } from "./queryClient";

// Reads that several screens share. `staleTime: Infinity`: a mount never fetches what is cached; a route change, a
// decision (`arp:decided`), the beat (runs) and an invalidation after a write are what refresh them (spec frontend-polling).
export const runListQuery = queryOptions({ queryKey: queryKeys.allRuns, queryFn: listAllRuns, staleTime: Infinity });
// The items carry every payload (about 2 MB on the demo pack): a route change only marks them stale, the screen that lists them reads them
// when it mounts. The rail's Inbox count reads the summary instead, which is counted in SQL.
export const reviewItemsQuery = queryOptions({
  queryKey: queryKeys.reviewItems,
  queryFn: () => api.listReviewItems().then((r) => r.items),
  staleTime: Infinity,
});
export const reviewSummaryQuery = queryOptions({ queryKey: queryKeys.reviewSummary, queryFn: () => api.getReviewItemsSummary(), staleTime: Infinity });
export const pendingActionsQuery = queryOptions({
  queryKey: ["semantic", "actions", "PENDING_APPROVAL"],
  queryFn: () => api.listOntologyActions("PENDING_APPROVAL").catch(() => []),
  staleTime: 15_000,
});
/** The indices and portfolios a project or an extraction can take companies from, each with its number of companies. */
export const companyListsQuery = queryOptions({ queryKey: ["argus", "company-lists"], queryFn: async () => unwrap(await typedApi.GET("/api/argus/company-lists")), staleTime: 300_000 });
