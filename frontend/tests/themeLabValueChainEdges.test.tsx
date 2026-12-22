import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ThemeLabValueChainSvg } from "../src/components/theme_lab/ThemeLabValueChainSvg";
import { handoffRow, handoffRows } from "../src/lib/themeLab";

afterEach(cleanup);

const node = (id: string, role: string) => ({ id, label: id, role, node_type: role, status: "Approved", hasQuote: true });
const props = {
  nodes: [node("up", "Upstream"), node("core1", "Core"), node("core2", "Core"), node("down", "Downstream")],
  companies: [], selectedNodeId: null, onSelectNode: () => {}, companyMode: "off" as const, direction: "Both" as const, statusFilter: "All" as const,
  expandedNodeIds: new Set<string>(), onToggleExpandNode: () => {},
};
const arrows = (container: HTMLElement) => container.querySelectorAll("path[marker-end='url(#tl-arrow)']").length;

describe("value chain graph (review finding S3-06)", () => {
  it("draws no arrow for a graph without stored links", () => {
    const { container } = render(<ThemeLabValueChainSvg {...props} edges={[]} />);
    expect(arrows(container)).toBe(0);
  });

  it("draws exactly the stored links between the shown nodes", () => {
    const { container } = render(<ThemeLabValueChainSvg {...props} edges={[{ from: "up", to: "core1" }, { from: "core1", to: "down" }, { from: "core1", to: "gone" }]} />);
    expect(arrows(container)).toBe(2); // the link to a node that is not shown is not drawn
  });
});

describe("handoff rows (review finding S3-09)", () => {
  it("hands a matched run result over as verified and an unmatched issuer as not yet run", () => {
    const row = { key: "c1:a1", id: "c1", name: "Nel ASA", ticker: "NEL", matchedActivityIds: ["a1"], bucket: "High" as const, revenueLabel: "62%", confidenceLabel: "0.91", rationale: "Electrolysers." };
    expect(handoffRow(row)).toMatchObject({ company_id: "c1", name: "Nel ASA", exposure: "High", quote: "Electrolysers.", status: "verified", mnpi: false });
    expect(handoffRow({ ...row, bucket: null })).toMatchObject({ exposure: "", status: "not_yet_run" });
  });
});

describe("handoff rows for the cohort and the export (review finding S3-09)", () => {
  const row = (id: string, bucket: "High" | "None" | null, activity = "a1") =>
    ({ key: `${id}:${activity}`, id, name: id, ticker: "", matchedActivityIds: [activity], bucket, revenueLabel: "", confidenceLabel: "", rationale: "" });

  it("leaves out a company the run ruled out and lists a company with several activities once", () => {
    const rows = handoffRows([row("c1", "High"), row("c1", "High", "a2"), row("c2", "None"), row("c3", null)]);
    expect(rows.map((r) => [r.company_id, r.status])).toEqual([["c1", "verified"], ["c3", "not_yet_run"]]);
  });

  it("hands a company with several activities over at its highest tier, whichever match comes first", () => {
    expect(handoffRows([row("c1", "Low"), row("c1", "High", "a2")]).map((r) => [r.company_id, r.exposure])).toEqual([["c1", "High"]]);
  });
});
