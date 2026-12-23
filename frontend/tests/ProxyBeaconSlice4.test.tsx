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
import { inTab, openText, pct, saveText, votesApi, type Guidelines, type MeetingItem } from "../src/features/stewardiq/proxybeacon/votes";
import { WithPanel } from "./panelHarness";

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
  if (!vi.isMockFunction(votesApi.providers)) vi.spyOn(votesApi, "providers").mockResolvedValue([]);
  vi.spyOn(votesApi, "npxCoverage").mockResolvedValue({ rows: 62141, accepted: 59580, quarantined: 2561, by_reason: {}, files: [] });
  vi.spyOn(votesApi, "auditEvents").mockResolvedValue([{ event_id: 9, rec_id: "R1", action: "approve", actor: "approver1", at: "2025-05-14T10:00:00Z", hash: "abcdef0123456789" }]);
  vi.spyOn(votesApi, "policy").mockResolvedValue(stored as never);
  vi.spyOn(votesApi, "catalogue").mockResolvedValue({ categories: ["board", "social"], issues: [
    { issue_id: "board.attendance", category: "board", title: "Attendance" }, { issue_id: "board.overboarding", category: "board", title: "Overboarding" },
    { issue_id: "social.shareholder_proposals", category: "social", title: "Social shareholder proposals" }] });
  return render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><WithPanel>{ui}</WithPanel></MemoryRouter></QueryClientProvider>);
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
  it("shows the four figures on the screens under More", async () => {
    mount(<ProxyBeacon sub="shadow" search="" />);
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
    mount(<ProxyBeacon sub="policy" search="?view=guidelines" />);
    expect(await screen.findByText(/Version 0 · active · bundled draft\. 3 positions, 2 checked automatically\. Illustrative draft/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "60" } });
    expect(await screen.findByText("min_attendance_pct 75 → Fires: against")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "What-If Simulator" }));
    expect(await screen.findByText("Thresholds")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Guidelines & backtest/i }));
    expect((await screen.findAllByText("House voting guidelines")).length).toBeGreaterThan(0);
  });

  it("activation needs an approver other than the saver", async () => {
    const versions = [{ version: 0, note: "", created_by: "system", created_at: null }, { version: 1, note: "", created_by: "analyst1", created_at: "2025-05-01T00:00:00Z" }];
    mount(<ProxyBeacon sub="policy" search="?view=guidelines" />, ME, check(), policy({ versions }));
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
    await openDisagreement();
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

describe("votes api and downloads", () => {
  it("calls every slice 4 route with the right path and sends the body", async () => {
    const seen: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (req: Request) => {
      const url = new URL(req.url);
      seen.push(`${req.method} ${url.pathname}${url.search}`);
      const csv = url.pathname.endsWith(".csv");
      return new Response(csv ? "a,b" : url.pathname.endsWith(".json") ? "[]" : "{}", { status: 200, headers: { "content-type": csv ? "text/plain" : "application/json" } });
    }));
    await votesApi.check("M1", "ISS");
    await votesApi.check(null);
    await votesApi.readiness();
    await votesApi.significant();
    await votesApi.providers();
    await votesApi.npxCoverage();
    await votesApi.auditEvents();
    await votesApi.verifyAudit();
    await votesApi.ruleCheck("board.independence", 45);
    await votesApi.preview(GUIDELINES);
    await votesApi.proposeClass({ item_id: "M1-1", source: "npx", class: "timing", reason: "x", fact_id: null, document_id: null, page: null });
    await votesApi.decideClass("M1-1", { source: "npx", class: "timing", reason: "x" });
    await votesApi.policy();
    await votesApi.saveVersion(GUIDELINES);
    await votesApi.activate(1);
    expect(await votesApi.exportText("export.csv", "M1")).toBe("a,b");
    expect(await votesApi.exportText("significant-votes.json")).toBe("[]");
    vi.unstubAllGlobals();
    expect(seen).toContain("GET /api/stewardship/voting/check?meeting_id=M1&source=ISS");
    expect(seen).toContain("GET /api/stewardship/voting/rule-check?issue_id=board.independence&value=45");
    expect(seen).toContain("POST /api/stewardship/policies/voting_guidelines/activate");
    expect(seen).toContain("GET /api/stewardship/voting/export.csv?meeting_id=M1");
  });

  it("refuses an export the server refused", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 404, headers: { "content-type": "text/plain" } })));
    await expect(votesApi.exportText("export.csv", "M1")).rejects.toThrow("404");
    vi.unstubAllGlobals();
  });

  it("saves and opens a text through an object URL", () => {
    vi.useFakeTimers();
    const create = vi.fn(() => "blob:x");
    const revoke = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const open = vi.spyOn(window, "open").mockImplementation(() => null);
    saveText("a", "text/csv", "d.csv");
    openText("b", "application/json");
    vi.runAllTimers();
    expect(click).toHaveBeenCalledOnce();
    expect(open).toHaveBeenCalledWith("blob:x", "_blank");
    expect(revoke).toHaveBeenCalledTimes(2);
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });
});

