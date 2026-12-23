import { useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../api/typedClient";
import type { Direction, GraphEdge, GraphNode } from "../../lib/themeGraphView";
import type { ThemeRef } from "./address";
import { layout, traceLayout } from "./graphLayout";
import { Failure, count } from "./parts";

const GAP = 10; // px
const BETWEEN = 44; // px, room for the lines between two columns
const COLUMN = 184; // px, the least width of a column
const ROW = 98; // px
const TOP = 36;
const BOX = 82;
const DEPTH = 3; // steps, the most the server walks

const VIEWS: ["whole" | Direction, string][] = [["whole", "Whole graph"], ["up", "Upstream"], ["both", "Both"], ["down", "Downstream"]];

const codesOf = (n: GraphNode) => n.industry_codes.map((c) => `${c.scheme} ${c.code}`).join(", ");
const wordsOf = (n: GraphNode) => [n.name, ...n.synonyms, ...n.abbreviations, codesOf(n)].join(" ").toLowerCase();

/** What the graph holds, and what still needs a person. */
function countsOf(nodes: GraphNode[], edges: GraphEdge[]) {
  const boxes = nodes.filter((n) => n.kind !== "Theme" && n.status !== "rejected");
  const ids = new Set(boxes.map((n) => n.node_id));
  const links = edges.filter((e) => e.status !== "rejected" && ids.has(e.from_node_id) && ids.has(e.to_node_id));
  const sources = new Set(boxes.flatMap((n) => n.sources.map((s) => s.title)));
  const open = boxes.filter((n) => n.status === "proposed").length;
  return [count(boxes.length, "box", "boxes"), count(links.length, "link", "links"), count(sources.size, "source", "sources"), open > 0 ? `${open} to check` : "all approved"].join(" · ");
}

/** What comes before and after a box, as the server walks it. */
function useTrace(of: ThemeRef, node: string | undefined, direction: Direction | null, edges: GraphEdge[]) {
  return useQuery({
    queryKey: ["theme-graph-trace", of.taxonomyId, of.version, node, direction, DEPTH, edges], // a decision on a box changes the walk
    enabled: node !== undefined && direction !== null,
    placeholderData: keepPreviousData,
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-graph/{taxonomy_id}/{version}/trace", {
      params: { path: { taxonomy_id: of.taxonomyId, version: of.version }, query: { node: node!, direction: direction!, depth: DEPTH, include_proposed: true } },
    })),
    retry: false,
  });
}

/** A theme graph: whole, in four columns from materials to uses, or only what is upstream and downstream of the chosen box. */
export function GraphDrawing({ of, nodes, edges, picked, onPick }: { of: ThemeRef; nodes: GraphNode[]; edges: GraphEdge[]; picked?: string; onPick: (node: GraphNode) => void }) {
  const [text, setText] = useState("");
  const [view, setView] = useState<"whole" | Direction>("whole");
  // The chosen box stays the middle of the chain when its panel is closed; before any choice it is the theme's first activity.
  const [chosen, setChosen] = useState(picked);
  if (picked && picked !== chosen) setChosen(picked);
  const live = nodes.filter((n) => n.status !== "rejected");
  const middle = (live.find((n) => n.node_id === chosen) ?? live.find((n) => n.kind === "BusinessActivity") ?? live.find((n) => n.kind !== "Theme"))?.node_id;
  const trace = useTrace(of, middle, view === "whole" ? null : view, edges);
  const drawing = useMemo(() => (view !== "whole" && trace.data ? traceLayout(trace.data) : layout(nodes, edges)), [view, trace.data, nodes, edges]);
  const { columns, boxes, lines, rows } = drawing;

  const words = text.trim().toLowerCase();
  const beside = new Set(lines.flatMap(({ from, to }) => (from.node.node_id === picked ? [to.node.node_id] : to.node.node_id === picked ? [from.node.node_id] : [])));
  /** With a search the boxes that do not match step back; in the whole graph those the picked box is not linked to. */
  const away = (n: GraphNode) => (words ? !wordsOf(n).includes(words) : view === "whole" && picked !== undefined && n.node_id !== picked && !beside.has(n.node_id));
  const left = (column: number) => `calc(${(column * 100) / columns.length}% + ${GAP}px)`;
  const centre = (row: number) => TOP + row * ROW + BOX / 2;
  const height = TOP + rows * ROW;
  return (
    <div className="tb-graph" role="group" aria-label="Theme graph">
      <div className="tb-graph-head">
        <span>{countsOf(nodes, edges)}</span>
        <div className="tb-seg" role="group" aria-label="What the graph shows">
          {VIEWS.map(([id, label]) => <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}>{label}</button>)}
        </div>
        <input type="search" aria-label="Find a box" placeholder="Find a box or code" value={text} onChange={(e) => setText(e.target.value)} />
      </div>
      <Failure of={view !== "whole" && trace.error} />
      <div className="tb-graph-scroll">
        <div className="tb-graph-canvas" style={{ height, minWidth: columns.length * COLUMN }}>
          {/* The columns are per cent wide and their gaps are not, so each line is drawn in the box between its two ends. */}
          {lines.map(({ from, to }) => {
            const [y1, y2] = [centre(from.row), centre(to.row)];
            const near = from.node.node_id === picked || to.node.node_id === picked;
            return (
              <svg
                key={`${from.node.node_id} ${to.node.node_id}`} aria-hidden="true" preserveAspectRatio="none" viewBox="0 0 100 100"
                data-near={near} data-away={away(from.node) || away(to.node)}
                style={{ left: `calc(${((from.column + 1) * 100) / columns.length}% - ${BETWEEN - GAP}px)`, width: `calc(${((to.column - from.column - 1) * 100) / columns.length}% + ${BETWEEN}px)`, top: Math.min(y1, y2), height: Math.max(1, Math.abs(y1 - y2)) }}
              >
                <line x1="0" y1={y1 <= y2 ? 0 : 100} x2="100" y2={y1 <= y2 ? 100 : 0} vectorEffect="non-scaling-stroke" />
              </svg>
            );
          })}
          {columns.map((title, i) => <div key={title} className="tb-graph-column" style={{ left: left(i) }}>{title}</div>)}
          {boxes.map(({ node, column, row }) => {
            const open = node.status === "proposed";
            return (
              <button
                key={node.node_id} type="button" className="tb-box" data-open={open} data-away={away(node)} aria-pressed={(view === "whole" ? picked : middle) === node.node_id} title={node.name}
                style={{ left: left(column), top: TOP + row * ROW, width: `calc(${100 / columns.length}% - ${BETWEEN}px)`, height: BOX }} onClick={() => onPick(node)}
              >
                <strong>{node.name}</strong>
                {node.industry_codes.length > 0 && <small>{codesOf(node)}</small>}
                <span>{open ? "To check" : "Approved"} · {count(node.sources.length, "source", "sources")}</span>
              </button>
            );
          })}
        </div>
      </div>
      {view !== "whole" && trace.data && trace.data.nodes.length === 1 && <p className="tb-graph-empty">The graph has nothing {view === "up" ? "upstream of" : view === "down" ? "downstream of" : "before or after"} {trace.data.nodes[0].name}.</p>}
    </div>
  );
}
