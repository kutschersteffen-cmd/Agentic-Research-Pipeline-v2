import type { GraphEdge, GraphNode } from "../../lib/themeGraphView";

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

/** The boxes in their columns, each near the boxes it is linked to, and the lines between them. Rejected boxes and links are left out. */
export function layout(allNodes: GraphNode[], allEdges: GraphEdge[]): { boxes: Box[]; lines: Line[]; rows: number } {
  const nodes = allNodes.filter((n) => n.status !== "rejected" && COLUMN_OF[n.kind] !== null);
  const pairs = links(nodes, allEdges.filter((e) => e.status !== "rejected"));
  const inColumn = (c: number) => nodes.filter((n) => COLUMN_OF[n.kind] === c);
  const rows = Math.max(1, ...COLUMNS.map((_, c) => inColumn(c).length));
  const boxes = new Map<string, Box>();
  for (const column of [2, 1, 0, 3]) { // from the activities outwards: a column is ordered by the one already placed beside it
    const height = (n: GraphNode) => {
      const beside = pairs.flatMap(([a, b]) => (a === n.node_id ? [b] : b === n.node_id ? [a] : [])).flatMap((id) => boxes.get(id)?.row ?? []);
      return beside.length ? beside.reduce((x, y) => x + y, 0) / beside.length : rows;
    };
    const ordered = column === 2 ? inColumn(2) : inColumn(column).map((n) => ({ n, at: height(n) })).sort((x, y) => x.at - y.at).map((x) => x.n);
    const top = (rows - ordered.length) / 2;
    ordered.forEach((node, i) => boxes.set(node.node_id, { node, column, row: top + i }));
  }
  return { boxes: [...boxes.values()], lines: pairs.map(([a, b]) => ({ from: boxes.get(a)!, to: boxes.get(b)! })), rows };
}

/** The boxes a box is linked to, as a sentence for its panel. */
export function linkedTo(node: GraphNode, nodes: GraphNode[], edges: GraphEdge[]): string {
  const name = new Map(nodes.filter((n) => n.kind !== "Theme").map((n) => [n.node_id, n.name]));
  const others = edges.filter((e) => e.status !== "rejected").flatMap((e) => (e.from_node_id === node.node_id ? [e.to_node_id] : e.to_node_id === node.node_id ? [e.from_node_id] : []));
  return [...new Set(others.flatMap((id) => name.get(id) ?? []))].join(", ");
}

export const KIND_NAME: Record<GraphNode["kind"], string> = {
  Theme: "Theme", InputMaterial: "Material", ProductTechnology: "Technology", SubTheme: "Part of the theme", BusinessActivity: "Activity", Application: "Use",
};