/** The list row of one position, found by its id inside the guidelines (the live check's options carry the ids too). */
async function positionRow(issueId: string): Promise<HTMLElement> {
  const table = await screen.findByRole("table", { name: "House voting guidelines" });
  return (await within(table).findByText(issueId)).closest("tr") as HTMLElement;
}

/** The panel (the harness's `aside`) of the position whose row was clicked. */
const panelOf = () => screen.getByRole("complementary", { name: "Panel" });

/** The first disagreement row of the Shadow page; a click opens it in the panel. */
const openDisagreement = async () => { fireEvent.click(await waitFor(() => { const r = document.querySelector("tr[data-row]"); if (!r) throw new Error("no row"); return r; })); };

describe("Policy and backtest actions", () => {
  const two = [{ version: 0, note: "", created_by: "system", created_at: null }, { version: 1, note: "", created_by: "analyst1", created_at: "2025-05-01T00:00:00Z" }];

  it("edits a parameter, previews the change and saves a version", async () => {
    const preview = vi.spyOn(votesApi, "preview").mockResolvedValue({ changed: [{ item_id: "M1-4", company_name: "Test Corp", item_number: "4", description: "Ratify", from: "for", to: "against", issue_ids: ["board.attendance"] }], unchanged: 6 });
    const save = vi.spyOn(votesApi, "saveVersion").mockResolvedValue({ version: 1 });
    mount(<ProxyBeacon sub="policy" search="?view=guidelines" />);
    const row = (await positionRow("board.attendance"));
    fireEvent.click(row);
    fireEvent.change(within(panelOf()).getByLabelText("min_attendance_pct"), { target: { value: "65" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText("Test Corp, item 4: for → against, board.attendance")).toBeTruthy();
    expect(preview.mock.calls[0][0].positions[0].parameters).toEqual({ min_attendance_pct: 65 });
    fireEvent.change(within(panelOf()).getByLabelText("min_attendance_pct"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as version" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    expect(save.mock.calls[0][0].positions[0].parameters).toEqual({ min_attendance_pct: null });
  });

  it("types checkbox and text parameters by the active version, and a viewer cannot edit", async () => {
    const g: Guidelines = { positions: [{ issue_id: "board.overboarding", action: "against", vote_target: "t", parameters: { flag: true, note: "x", list: [1] }, rationale: "r" }] };
    mount(<ProxyBeacon sub="policy" search="?view=guidelines" />, ME, check(), policy({ active: g }));
    const row = await positionRow("board.overboarding");
    fireEvent.click(row);
    const panel = panelOf();
    expect((within(panel).getByLabelText("flag") as HTMLInputElement).checked).toBe(true);
    fireEvent.click(within(panel).getByLabelText("flag"));
    expect((within(panel).getByLabelText("note") as HTMLInputElement).readOnly).toBe(true);
    expect((within(panel).getByLabelText("list") as HTMLInputElement).value).toBe("[1]");
    cleanup();
    mount(<ProxyBeacon sub="policy" search="?view=guidelines" />, { user_id: "viewer1", name: "viewer1", role: "viewer" as never });
    await positionRow("board.overboarding").catch(() => null);
    await screen.findByText(/^Version 0 · active/);
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("an approver other than the saver activates a version, and an activated version drops the draft sentence", async () => {
    const activate = vi.spyOn(votesApi, "activate").mockResolvedValue({} as never);
    mount(<ProxyBeacon sub="policy" search="?view=guidelines" />, { user_id: "approver2", name: "approver2", role: "approver" }, check(), policy({ versions: two }));
    fireEvent.click(await screen.findByRole("button", { name: "Activate" }));
    await waitFor(() => expect(activate).toHaveBeenCalledWith(1));
    cleanup();
    mount(<ProxyBeacon sub="policy" search="?view=guidelines" />, ME, check(), policy({ active_version: 1, versions: two, activations: [{ version: 1, approved_by: "approver2", approved_at: "2025-05-02T00:00:00Z" }] }));
    expect(await screen.findByText("Version 1 · active · activated by approver2. 3 positions, 2 checked automatically.")).toBeTruthy();
  });

  it("shows a skipped live check and a refused one", async () => {
    vi.spyOn(votesApi, "ruleCheck").mockResolvedValueOnce({ issue_id: "board.attendance", parameter: "min_attendance_pct", limit: null, fires: null }).mockRejectedValueOnce(new Error("422: No numeric check"));
    mount(<ProxyBeacon sub="policy" search="?view=guidelines" />);
    await screen.findByText(/^Version 0 · active/);
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "1" } });
    expect(await screen.findByText("min_attendance_pct not set → Skipped")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "2" } });
    expect(await screen.findByText("No numeric check")).toBeTruthy();
  });
});

describe("Shadow and audit actions", () => {
  const rec = { rec_id: "R1", item_id: "M1-1", meeting_id: "M1", trace: [{ issue_id: "board.independence", outcome: "fired", reason: "", fact_ids: ["F1"] }] };
  const detail = { meeting_id: "M1", items: [{ item_id: "M1-1", recommendation: rec }], facts: [{ fact_id: "F1", fact_key: "board_independence_pct", document_id: "D1", page: 12 }] };
  const long = "x".repeat(25);

  it("an analyst proposes a class with the evidence of the item", async () => {
    vi.spyOn(votesApi, "meeting").mockResolvedValue(detail as never);
    const propose = vi.spyOn(votesApi, "proposeClass").mockResolvedValue({} as never);
    mount(<ProxyBeacon sub="shadow" search="?meeting=M1" />);
    await openDisagreement();
    fireEvent.click(await screen.findByRole("button", { name: "Propose class" }));
    const submit = screen.getByRole("button", { name: "Propose" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Class"), { target: { value: "policy_difference" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: long } });
    await screen.findByRole("option", { name: /board_independence_pct · page 12/ });
    fireEvent.change(screen.getByLabelText("Evidence"), { target: { value: "F1" } });
    fireEvent.click(submit);
    await waitFor(() => expect(propose).toHaveBeenCalledWith({ item_id: "M1-1", source: "npx", class: "policy_difference", reason: long, fact_id: "F1", document_id: "D1", page: 12 }));
  });

  it("an approver other than the proposer decides, and a decided class reads in ink", async () => {
    const decide = vi.spyOn(votesApi, "decideClass").mockResolvedValue({} as never);
    const proposed = check({ disagreements: [disagreement({ class_status: "proposed", proposed_class: "policy_difference", proposed_by: "analyst1" })] });
    mount(<ProxyBeacon sub="shadow" search="?meeting=M1" />, { user_id: "approver2", name: "approver2", role: "approver" }, proposed);
    expect(await screen.findByText("Proposed: Policy difference by analyst1")).toBeTruthy();
    await openDisagreement();
    fireEvent.click(screen.getByRole("button", { name: "Decide" }));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: long } });
    fireEvent.click(screen.getAllByRole("button", { name: "Decide" })[0]);
    await waitFor(() => expect(decide).toHaveBeenCalledWith("M1-1", { source: "npx", class: "policy_difference", reason: long }));
    cleanup();
    mount(<ProxyBeacon sub="shadow" search="" />, ME, check({ disagreements: [disagreement({ class_status: "decided", class: "factual_error", decided_by: "approver2" })] }));
    expect(await screen.findByText("Factual error · decided by approver2")).toBeTruthy();
  });

  it("lists a provider section, downloads the CSV and opens the JSON, and verifies the chain", async () => {
    vi.spyOn(votesApi, "providers").mockResolvedValue(["ISS"]);
    vi.spyOn(votesApi, "exportText").mockResolvedValue("a,b");
    vi.spyOn(votesApi, "verifyAudit").mockResolvedValueOnce({ valid: true, events: 3, broken_event_ids: [] }).mockResolvedValueOnce({ valid: false, events: 3, broken_event_ids: [2, 3] });
    const open = vi.spyOn(window, "open").mockImplementation(() => null);
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    mount(<ProxyBeacon sub="shadow" search="?meeting=M1" />);
    expect(await screen.findByText("Against ISS recommendations")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Export decisions (CSV)" }));
    fireEvent.click(screen.getByRole("button", { name: "Significant votes (JSON)" }));
    await waitFor(() => expect(open).toHaveBeenCalledWith("blob:x", "_blank"));
    fireEvent.click(screen.getByRole("button", { name: "Verify chain" }));
    expect(await screen.findByText("Valid · 3 events · no broken links")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Verify chain" }));
    expect(await screen.findByText("Broken at event 2, 3")).toBeTruthy();
    vi.unstubAllGlobals();
  });

  it("says when an export failed", async () => {
    vi.spyOn(votesApi, "exportText").mockRejectedValue(new Error("404: export failed"));
    mount(<ProxyBeacon sub="shadow" search="?meeting=M1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Significant votes (JSON)" }));
    expect(await screen.findByText("404: export failed")).toBeTruthy();
  });
});

describe("What-If Simulator edge cases", () => {
  it("starts a slider with no active value at its minimum and resets", async () => {
    const g: Guidelines = { positions: [{ issue_id: "board.attendance", action: "against", vote_target: "t", parameters: { min_attendance_pct: null }, rationale: "r" }] };
    const preview = vi.spyOn(votesApi, "preview").mockResolvedValue({ changed: [], unchanged: 1 });
    mount(<WhatIf />, ME, check(), policy({ active: g }));
    expect(await screen.findByText("No recommendation changes with these thresholds.")).toBeTruthy();
    expect(screen.getAllByText("Active version: not set").length).toBeGreaterThan(0);
    fireEvent.change(screen.getByLabelText("Min attendance, %"), { target: { value: "70" } });
    await waitFor(() => expect(preview).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole("button", { name: "Reset to active version" }));
    await waitFor(() => expect(preview).toHaveBeenCalledTimes(3));
  });
});
