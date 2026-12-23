import { useMemo } from "react";
import type { GraphEdge, GraphNode } from "../../lib/themeGraphView";
import { COLUMNS, layout } from "./graphLayout";

const COLUMN = 100 / COLUMNS.length; // per cent of the width
const GAP = 1.2;
const ROW = 80; // px
const TOP = 36;
const BOX = 64;

/** A theme graph in four columns, from materials to uses. With `onPick` the boxes are buttons. */
export function GraphDrawing({ nodes, edges, picked, onPick }: { nodes: GraphNode[]; edges: GraphEdge[]; picked?: string; onPick?: (node: GraphNode) => void }) {
  const { boxes, lines, rows } = useMemo(() => layout(nodes, edges), [nodes, edges]);
  const left = (column: number) => column * COLUMN + GAP;
  const middle = (row: number) => TOP + row * ROW + BOX / 2;
  return (
    <div className="tb-graph" role="group" aria-label="Theme graph">
      <div className="tb-graph-canvas" style={{ height: TOP + rows * ROW }}>
        <svg aria-hidden="true">
          {lines.map(({ from, to }) => (
            <line key={`${from.node.node_id} ${to.node.node_id}`} x1={`${left(from.column) + COLUMN - 4 * GAP}%`} y1={middle(from.row)} x2={`${left(to.column)}%`} y2={middle(to.row)} />
          ))}
        </svg>
        {COLUMNS.map((title, i) => <div key={title} className="tb-graph-column" style={{ left: `${left(i)}%` }}>{title}</div>)}
        {boxes.map(({ node, column, row }) => {
          const place = { left: `${left(column)}%`, top: TOP + row * ROW, width: `${COLUMN - 4 * GAP}%`, height: BOX };
          const open = node.status === "proposed";
          const text = <><strong>{node.name}</strong><span>{open ? "To check" : "Approved"}</span></>;
          return onPick
            ? <button key={node.node_id} type="button" className="tb-box" data-open={open} aria-pressed={picked === node.node_id} title={node.name} style={place} onClick={() => onPick(node)}>{text}</button>
            : <div key={node.node_id} className="tb-box" data-open={open} title={node.name} style={place}>{text}</div>;
        })}
      </div>
    </div>
  );
}
