import { useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";

/** The graph of one taxonomy version. The server answers a version that never had a graph with 200 and empty lists; the pages that tell
 * "no graph yet" from a graph read that as the `no graph` error they got when the server answered 404. */
export async function readThemeGraph(taxonomyId: string, version: number) {
  const graph = unwrap(await typedApi.GET("/api/theme-graph/{taxonomy_id}/{version}", { params: { path: { taxonomy_id: taxonomyId, version } } }));
  if (graph.nodes.length === 0 && graph.edges.length === 0 && graph.entries.length === 0) throw new Error("404: no graph");
  return graph;
}

/** The graph of one taxonomy version; shared by the graph page, the theme stepper and Theme Lab's list pane, so one cache entry serves all.
 * `submission` names the submit an approver looks at: a graph that was submitted again is read again. */
export function useThemeGraph(taxonomyId: string, version: number, submission?: string | null) {
  return useQuery({
    queryKey: ["theme-graph", taxonomyId, version, ...(submission ? [submission] : [])],
    placeholderData: (before, query) => (query?.queryKey[1] === taxonomyId && query.queryKey[2] === version ? before : undefined),
    enabled: Boolean(taxonomyId),
    queryFn: () => readThemeGraph(taxonomyId, version),
    retry: false,
  });
}
