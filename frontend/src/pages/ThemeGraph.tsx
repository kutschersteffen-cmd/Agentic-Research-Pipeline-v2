import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import { RdLabHead } from "../components/RdLabHead";
import { useReview } from "../components/ThemeGraphReview";
import { ThemeGraphSchema } from "../components/ThemeGraphSchema";
import { ThemeGraphPanel } from "../components/ThemeGraphPanel";
import { ThemeGraphQueue } from "../components/ThemeGraphQueue";
import { TraceColumns, TraceList } from "../components/ThemeGraphCanvas";
import { useNarrow } from "../lib/useNarrow";
import { errorDetail } from "../lib/themeLayers";
import { useMe } from "../lib/reviewer";
import { columnsOf, countsLine, queueItems, graphUrl, type Direction, type GraphEdge, type GraphEntry, type GraphNode } from "../lib/themeGraphView";

const DIRECTIONS: { id: Direction; label: string }[] = [
  { id: "up", label: "Upstream" },
  { id: "both", label: "Both" },
  { id: "down", label: "Downstream" },
];

interface Props {
  taxonomyId: string;
  version: number;
  /** The focus node; the graph's theme node when the URL names none. */
  nodeId?: string;
}

/** The graph of one taxonomy version; shared by this page and the theme stepper, so one cache entry serves both. */
export function useThemeGraph(taxonomyId: string, version: number) {
  const path = { taxonomy_id: taxonomyId, version };
  return useQuery({
    queryKey: ["theme-graph", taxonomyId, version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-graph/{taxonomy_id}/{version}", { params: { path } })),
    retry: false,
  });
}

/** True when the server answered "no graph" for this version: the graph was never started. */
export const hasNoGraph = (graph: { isError: boolean; error: unknown }) => graph.isError && errorDetail(graph.error) === "no graph";

/** The theme graph of one taxonomy version (spec theme-graph-view, slice 1): a trace up and downstream of one node. */
export function ThemeGraph({ taxonomyId, version, nodeId }: Props) {
  const graph = useThemeGraph(taxonomyId, version);
  const versions = useQuery({ queryKey: ["taxonomy-versions", taxonomyId], queryFn: () => api.listTaxonomyVersions(taxonomyId) });
  const taxonomy = versions.data?.versions.find((v) => v.version === version);
  const noGraph = hasNoGraph(graph);

  return (
    <div className="page tg-page">
      <RdLabHead title="Theme graph" purpose="What a theme is made of: activities, technologies, materials and applications, and how they feed into each other." />
      <p className="tg-crumb"><a href="#/taxonomy">Taxonomies</a> / {taxonomy?.name ?? taxonomyId} v{version}</p>
      {graph.isPending && <p className="muted" role="status">Loading the graph…</p>}
      {graph.isError && !noGraph && <p className="error-text" role="alert">The graph could not be loaded: {errorDetail(graph.error)}</p>}
      {noGraph && <NoGraph taxonomyId={taxonomyId} version={version} draft={taxonomy?.status === "draft"} />}
      {graph.data && <GraphTabs graph={graph.data} taxonomyId={taxonomyId} version={version} nodeId={nodeId} />}
    </div>
  );
}

/** The tab row with the graph body or the schema preview under it; the page and the theme stepper both show it.
 * `onPick` replaces the jump to the full graph page when a node is chosen, `readOnly` hides the review box (a ratified version). */
export function GraphTabs({ graph, taxonomyId, version, nodeId, onPick, readOnly }: { graph: GraphData } & BodyProps & { onPick?: (id: string) => void; readOnly?: boolean }) {
  const [tab, setTab] = useState<Tab>("graph");
  return (
    <>
      <TabRow tab={tab} onTab={setTab} queue={queueSize(graph)} />
      {tab === "graph" && <GraphBody nodes={graph.nodes} edges={graph.edges} taxonomyId={taxonomyId} version={version} nodeId={nodeId} onPick={onPick} readOnly={readOnly} />}
      {tab === "schema" && <ThemeGraphSchema taxonomyId={taxonomyId} version={version} />}
      {tab === "queue" && <ThemeGraphQueue graph={graph} taxonomyId={taxonomyId} version={version} readOnly={readOnly} />}
    </>
  );
}

/** Proposed nodes, edges and entries of the whole graph: what waits for a review. */
export type GraphData = { nodes: GraphNode[]; edges: GraphEdge[]; entries?: GraphEntry[] };
export const queueSize = (g: GraphData): number => queueItems(g).length;

type Tab = "graph" | "schema" | "queue";

function TabRow({ tab, onTab, queue }: { tab: Tab; onTab: (t: Tab) => void; queue: number }) {
  return (
    <div role="tablist" className="tg-tabs">
      <button type="button" role="tab" aria-selected={tab === "graph"} onClick={() => onTab("graph")}>Graph</button>
      <button type="button" role="tab" aria-selected={tab === "schema"} onClick={() => onTab("schema")}>Schema preview</button>
      <button type="button" role="tab" aria-selected={tab === "queue"} onClick={() => onTab("queue")}>Review queue · {queue}</button>
    </div>
  );
}

export function NoGraph({ taxonomyId, version, draft }: { taxonomyId: string; version: number; draft: boolean }) {
  const me = useMe();
  const client = useQueryClient();
  const start = useMutation({
    mutationFn: async () => unwrap(await typedApi.POST("/api/theme-graph/{taxonomy_id}/{version}/init", { params: { path: { taxonomy_id: taxonomyId, version } } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ["theme-graph", taxonomyId, version] }),
  });
  const canStart = draft && !!me && me.role !== "viewer";
  return (
    <section className="card">
      <p>No graph yet for this taxonomy version</p>
      {canStart && <button type="button" onClick={() => start.mutate()} disabled={start.isPending}>Start the graph</button>}
      {start.isError && <p className="error-text" role="alert">{errorDetail(start.error)}</p>}
    </section>
  );
}

interface BodyProps {
  taxonomyId: string;
  version: number;
  nodeId?: string;
}
function GraphBody({ nodes, edges, taxonomyId, version, nodeId, onPick, readOnly }: BodyProps & { nodes: GraphNode[]; edges: GraphEdge[]; onPick?: (id: string) => void; readOnly?: boolean }) {
  const [direction, setDirection] = useState<Direction>("both");
  const [depth, setDepth] = useState(2);
  const [showProposed, setShowProposed] = useState(true);
  const narrow = useNarrow();
  const me = useMe();
  const decide = useReview(taxonomyId, version);
  const live = nodes.filter((n) => n.status !== "rejected" && (showProposed || n.status === "approved"));
  const themeId = nodes.find((n) => n.kind === "Theme" && n.status !== "rejected")?.node_id;
  const asked = nodes.find((n) => n.node_id === nodeId);
  const focusId = asked && asked.status !== "rejected" ? nodeId : themeId ?? live[0]?.node_id; // a rejected node cannot be traced
  const trace = useQuery({
    queryKey: ["theme-graph-trace", taxonomyId, version, focusId, direction, depth, showProposed],
    queryFn: async () =>
      unwrap(await typedApi.GET("/api/theme-graph/{taxonomy_id}/{version}/trace", {
        params: { path: { taxonomy_id: taxonomyId, version }, query: { node: focusId!, direction, depth, include_proposed: showProposed } },
      })),
    enabled: !!focusId,
    retry: false,
  });
  const codes = useQuery({
    queryKey: ["theme-graph-codes", taxonomyId, version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-graph/{taxonomy_id}/{version}/codes", { params: { path: { taxonomy_id: taxonomyId, version } } })),
    retry: false,
  });
  const pick = onPick ?? ((id: string) => { window.location.hash = graphUrl(taxonomyId, version, id); });
  const names = new Map(nodes.map((n) => [n.node_id, n.name]));
  const focus = nodes.find((n) => n.node_id === focusId);
  const links = edges.filter((e) => (e.from_node_id === focusId || e.to_node_id === focusId) && (e.status === "approved" || (showProposed && e.status === "proposed")));
  const columns = trace.data ? columnsOf(trace.data, direction, depth) : [];

  return (
    <>
      <div className="tg-toolbar">
        <NodeSearch nodes={live} onPick={pick} />
        <div role="group" aria-label="Trace direction" className="tg-seg">
          {DIRECTIONS.map((d) => <button key={d.id} type="button" aria-pressed={direction === d.id} onClick={() => setDirection(d.id)}>{d.label}</button>)}
        </div>
        <label className="tg-depth">Depth
          <select value={depth} onChange={(e) => setDepth(Number(e.target.value))}>{[1, 2, 3].map((d) => <option key={d} value={d}>{d}</option>)}</select>
        </label>
        <div role="group" aria-label="Status" className="tg-seg">
          <button type="button" aria-pressed={showProposed} onClick={() => setShowProposed(true)}>Approved + proposed</button>
          <button type="button" aria-pressed={!showProposed} onClick={() => setShowProposed(false)}>Approved only</button>
        </div>
        <span className="tg-counts">{countsLine(nodes, edges, showProposed)}</span>
      </div>
      {trace.isError && <p className="error-text" role="alert">The trace could not be loaded: {errorDetail(trace.error)}</p>}
      {focus && trace.data && (
        <div className="tg-body">
          <section className="tg-stage" aria-label={`Trace of ${focus.name}`}>
            {narrow
              ? <TraceList columns={columns} focusId={focus.node_id} onPick={pick} />
              : <TraceColumns columns={columns} edges={trace.data.edges} focusId={focus.node_id} onPick={pick} />}
          </section>
          <ThemeGraphPanel node={focus} distance={trace.data.nodes.find((n) => n.node_id === focus.node_id)?.distance ?? null} edges={links} names={names} codes={codes.data?.filter((c) => c.node_id === focus.node_id)} onReview={me?.role === "approver" && !readOnly ? decide : undefined} />
        </div>
      )}
    </>
  );
}

function NodeSearch({ nodes, onPick }: { nodes: GraphNode[]; onPick: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const hits = q ? nodes.filter((n) => n.name.toLowerCase().includes(q)).slice(0, 8) : [];
  return (
    <div className="tg-search">
      <input type="search" aria-label="Find a node" placeholder="Find a node" value={query} onChange={(e) => setQuery(e.target.value)} />
      {hits.length > 0 && (
        <ul role="listbox" aria-label="Matching nodes">
          {hits.map((n) => (
            <li key={n.node_id} role="option" aria-selected={false}>
              <button type="button" onClick={() => { setQuery(""); onPick(n.node_id); }}>{n.name}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
