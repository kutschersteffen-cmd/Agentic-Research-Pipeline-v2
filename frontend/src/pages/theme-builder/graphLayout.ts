import type { GraphEdge, GraphNode, TraceResponse } from "../../lib/themeGraphView";

export const COLUMNS = ["Materials", "Technologies", "Your activity", "Used for"] as const;
const COLUMN_OF: Record<GraphNode["kind"], number | null> = { Theme: null, InputMaterial: 0, ProductTechnology: 1, SubTheme: 2, BusinessActivity: 2, Application: 3 };

export type Box = { node: GraphNode; column: number; row: number };
export type Line = { from: Box; to: Box };

/** Links between neighbouring columns. A use hangs on a technology in the graph; it is drawn from the activity that makes the technology,
 * so that no line runs behind the activity column. */
function links(nodes: GraphNode[], edges: GraphEdge[]): [string, string][] {
  const column = new Map(nodes.map((n) => [n.node_id, COLUMN_OF[n.kind]]));
  const pairs = edges.flatMap((e): [string, string][] => {
    const [a, b] = [column.get(e.from_node_id), column.get(e.to_node_id)];
    if (a == null || b == null || a === b) return [];
    return [a < b ? [e.from_node_id, e.to_node_id] : [e.to_node_id, e.from_node_id]];
  });
  const makers = (technology: string) => pairs.filter(([a, b]) => a === technology && column.get(b) === 2).map(([, b]) => b);
  const drawn = pairs.flatMap(([a, b]): [string, string][] => {
    const via = column.get(a) === 1 && column.get(b) === 3 ? makers(a) : [];
    return via.length ? via.map((activity) => [activity, b]) : [[a, b]];
  });
  return [...new Map(drawn.map((p) => [p.join(" "), p])).values()];
}

export type Drawing = { columns: string[]; boxes: Box[]; lines: Line[]; rows: number };

/** The boxes in their columns, each near the boxes it is linked to, and the lines between them. `order` names the column that is placed
 * first, as it stands, and then the others from there outwards: a column is ordered by the one already placed beside it. */
function arrange(columns: string[], nodes: GraphNode[], columnOf: (n: GraphNode) => number, order: number[], pairs: [string, string][]): Drawing {
  const inColumn = (c: number) => nodes.filter((n) => columnOf(n) === c);
  const rows = Math.max(1, ...columns.map((_, c) => inColumn(c).length));
  const boxes = new Map<string, Box>();
  for (const column of order) {
    const height = (n: GraphNode) => {
      const beside = pairs.flatMap(([a, b]) => (a === n.node_id ? [b] : b === n.node_id ? [a] : [])).flatMap((id) => boxes.get(id)?.row ?? []);
      return beside.length ? beside.reduce((x, y) => x + y, 0) / beside.length : rows;
    };
    const ordered = column === order[0] ? inColumn(column) : inColumn(column).map((n) => ({ n, at: height(n) })).sort((x, y) => x.at - y.at).map((x) => x.n);
    const top = (rows - ordered.length) / 2;
    ordered.forEach((node, i) => boxes.set(node.node_id, { node, column, row: top + i }));
  }
  return { columns, boxes: [...boxes.values()], lines: pairs.map(([a, b]) => ({ from: boxes.get(a)!, to: boxes.get(b)! })), rows };
}

/** The whole graph in four columns, from materials to uses. Rejected boxes and links are left out. */
export function layout(allNodes: GraphNode[], allEdges: GraphEdge[]): Drawing {
  const nodes = allNodes.filter((n) => n.status !== "rejected" && COLUMN_OF[n.kind] !== null);
  return arrange([...COLUMNS], nodes, (n) => COLUMN_OF[n.kind]!, [2, 1, 0, 3], links(nodes, allEdges.filter((e) => e.status !== "rejected")));
}

