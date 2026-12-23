import type { S } from "../types";

export type GraphNode = S["GraphNode"];
export type GraphEdge = S["GraphEdge"];
export type GraphEntry = S["GraphEntry"];
export type TraceNode = S["TraceNode"];
export type TraceResponse = S["TraceResponse"];
export type NodeCode = S["NodeCode"];
export type Direction = "up" | "down" | "both";

/** The node kind in words, as the side panel and the cards say it. */
export const KIND_LABEL: Record<GraphNode["kind"], string> = {
  Theme: "Theme",
  SubTheme: "Sub-theme",
  BusinessActivity: "Activity",
  ProductTechnology: "Technology",
  InputMaterial: "Material",
  Application: "Application",
};

/** Cards a column shows before "+n more". */
const COLUMN_LIMIT = 12;
export const CARD = { w: 168, h: 72, gap: 100, pitch: 88, top: 36 } as const;

function columnLabel(step: number): string {
  if (step === 0) return "Focus";
  return `${step < 0 ? "Upstream" : "Downstream"} ${Math.abs(step)}`;
}

/** The steps a trace of this direction and depth can fill, left (upstream) to right (downstream). */
export function stepsFor(direction: Direction, depth: number): number[] {
  const up = direction === "down" ? 0 : depth;
  const down = direction === "up" ? 0 : depth;
  return Array.from({ length: up + down + 1 }, (_, i) => i - up);
}

export interface Column {
  step: number;
  label: string;
  nodes: TraceNode[];
  /** Nodes of this step that are not drawn: past the column limit here, plus those the API's cap left out. */
  hidden: number;
}

export function columnsOf(trace: TraceResponse, direction: Direction, depth: number): Column[] {
  return stepsFor(direction, depth).map((step) => {
    const all = trace.nodes.filter((n) => n.step === step);
    return {
      step,
      label: columnLabel(step),
      nodes: all.slice(0, COLUMN_LIMIT),
      hidden: Math.max(all.length - COLUMN_LIMIT, 0) + (trace.more[String(step)] ?? 0),
    };
  });
}

export interface Placed {
  node: TraceNode;
  x: number;
  y: number;
}

export function place(columns: Column[]): Placed[] {
  return columns.flatMap((c, i) =>
    c.nodes.map((node, row) => ({ node, x: i * (CARD.w + CARD.gap), y: CARD.top + row * CARD.pitch })),
  );
}

export function canvasSize(columns: Column[]): { w: number; h: number } {
  const rows = Math.max(...columns.map((c) => c.nodes.length + (c.hidden ? 1 : 0)), 1);
  return { w: Math.max(0, columns.length * CARD.w + (columns.length - 1) * CARD.gap), h: CARD.top + rows * CARD.pitch };
}

/** The upstream node of an edge is the one in the lower column; an edge inside one column bows out on its left. */
export function edgePath(from: Placed, to: Placed): string {
  const [a, b] = from.x <= to.x ? [from, to] : [to, from];
  const y1 = a.y + CARD.h / 2;
  const y2 = b.y + CARD.h / 2;
  if (a.x === b.x) return `M${a.x} ${y1} C${a.x - 36} ${y1} ${a.x - 36} ${y2} ${a.x} ${y2}`;
  const x1 = a.x + CARD.w;
  const mid = (x1 + b.x) / 2;
  return `M${x1} ${y1} C${mid} ${y1} ${mid} ${y2} ${b.x} ${y2}`;
}

/** "14 nodes · 16 edges · 10 proposed" over the whole graph: rejected items never count, proposed ones only when shown. */
export function countsLine(nodes: GraphNode[], edges: GraphEdge[], showProposed: boolean): string {
  const shown = <T extends { status: string }>(items: T[]) =>
    items.filter((i) => i.status === "approved" || (showProposed && i.status === "proposed"));
  const n = shown(nodes);
  const e = shown(edges);
  const proposed = [...n, ...e].filter((i) => i.status === "proposed").length;
  return `${n.length} nodes · ${e.length} edges · ${proposed} proposed`;
}

/** `#/taxonomy/graph/<taxonomy id>/<version>[/<node id>]`; no node means the theme node. */
export const graphUrl = (taxonomyId: string, version: number, nodeId?: string) =>
  `#/taxonomy/graph/${encodeURIComponent(taxonomyId)}/${version}${nodeId ? `/${encodeURIComponent(nodeId)}` : ""}`;

export interface QueueItem {
  id: string;
  kind: "Node" | "Link" | "Entry";
  label: string;
  source?: { title: string; quote: string };
}

/** Every proposed item of a graph for the review queue: nodes, then links, then entries, the oldest proposal first in each group. */
export function queueItems(g: { nodes: GraphNode[]; edges: GraphEdge[]; entries?: GraphEntry[] }): QueueItem[] {
  const names = new Map(g.nodes.map((n) => [n.node_id, n.name]));
  const open = <T extends { status: string; proposed_at: string }>(xs: T[]) =>
    xs.filter((x) => x.status === "proposed").sort((a, b) => a.proposed_at.localeCompare(b.proposed_at));
  return [
    ...open(g.nodes).map((n): QueueItem => ({ id: n.node_id, kind: "Node", label: `${n.name} · ${KIND_LABEL[n.kind]}`, source: n.sources[0] })),
    ...open(g.edges).map((e): QueueItem => ({ id: e.edge_id, kind: "Link", label: `${names.get(e.from_node_id)} ${e.relation} ${names.get(e.to_node_id)}`, source: e.sources[0] })),
    ...open(g.entries ?? []).map((e): QueueItem => ({ id: e.entry_id, kind: "Entry", label: `${e.kind} on ${e.node_id ? names.get(e.node_id) : "the theme"}`, source: e.sources[0] })),
  ];
}

/** The Codes row of the node panel, one line per linked code: approved first, then proposed, rejected left out
 * (spec ontology-context, slice 4). Without linked codes the node's own free-text codes, marked as not checked. */
export function codeLines(codes: NodeCode[], industryCodes: GraphNode["industry_codes"]): string[] {
  const shown = codes.filter((c) => c.status !== "rejected");
  if (!shown.length) return industryCodes.length ? [`${industryCodes.map((c) => `${c.scheme} ${c.code}`).join(", ")} (not checked)`] : [];
  const rank = (c: NodeCode) => (c.status === "approved" ? 0 : 1);
  return [...shown]
    .sort((a, b) => rank(a) - rank(b) || a.scheme.localeCompare(b.scheme) || a.code.localeCompare(b.code))
    .map((c) => `${c.scheme} ${c.code}${c.label ? ` · ${c.label}` : ""}${c.match === "exact" ? "" : ` (${c.match})`}${c.status === "proposed" ? " proposed" : ""}`);
}
