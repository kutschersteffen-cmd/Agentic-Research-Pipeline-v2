import { useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../api/typedClient";
import { TraceColumns, TraceList } from "../../components/ThemeGraphCanvas";
import { NodeSearch } from "../../components/ThemeGraphSearch";
import { columnsOf, countsLine, type Direction, type GraphEdge, type GraphNode } from "../../lib/themeGraphView";
import { useNarrow } from "../../lib/useNarrow";
import type { ThemeRef } from "./address";
import { edgeWords, wholeColumns } from "./graphLayout";
import { Failure } from "./parts";

type View = "whole" | Direction;
const VIEWS: [View, string][] = [["whole", "Whole graph"], ["up", "Upstream"], ["both", "Both"], ["down", "Downstream"]];

/** The theme graph with the cards of the graph page: whole, from materials to uses, or what is upstream and downstream of the chosen box. */
export function GraphDrawing({ of, nodes, edges, picked, onPick }: { of: ThemeRef; nodes: GraphNode[]; edges: GraphEdge[]; picked?: string; onPick: (node: GraphNode) => void }) {
  const [view, setView] = useState<View>("whole");
  const [depth, setDepth] = useState(2);
  const [showProposed, setShowProposed] = useState(true);
  const narrow = useNarrow();
  // The chosen box stays the focus when its panel is closed; before any choice it is the theme's first activity.
  const [chosen, setChosen] = useState(picked);
  if (picked && picked !== chosen) setChosen(picked);
  const boxes = nodes.filter((n) => n.kind !== "Theme");
  const links = edges.filter((e) => [e.from_node_id, e.to_node_id].every((id) => boxes.some((n) => n.node_id === id)));
  const live = boxes.filter((n) => n.status !== "rejected" && (showProposed || n.status === "approved"));
  const focus = live.find((n) => n.node_id === chosen) ?? live.find((n) => n.kind === "BusinessActivity") ?? live[0];
  const direction = view === "whole" ? null : view;
  const trace = useQuery({
    queryKey: ["theme-graph-trace", of.taxonomyId, of.version, focus?.node_id, direction, depth, showProposed],
    enabled: focus !== undefined && direction !== null,
    placeholderData: keepPreviousData,
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-graph/{taxonomy_id}/{version}/trace", {
      params: { path: { taxonomy_id: of.taxonomyId, version: of.version }, query: { node: focus!.node_id, direction: direction!, depth, include_proposed: showProposed } },
    })),
    retry: false,
  });
  const liveEdges = useMemo(() => edges.filter((e) => e.status === "approved" || (showProposed && e.status === "proposed")), [edges, showProposed]);
  const columns = useMemo(
    () => direction === null ? wholeColumns(live, liveEdges) : trace.data ? columnsOf(trace.data, direction, depth).filter((c) => c.step === 0 || c.nodes.length > 0) : [],
    [direction, trace.data, depth, nodes, liveEdges, showProposed], // eslint-disable-line react-hooks/exhaustive-deps
  );
  const pick = (id: string) => { const node = nodes.find((n) => n.node_id === id); if (node) onPick(node); };
  const focusId = view === "whole" ? picked ?? "" : focus?.node_id ?? "";
  return (
    <div className="tb-graph" role="group" aria-label="Theme graph">
      <h2 className="visually-hidden">Theme graph</h2>
      <div className="tb-graph-head">
        <NodeSearch nodes={live} onPick={pick} />
        <div className="seg" role="group" aria-label="What the graph shows">
          {VIEWS.map(([id, label]) => <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}>{label}</button>)}
        </div>
        <label className="tb-graph-depth">Depth
          <select value={depth} disabled={view === "whole"} onChange={(e) => setDepth(Number(e.target.value))}>{[1, 2, 3].map((d) => <option key={d} value={d}>{d}</option>)}</select>
        </label>
      </div>
      <Failure of={direction !== null && trace.error} />
      <div className="tb-graph-scroll">
        {narrow
          ? <TraceList columns={columns} focusId={focusId} onPick={pick} />
          : <TraceColumns columns={columns} edges={direction === null ? liveEdges : trace.data?.edges ?? []} focusId={focusId} onPick={pick} words={edgeWords} />}
        {direction !== null && trace.data?.nodes.length === 1 && <p className="muted">The graph has nothing {direction === "up" ? "upstream of" : direction === "down" ? "downstream of" : "before or after"} {trace.data.nodes[0].name}.</p>}
      </div>
      <div className="tb-graph-foot">
        <span>{countsLine(boxes, links, showProposed)}</span>
        {nodes.some((n) => n.status === "proposed") && (
          <div className="seg" role="group" aria-label="Status">
            <button type="button" aria-pressed={showProposed} onClick={() => setShowProposed(true)}>Approved + proposed</button>
            <button type="button" aria-pressed={!showProposed} onClick={() => setShowProposed(false)}>Approved only</button>
          </div>
        )}
      </div>
    </div>
  );
}