/** What comes before (upstream) and after (downstream) one box, one column per step. */
export function traceLayout({ nodes, edges }: TraceResponse): Drawing {
  const step = new Map(nodes.map((n) => [n.node_id, n.step]));
  const first = Math.min(0, ...step.values());
  const last = Math.max(0, ...step.values());
  const columns = Array.from({ length: last - first + 1 }, (_, i) => first + i);
  const pairs = edges.flatMap((e): [string, string][] => {
    const [a, b] = [step.get(e.from_node_id)!, step.get(e.to_node_id)!];
    return a === b ? [] : [a < b ? [e.from_node_id, e.to_node_id] : [e.to_node_id, e.from_node_id]];
  });
  const outwards = columns.map((_, i) => i).sort((x, y) => Math.abs(columns[x]) - Math.abs(columns[y]));
  const title = (s: number) => (s === 0 ? "Chosen box" : `${s < 0 ? "Upstream" : "Downstream"} ${Math.abs(s)}`);
  return arrange(columns.map(title), nodes, (n) => step.get(n.node_id)! - first, outwards, pairs);
}

/** What a link says about the box it starts from and about the box it ends at, and which of the two is upstream, as in
 * `theme_graph_trace.py::FLOW`. A link without a direction is neither. */
const RELATION: Record<string, [string, string, ("from" | "to")?] | undefined> = {
  INPUT_TO: ["Goes into", "Needs", "from"],
  PROCESSED_INTO: ["Is made into", "Is made from", "from"],
  COMPONENT_OF: ["Is a part of", "Has the part", "from"],
  PRODUCES: ["Makes", "Made by", "from"],
  PROVIDES_SERVICE: ["Provides a service for", "Serviced by", "from"],
  USES_TECHNOLOGY: ["Uses", "Used by", "to"],
  USED_IN: ["Used for", "Uses", "from"],
  ENABLES: ["Makes possible", "Made possible by", "from"],
  DRIVES_DEMAND_FOR: ["Raises demand for", "Demand comes from", "to"],
  SUBSTITUTES_FOR: ["Can replace", "Can be replaced by"],
  DISPLACED_BY: ["Pushed out by", "Pushes out"],
  REDUCES_NEED_FOR: ["Lowers the need for", "Less needed because of"],
  THREATENED_BY: ["Threatened by", "Threatens"],
  DEPENDS_ON: ["Depends on", "Needed by"],
  INCLUDES_ACTIVITY: ["Has the activity", "Belongs to"],
};

export type Side = "Upstream" | "Downstream" | "Other links";
export type Link = { edge: GraphEdge; words: string; side: Side; other: GraphNode };

/** The links of a box in words, and on which side of it the other box stands. The theme itself and rejected links are left out. */
export function linksOf(node: GraphNode, nodes: GraphNode[], edges: GraphEdge[]): Link[] {
  const byId = new Map(nodes.filter((n) => n.kind !== "Theme" && n.status !== "rejected").map((n) => [n.node_id, n]));
  return edges.flatMap((edge): Link[] => {
    const starts = edge.from_node_id === node.node_id;
    if (edge.status === "rejected" || (!starts && edge.to_node_id !== node.node_id)) return [];
    const other = byId.get(starts ? edge.to_node_id : edge.from_node_id);
    if (!other) return [];
    const [says, saysBack, upstream] = RELATION[edge.relation] ?? ["Linked to", "Linked to"];
    const side = !upstream ? "Other links" : (upstream === "from") === starts ? "Downstream" : "Upstream";
    return [{ edge, other, words: starts ? says : saysBack, side }];
  }).sort((a, b) => a.words.localeCompare(b.words) || a.other.name.localeCompare(b.other.name));
}

export const KIND_NAME: Record<GraphNode["kind"], string> = {
  Theme: "Theme", InputMaterial: "Material", ProductTechnology: "Technology", SubTheme: "Part of the theme", BusinessActivity: "Activity", Application: "Use",
};
