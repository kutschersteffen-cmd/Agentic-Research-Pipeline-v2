// The theme graph's columns, lines and counts (spec theme-graph-view), as Theme Lab draws them.
import { describe, expect, it } from "vitest";
import { columnsOf, countsLine, edgePath, graphUrl, stepsFor } from "../src/lib/themeGraphView";

const provenance = { sources: [{ title: "t", quote: "q" }], proposer: { kind: "user", id: "u" }, proposed_at: "2026-12-06T10:00:00Z", reviewed_by: null, reviewed_at: null, review_reason: null, methodology_version: "m1", effective_from: null, effective_to: null };
const node = (node_id: string, name: string, kind: string, status = "approved", extra = {}) => ({
  node_id, name, kind, status, definition: "", synonyms: [], abbreviations: [], translations: {}, industry_codes: [], external_ids: [], activity_id: null, ...provenance, ...extra,
});
const edge = (a: string, b: string, relation: string, status = "approved") => ({
  edge_id: `${a}-${b}`, relation, from_node_id: a, to_node_id: b, specificity: null, dependency: null, substitutability: null, geography: [], ...provenance, status,
});
const NODES = [
  node("th", "Electrolysers", "Theme"),
  node("h2", "Green hydrogen production", "Application"),
  node("grid", "Grid balancing services", "Application", "proposed"),
  node("stack", "PEM electrolyser stack", "ProductTechnology", "approved", { definition: "D-stack", industry_codes: [{ scheme: "CPA", code: "28.29" }] }),
  node("ccm", "Catalyst-coated membrane", "ProductTechnology"),
];
const EDGES = [edge("stack", "h2", "USED_IN"), edge("stack", "grid", "USED_IN", "proposed"), edge("h2", "th", "CONTRIBUTES_TO"), edge("grid", "th", "CONTRIBUTES_TO", "proposed"), edge("ccm", "stack", "COMPONENT_OF")];
const STEPS: Record<string, Record<string, number>> = {
  th: { th: 0, h2: -1, grid: -1, stack: -2 },
  stack: { stack: 0, ccm: -1, h2: 1, grid: 1, th: 2 },
  grid: { grid: 0, stack: -1, th: 1 },
};
const traceFor = (focus: string, includeProposed: boolean) => {
  const nodes = NODES.filter((n) => n.node_id in STEPS[focus] && (includeProposed || n.status === "approved")).map((n) => ({ ...n, step: STEPS[focus][n.node_id], distance: 1, path_to_theme: [] }));
  const ids = new Set(nodes.map((n) => n.node_id));
  return { taxonomy_id: "tax_e", version: 1, taxonomy_status: "draft", focus, nodes, edges: EDGES.filter((e) => ids.has(e.from_node_id) && ids.has(e.to_node_id) && (includeProposed || e.status === "approved")), more: {} };
};

describe("trace layout helpers", () => {
  it("fills the columns of the chosen direction and depth", () => {
    expect(stepsFor("both", 2)).toEqual([-2, -1, 0, 1, 2]);
    expect(stepsFor("up", 3)).toEqual([-3, -2, -1, 0]);
    expect(stepsFor("down", 1)).toEqual([0, 1]);
  });

  it("shows 12 cards per column and counts the rest, the API's cap included", () => {
    const nodes = Array.from({ length: 15 }, (_, i) => ({ ...NODES[1], node_id: `n${i}`, step: -1, distance: null, path_to_theme: [] }));
    const [col] = columnsOf({ ...traceFor("th", true), nodes, more: { "-1": 5 } } as never, "up", 1);
    expect([col.nodes.length, col.hidden]).toEqual([12, 8]);
  });

  it("bows an edge inside one column out to the left", () => {
    const at = (y: number) => ({ node: NODES[0] as never, x: 0, y });
    expect(edgePath(at(0), at(72))).toBe("M0 36 C-36 36 -36 108 0 108");
  });

  it("counts like the spec: rejected never, proposed only when shown", () => {
    const nodes = [...NODES, node("r", "Ruthenium", "InputMaterial", "rejected")];
    expect(countsLine(nodes as never, EDGES as never, true)).toBe("5 nodes\u20035 edges\u20033 proposed");
    expect(countsLine(nodes as never, EDGES as never, false)).toBe("4 nodes\u20033 edges\u20030 proposed");
    expect(graphUrl("tax e", 2)).toBe("#/rdLab/activities/tax%20e/2");
  });
});
