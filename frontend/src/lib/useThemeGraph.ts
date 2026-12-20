import { useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";

/** The graph of one taxonomy version; shared by the graph page, the theme stepper and Theme Lab's list pane, so one cache entry serves all. */
export function useThemeGraph(taxonomyId: string, version: number) {
  const path = { taxonomy_id: taxonomyId, version };
  return useQuery({
    queryKey: ["theme-graph", taxonomyId, version],
    enabled: Boolean(taxonomyId),
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-graph/{taxonomy_id}/{version}", { params: { path } })),
    retry: false,
  });
}
