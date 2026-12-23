import type { Column, GraphEdge, GraphNode } from "../../lib/themeGraphView";

const COLUMNS = ["Materials", "Technologies", "Activities", "Used for"];
const COLUMN_OF: Record<GraphNode["kind"], number | null> = { Theme: null, InputMaterial: 0, ProductTechnology: 1, SubTheme: 2, BusinessActivity: 2, Application: 3 };

/** The whole graph in columns from materials to uses, each box near the boxes it is linked to in the column placed before it. */
export function wholeColumns(nodes: GraphNode[], edges: GraphEdge[]): Column[] {
  const placed = new Map<string, number>();
  const columns = new Map<number, GraphNode[]>();
  for (const column of [2, 1, 0, 3]) {
    const near = (n: GraphNode) => {
      const rows = edges.flatMap((e) => (e.from_node_id === n.node_id ? placed.get(e.to_node_id) : e.to_node_id === n.node_id ? placed.get(e.from_node_id) : undefined) ?? []);
      return rows.length ? rows.reduce((a, b) => a + b, 0) / rows.length : nodes.length;
    };
    const sorted = nodes.filter((n) => COLUMN_OF[n.kind] === column).map((n) => ({ n, at: near(n) })).sort((a, b) => a.at - b.at).map((x) => x.n);
    sorted.forEach((n, row) => placed.set(n.node_id, row));
    columns.set(column, sorted);
  }
  return COLUMNS.map((label, step) => ({ step, label, hidden: 0, nodes: columns.get(step)!.map((n) => ({ ...n, step, distance: null, path_to_theme: [] })) })).filter((c) => c.nodes.length > 0);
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
  CONTRIBUTES_TO: ["Is part of", "Includes", "from"],
  DRIVES_DEMAND_FOR: ["Raises demand for", "Demand comes from", "to"],
  SUBSTITUTES_FOR: ["Can replace", "Can be replaced by"],
  DISPLACED_BY: ["Pushed out by", "Pushes out"],
  REDUCES_NEED_FOR: ["Lowers the need for", "Less needed because of"],
  THREATENED_BY: ["Threatened by", "Threatens"],
  DEPENDS_ON: ["Depends on", "Needed by"],
  INCLUDES_ACTIVITY: ["Has the activity", "Belongs to"],
};

type Side = "Upstream" | "Downstream" | "Other links";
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

/** What stands on the line between two boxes, read from left to right. */
export const edgeWords = (relation: string, leftToRight: boolean) => RELATION[relation]?.[leftToRight ? 0 : 1] ?? "Linked to";
