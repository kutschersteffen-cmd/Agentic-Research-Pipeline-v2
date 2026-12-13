// ProxyBeacon slice 4 (spec stewardiq-stewardos): key figures, Policy and backtest, Shadow and audit, What-If Simulator, against a mocked API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import { WhatIf } from "../src/features/stewardiq/proxybeacon/WhatIf";
import { withParameters } from "../src/features/stewardiq/proxybeacon/guidelines";
import { inTab, pct, votesApi, type Guidelines, type MeetingItem } from "../src/features/stewardiq/proxybeacon/votes";

const GUIDELINES: Guidelines = {
  positions: [
    { issue_id: "board.attendance", action: "against", vote_target: "director_election", parameters: { min_attendance_pct: 75 }, rationale: "Attend." },
    { issue_id: "board.overboarding", action: "against", vote_target: "director_election", parameters: { max_mandates_non_executive: 5 }, rationale: "Seats." },
    { issue_id: "social.shareholder_proposals", action: "case_by_case", vote_target: "shareholder_proposal", parameters: {}, rationale: "Case by case." },
  ],
};
const policy = (over = {}) => ({ active_version: 0, active: GUIDELINES, versions: [{ version: 0, note: "", created_by: "system", created_at: null }], activations: [], ...over });
const disagreement = (over = {}) => ({
  item_id: "M1-1", meeting_id: "M1", company_name: "Test Corp", item_number: "1", filed: "for", policy: "against", issue_ids: ["board.independence"],
  proposed_class: null, class: null, proposed_by: null, decided_by: null, class_status: "open" as const, version: 1, ...over,
});
const check = (over = {}) => ({
  source: "npx", frozen_meetings: 1, reopened_meetings: 0, policy_versions: [0], checked: 3, agreement_pct: 66.7, not_checkable: 4, disagreements: [disagreement()],
  by_class: { factual_error: 0, policy_difference: 0, timing: 0, judgment: 0, open: 1 }, ...over,
});
const ME = { user_id: "analyst1", name: "analyst1", role: "analyst" as const };

