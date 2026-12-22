import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuditPane, NodePane, SourcePane, SummaryPane } from "../src/components/theme_lab/ThemeLabInspector";

afterEach(cleanup);

const nodeProps = { role: "approver" as const, approving: false, error: null, onApprove: vi.fn() };

describe("Theme Lab inspector panes (spec workbench-shell 3.1)", () => {
  it("Summary: scope, limits and the pre-filter steps", () => {
    const step = { id: "s1", label: "Region", removed: 3, remaining: 7, statusTag: "READY" };
    const props = { activeTheme: null, selectedUniverseName: "", cascadeSteps: [step as never, { ...step, id: "s2", removed: 0, statusTag: undefined } as never], inScopeCount: 7, totalUniverseCount: 10, regionsExcludedCount: 1, sectorsExcludedCount: 2, mcapMin: "", mcapMax: "" };
    render(<SummaryPane {...props} />);
    expect(screen.getByText("New Draft", { exact: false })).toBeTruthy();
    expect(screen.getByText("None picked")).toBeTruthy(); // no sample index when none is picked
    expect(screen.getByText("No limit")).toBeTruthy();
    expect(screen.queryByText("Granular Activity vs. Graph")).toBeNull(); // the rule never ran, so its row is gone
    expect(screen.getByText("7 / 10")).toBeTruthy();
    cleanup();
    render(<SummaryPane {...props} mcapMin="100" mcapMax="900" />);
    expect(screen.getByText("USD 0.1 – 0.9 bn")).toBeTruthy();
    expect(screen.getByText("READY")).toBeTruthy();
  });

  it("Node: a picked node with and without cited BoM lines, and the hint with none", () => {
    render(<NodePane {...nodeProps} selectedNode={null} />);
    expect(screen.getByText(/Click an activity in the Theme Graph/)).toBeTruthy();
    cleanup();
    render(<NodePane {...nodeProps} selectedNode={{ id: "n1", label: "Stack", status: "Approved", bom_lines: [{ component: "Platinum", share_pct: 12, source_ref: "IEA" }, { component: "Iridium" }] } as never} />);
    expect(screen.getByText("Platinum")).toBeTruthy();
    expect(screen.getByText("12% share · IEA")).toBeTruthy();
    expect(screen.getByText("Cited material")).toBeTruthy();
    cleanup();
    render(<NodePane {...nodeProps} selectedNode={{ id: "n2", label: "Coating", status: null }} />);
    expect(screen.getByText("No BoM line for this node.")).toBeTruthy(); // the fixed hydrogen figure is gone
  });

  it("Source: authority sections, an activity rule, a filing passage, a radar signal, and the hint", () => {
    const none = { selectedAuthority: null, selectedActivityRule: null, selectedSourceCitation: null, selectedCandidateLabel: null };
    render(<SourcePane {...none} selectedAuthority={{ id: "a", title: "Taxonomy", authority: "EU", selected: true, sections: [{ heading: "H1", text: "first" }, { heading: "H2", text: "second" }] }} />);
    expect(screen.getByText("first")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "§2" }));
    expect(screen.getByText("second")).toBeTruthy();
    cleanup();
    render(<SourcePane {...none} selectedAuthority={{ id: "a", title: "Empty", authority: "EU", selected: true, sections: [] }} />);
    expect(screen.getByText("No excerpts attached yet.")).toBeTruthy();
    cleanup();
    render(<SourcePane {...none} selectedActivityRule={{ id: "r", label: "Coal", kind: "exclude", rationale: "out" }} />);
    expect(screen.getByText("OUT-OF-SCOPE EXCLUSION RULE")).toBeTruthy();
    cleanup();
    render(<SourcePane {...none} selectedActivityRule={{ id: "r", label: "PEM", kind: "include", rationale: "in" }} />);
    expect(screen.getByText("IN-SCOPE ACTIVITY RULE")).toBeTruthy();
    cleanup();
    render(<SourcePane {...none} selectedSourceCitation={{ title: "10-K p.4", passage: "quote" }} />);
    expect(screen.getByText("quote")).toBeTruthy();
    cleanup();
    render(<SourcePane {...none} />);
    expect(screen.getByText(/Click any Authoritative Source/)).toBeTruthy();
  });

  it("Audit: saves an override only with a rationale and a new tier, read-only stops it, and the trail lists entries", () => {
    const save = vi.fn();
    const entries = [{ id: "e1", timestamp: "10:00:00", actor: "analyst", target: "Acme", action: "Medium → High", rationale: "checked" }];
    const row = { key: "c1:a1", id: "c1", name: "Acme", ticker: "ACM", matchedActivityIds: ["a1"], bucket: "Medium" as const, revenueLabel: "40%", confidenceLabel: "0.90", rationale: "" };
    const props = { saving: false, error: null, onReload: vi.fn(), onSaveOverride: save, auditEntries: entries };
    render(<AuditPane {...props} selectedRow={row} readOnly={false} />);
    expect(screen.getByText("AUDIT TRAIL (1)")).toBeTruthy();
    expect(screen.getByText("checked")).toBeTruthy();
    const save_ = screen.getByRole("button", { name: "Save Audited Override" }) as HTMLButtonElement;
    expect(save_.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Override exposure bucket"), { target: { value: "High" } });
    expect(save_.disabled).toBe(true); // still no rationale
    fireEvent.change(screen.getByLabelText("Override rationale"), { target: { value: "  new view  " } });
    fireEvent.click(save_);
    expect(save).toHaveBeenCalledWith(row, "High", "new view");
    expect((screen.getByLabelText("Override rationale") as HTMLTextAreaElement).value).toBe("");
    cleanup();
    render(<AuditPane {...props} selectedRow={null} readOnly auditEntries={[]} />);
    expect(screen.getByText(/No overrides recorded yet/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save Audited Override" })).toBeNull();
    cleanup();
    render(<AuditPane {...props} selectedRow={row} readOnly />);
    expect((screen.getByRole("button", { name: "Save Audited Override" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