function mount(ui: React.ReactElement, as = ME, checked: ReturnType<typeof check> = check(), stored = policy()) {
  vi.spyOn(reviewer, "useMe").mockReturnValue(as);
  vi.spyOn(votesApi, "meetings").mockResolvedValue([{ meeting_id: "M1", company_uuid: null, company_name: "Test Corp", meeting_date: "2025-05-14T00:00:00Z", frozen_at: null, record_date: null, cutoff_at: null, market_tz: null, ready_by: null, items: 7, open_items: 7, open_recommendations: 7, against_items: 2 }]);
  vi.spyOn(votesApi, "check").mockImplementation((_m, source) => Promise.resolve({ ...checked, source: source ?? "npx" } as never));
  vi.spyOn(votesApi, "significant").mockResolvedValue([{ item_id: "M1-1" }, { item_id: "M1-2" }] as never);
  vi.spyOn(votesApi, "readiness").mockResolvedValue({ meetings: 0, items: 0, ready: 0, ready_pct: null, late: 0, automatic: { items: 0, ready: 0 }, specialist: { items: 0, ready: 0 }, target_pct: 95 });
  vi.spyOn(votesApi, "providers").mockResolvedValue([]);
  vi.spyOn(votesApi, "npxCoverage").mockResolvedValue({ rows: 62141, accepted: 59580, quarantined: 2561, by_reason: {}, files: [] });
  vi.spyOn(votesApi, "auditEvents").mockResolvedValue([{ event_id: 9, rec_id: "R1", action: "approve", actor: "approver1", at: "2025-05-14T10:00:00Z", hash: "abcdef0123456789" }]);
  vi.spyOn(votesApi, "policy").mockResolvedValue(stored as never);
  return render(<QueryClientProvider client={createQueryClient()}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("slice 4 helpers", () => {
  it("swaps parameters without touching other positions, and tabs by the significant ids", () => {
    const next = withParameters(GUIDELINES, { "board.attendance": { min_attendance_pct: 65 } });
    expect(next.positions[0].parameters).toEqual({ min_attendance_pct: 65 });
    expect(next.positions[1]).toBe(GUIDELINES.positions[1]);
    expect(pct(66.666)).toBe("66.7");
    expect(pct(100)).toBe("100");
    const item = { item_id: "M1-1", recommendation: null } as MeetingItem;
    expect(inTab(item, "significant", new Set(["M1-1"]))).toBe(true);
    expect(inTab(item, "significant")).toBe(false);
  });
});

describe("ProxyBeacon key figures and tabs", () => {
  it("shows the four figures under the head on every tab", async () => {
    mount(<ProxyBeacon sub="policy" search="" />);
    const kpis = await screen.findByLabelText("Key figures");
    await waitFor(() => expect(within(kpis).getByText("shadow agreement, 2 of 3")).toBeTruthy());
    expect(within(kpis).getByText("66.7 %")).toBeTruthy();
    expect(within(kpis).getByText("significant votes").previousSibling?.textContent).toBe("2");
    const decide = within(kpis).getByText("recommendations to decide").previousSibling as HTMLElement;
    expect(decide.textContent).toBe("7");
    expect(decide.className).toContain("pb-amber");
    expect(within(kpis).getByText("ready 2 business days before cutoff, no cutoff passed yet")).toBeTruthy();
  });

  it("Policy and backtest words the version line, groups the positions and checks a live value", async () => {
    vi.spyOn(votesApi, "ruleCheck").mockResolvedValue({ issue_id: "board.attendance", parameter: "min_attendance_pct", limit: 75, fires: true });
    mount(<ProxyBeacon sub="policy" search="" />);
    expect(await screen.findByText(/Version 0 · active · bundled draft\. 3 positions, 2 checked automatically\. Illustrative draft/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "60" } });
    expect(await screen.findByText("min_attendance_pct 75 → Fires: against")).toBeTruthy();
  });

  it("activation needs an approver other than the saver", async () => {
    const versions = [{ version: 0, note: "", created_by: "system", created_at: null }, { version: 1, note: "", created_by: "analyst1", created_at: "2025-05-01T00:00:00Z" }];
    mount(<ProxyBeacon sub="policy" search="" />, ME, check(), policy({ versions }));
    expect(await screen.findByText("Version 1 · saved by analyst1 · not active")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Activate" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Needs an approver other than analyst1")).toBeTruthy();
  });

  it("Shadow and audit lists the comparison, the class cell, the coverage line and the audit trail", async () => {
    mount(<ProxyBeacon sub="shadow" search="?meeting=M1" />);
    expect(await screen.findByText("Frozen meetings: 1 · reopened after a freeze: 0")).toBeTruthy();
    expect(screen.getByText("Agreement 66.7 % · Not checkable: 4")).toBeTruthy();
    expect(screen.getByText("Factual error 0 · Policy difference 0 · Timing 0 · Judgment 0 · Open 1")).toBeTruthy();
    expect(screen.getByText("Compared under guidelines version 0, an illustrative draft.")).toBeTruthy();
    expect(screen.getByText("N-PX rows 62,141 · accepted 59,580 · quarantined 2,561")).toBeTruthy();
    expect(screen.getByText("No provider file loaded.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Propose class" })).toBeTruthy();
    expect(screen.getByText("abcd…6789")).toBeTruthy();
  });

  it("Shadow and audit says nothing is compared before a freeze", async () => {
    mount(<ProxyBeacon sub="shadow" search="" />, ME, check({ frozen_meetings: 0, policy_versions: [], checked: 0, agreement_pct: null, not_checkable: 0, disagreements: [] }));
    expect(await screen.findByText("Only frozen meetings are compared. Freeze a meeting in Ballots and grounding first.")).toBeTruthy();
    expect(screen.getAllByText("Agreement –, nothing checked yet · Not checkable: 0").length).toBeGreaterThan(0);
  });
});

describe("What-If Simulator", () => {
  it("posts the active values once, then the moved slider", async () => {
    const preview = vi.spyOn(votesApi, "preview").mockResolvedValue({ changed: [{ item_id: "M1-2", company_name: "Test Corp", item_number: "2", description: "Elect Director Carl Dahl", from: "against", to: "for", issue_ids: ["board.attendance"] }], unchanged: 6 });
    mount(<WhatIf />);
    await waitFor(() => expect(preview).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("Flipped recommendations (1)")).toBeTruthy();
    expect(screen.getByText("7 items in scope")).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Min attendance, %/), { target: { value: "65" } });
    await waitFor(() => expect(preview).toHaveBeenCalledTimes(2));
    expect(preview.mock.calls[1][0].positions[0].parameters).toEqual({ min_attendance_pct: 65 });
  });

  it("disables the sliders for a viewer and makes no call", async () => {
    const preview = vi.spyOn(votesApi, "preview");
    mount(<WhatIf />, { user_id: "viewer1", name: "viewer1", role: "viewer" as never });
    expect(await screen.findByText("Simulation needs role analyst")).toBeTruthy();
    await screen.findByText("Thresholds");
    for (const slider of screen.getAllByRole("slider")) expect((slider as HTMLInputElement).disabled).toBe(true);
    expect(preview).not.toHaveBeenCalled();
  });
});
