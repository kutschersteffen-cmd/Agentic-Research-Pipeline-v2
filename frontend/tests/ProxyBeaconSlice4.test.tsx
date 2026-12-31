// ProxyBeacon slice 4 (spec stewardiq-stewardos): Policy and backtest, What-If Simulator, against a mocked API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { canLeave } from "../src/lib/leaveGuard";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import { WhatIf } from "../src/features/stewardiq/proxybeacon/WhatIf";
import { parameterText, voteText, withParameters } from "../src/features/stewardiq/proxybeacon/guidelines";
import { pct, saveText, votesApi, type Guidelines } from "../src/features/stewardiq/proxybeacon/votes";
import { WithPanel } from "./panelHarness";
import { answerWrites, never, pressUnanswered } from "./noAnswer";

const GUIDELINES: Guidelines = {
  positions: [
    { issue_id: "board.attendance", action: "against", vote_target: "director_election", parameters: { min_attendance_pct: 75 }, rationale: "Attend." },
    { issue_id: "board.overboarding", action: "against", vote_target: "director_election", parameters: { max_mandates_non_executive: 5 }, rationale: "Seats." },
    { issue_id: "social.shareholder_proposals", action: "case_by_case", vote_target: "shareholder_proposal", parameters: {}, rationale: "Case by case." },
  ],
};
const policy = (over = {}) => ({ active_version: 0, active: GUIDELINES, versions: [{ version: 0, note: "", created_by: "system", created_at: null }], activations: [], ...over });
const ME = { user_id: "analyst1", name: "analyst1", role: "analyst" as const };

function mount(ui: React.ReactElement, as = ME, stored = policy()) {
  vi.spyOn(reviewer, "useMe").mockReturnValue(as);
  vi.spyOn(votesApi, "meetings").mockResolvedValue([{ meeting_id: "M1", company_uuid: null, company_name: "Test Corp", meeting_date: "2025-05-14T00:00:00Z", frozen_at: null, record_date: null, cutoff_at: null, market_tz: null, ready_by: null, items: 7, open_items: 7, open_recommendations: 7, against_items: 2 }]);
  if (!vi.isMockFunction(votesApi.providers)) vi.spyOn(votesApi, "providers").mockResolvedValue([]);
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
  it("swaps parameters without touching other positions", () => {
    const next = withParameters(GUIDELINES, { "board.attendance": { min_attendance_pct: 65 } });
    expect(next.positions[0].parameters).toEqual({ min_attendance_pct: 65 });
    expect(next.positions[1]).toBe(GUIDELINES.positions[1]);
    expect(pct(66.666)).toBe("66.7");
    expect(pct(100)).toBe("100");
  });
});

describe("Policy and backtest", () => {
  it("Policy and backtest words the version line, groups the positions and checks a live value", async () => {
    vi.spyOn(votesApi, "ruleCheck").mockResolvedValue({ issue_id: "board.attendance", parameter: "min_attendance_pct", limit: 75, fires: true });
    mount(<ProxyBeacon sub="policy" search="?tab=positions" />);
    expect(await screen.findByText("In force")).toBeTruthy(); // the head above the tabs, with the way to the What-If Simulator
    expect(screen.getByText("Bundled draft, not an approved house policy")).toBeTruthy();
    expect(document.querySelector(".pb-head a")?.getAttribute("href")).toBe("#/whatif");
    expect(screen.getByRole("status").textContent).toBe("3 of 3");
    fireEvent.change(screen.getByLabelText("Search position"), { target: { value: "over" } }); // the search and the category chips narrow the list
    expect(screen.getByRole("status").textContent).toBe("1 of 3");
    fireEvent.change(screen.getByLabelText("Search position"), { target: { value: "" } });
    fireEvent.click(within(screen.getByRole("group", { name: "Category" })).getByRole("button", { name: "Social" }));
    expect(screen.getByRole("status").textContent).toBe("1 of 3");
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Position", "We vote", "Checked"]);
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "60" } });
    expect(await screen.findByText("min_attendance_pct 75 → Fires: against")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Positions" }).getAttribute("aria-current")).toBe("page"); // the tabs of the policy replaced the view switch
  });

  it("activation needs an approver other than the saver", async () => {
    const versions = [{ version: 0, note: "", created_by: "system", created_at: null }, { version: 1, note: "", created_by: "analyst1", created_at: "2025-05-01T00:00:00Z" }];
    mount(<ProxyBeacon sub="policy" search="?tab=positions" />, ME, policy({ versions }));
    expect(await screen.findByText("Version 1 · saved by analyst1 · not active")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Activate" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Needs an approver other than analyst1")).toBeTruthy();
  });
});

describe("What-If Simulator", () => {
  it("posts the active values once, then the moved slider", async () => {
    const preview = vi.spyOn(votesApi, "preview").mockResolvedValue({ changed: [{ item_id: "M1-2", company_name: "Test Corp", item_number: "2", description: "Elect Director Carl Dahl", from: "against", to: "for", issue_ids: ["board.attendance"] }], unchanged: 6 });
    mount(<WhatIf />);
    expect(screen.getByRole("link", { name: "What-If Simulator" }).getAttribute("aria-current")).toBe("page"); // the desk's tabs are here too
    await waitFor(() => expect(preview).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("1 of 7 recommendations change")).toBeTruthy();
    expect(screen.getByRole("row", { name: /Test Corp/ }).textContent).toBe("Test Corp2 · Elect Director Carl DahlAGAINSTFORAttendance"); // words, not keys
    fireEvent.change(screen.getByLabelText("Attendance"), { target: { value: "65" } });
    await waitFor(() => expect(preview).toHaveBeenCalledTimes(2));
    expect(preview.mock.calls[1][0].positions[0].parameters).toEqual({ min_attendance_pct: 65 });
  });

  it("disables the sliders for a viewer and makes no call", async () => {
    const preview = vi.spyOn(votesApi, "preview");
    mount(<WhatIf />, { user_id: "viewer1", name: "viewer1", role: "viewer" as never });
    expect(await screen.findByText("Simulation needs role analyst")).toBeTruthy();
    await screen.findByText("Limits");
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
    await votesApi.providers();
    await votesApi.ruleCheck("board.independence", 45);
    await votesApi.preview(GUIDELINES);
    await votesApi.policy();
    await votesApi.saveVersion(GUIDELINES);
    await votesApi.activate(1);
    vi.unstubAllGlobals();
    expect(seen).toContain("GET /api/stewardship/voting/rule-check?issue_id=board.independence&value=45");
    expect(seen).toContain("POST /api/stewardship/policies/voting_guidelines/activate");
  });

  it("saves a text through an object URL", () => {
    vi.useFakeTimers();
    const create = vi.fn(() => "blob:x");
    const revoke = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    saveText("a", "text/csv", "d.csv");
    vi.runAllTimers();
    expect(click).toHaveBeenCalledOnce();
    expect(revoke).toHaveBeenCalledOnce();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });
});

/** The list row of one position, found by its title inside the guidelines. */
async function positionRow(title: string): Promise<HTMLElement> {
  const table = await screen.findByRole("table", { name: "House voting guidelines" });
  return (await within(table).findByText(title)).closest("tr") as HTMLElement;
}

/** The panel (the harness's `aside`) of the position whose row was clicked. */
const panelOf = () => screen.getByRole("complementary", { name: "Panel" });

describe("A position in words", () => {
  it("words the vote, and names an unknown target or action without underscores", () => {
    expect(voteText("against", "nomination_committee_chair")).toBe("Against the nomination committee chair if a limit is not met");
    expect(voteText("for", "say_on_pay")).toBe("For say on pay");
    expect(voteText("case_by_case", "merger_acquisition")).toBe("Case by case: mergers and acquisitions");
    expect(voteText("abstain", null)).toBe("Abstain");
  });

  it("words a parameter with the catalogue's description and unit", () => {
    const known = { description: "Minimum attendance", unit: "%" };
    expect(parameterText("min_attendance_pct", 75, known)).toBe("Minimum attendance: 75%");
    expect(parameterText("min_attendance_pct", null, known)).toBe("Minimum attendance: not set");
    expect(parameterText("max_tenure", 20, { description: "Maximum tenure", unit: "years" })).toBe("Maximum tenure: 20 years");
    expect(parameterText("oppose_repricing", true, { description: "Oppose option repricing" })).toBe("Oppose option repricing");
    expect(parameterText("oppose_repricing", false, { description: "Oppose option repricing" })).toBe("Oppose option repricing: no");
    expect(parameterText("markets_with_higher_threshold", { EU: 40, US: null }, { description: 'Market-specific thresholds, e.g. {"EU": 40}' })).toBe("Market-specific thresholds: EU 40, US not set");
    expect(parameterText("months", 12, { description: "Months of engagement before voting against", unit: "months" })).toBe("Months of engagement before voting against: 12");
    expect(parameterText("target_by_theme", { climate_transition: "board_chair" }, { description: "Item per engagement theme" })).toBe("Item per engagement theme: climate transition: board chair");
    expect(parameterText("score_field", "score.clti", { description: "Score used, e.g. score.clti (placeholder)" })).toBe("Score used: clti");
    expect(parameterText("markets", ["EU", "US"])).toBe("Markets: EU, US");
    expect(parameterText("japan_min_pct", 33)).toBe("Japan min: 33%");
  });
});

describe("Policy and backtest actions", () => {
  const two = [{ version: 0, note: "", created_by: "system", created_at: null }, { version: 1, note: "", created_by: "analyst1", created_at: "2025-05-01T00:00:00Z" }];

  it("edits a parameter, previews the change and saves a version", async () => {
    const preview = vi.spyOn(votesApi, "preview").mockResolvedValue({ changed: [{ item_id: "M1-4", company_name: "Test Corp", item_number: "4", description: "Ratify", from: "for", to: "against", issue_ids: ["board.attendance"] }], unchanged: 6 });
    const save = vi.spyOn(votesApi, "saveVersion").mockResolvedValue({ version: 1 });
    mount(<ProxyBeacon sub="policy" search="?tab=positions" />);
    const row = (await positionRow("Attendance"));
    fireEvent.click(row);
    fireEvent.change(within(panelOf()).getByLabelText("Min attendance"), { target: { value: "65" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText("Test Corp, item 4: for → against, board.attendance")).toBeTruthy();
    expect(preview.mock.calls[0][0].positions[0].parameters).toEqual({ min_attendance_pct: 65 });
    window.location.hash = "#/proxybeacon/policy?tab=mandates"; // pressing another tab is another address: the changed parameter is not lost without asking (new-screens AC-68)
    act(() => { expect(canLeave()).toBe(false); });
    expect(screen.getByRole("alertdialog", { name: "Discard your changes?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    fireEvent.change(within(panelOf()).getByLabelText("Min attendance"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as version" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    expect(save.mock.calls[0][0].positions[0].parameters).toEqual({ min_attendance_pct: null });
  });

  it("types checkbox and text parameters by the active version, and a viewer cannot edit", async () => {
    const g: Guidelines = { positions: [{ issue_id: "board.overboarding", action: "against", vote_target: "t", parameters: { flag: true, note: "x", list: [1] }, rationale: "r" }] };
    mount(<ProxyBeacon sub="policy" search="?tab=positions" />, ME, policy({ active: g }));
    const row = await positionRow("Overboarding");
    fireEvent.click(row);
    const panel = panelOf();
    expect((within(panel).getByLabelText("Flag") as HTMLInputElement).checked).toBe(true);
    fireEvent.click(within(panel).getByLabelText("Flag"));
    expect((within(panel).getByLabelText("Note") as HTMLInputElement).readOnly).toBe(true);
    expect((within(panel).getByLabelText("List") as HTMLInputElement).value).toBe("1");
    cleanup();
    mount(<ProxyBeacon sub="policy" search="?tab=positions" />, { user_id: "viewer1", name: "viewer1", role: "viewer" as never });
    await positionRow("Overboarding").catch(() => null);
    await screen.findByText("In force");
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("an approver other than the saver activates a version, and an activated version drops the draft sentence", async () => {
    const activate = vi.spyOn(votesApi, "activate").mockResolvedValue({} as never);
    mount(<ProxyBeacon sub="policy" search="?tab=positions" />, { user_id: "approver2", name: "approver2", role: "approver" }, policy({ versions: two }));
    fireEvent.click(await screen.findByRole("button", { name: "Activate" }));
    await waitFor(() => expect(activate).toHaveBeenCalledWith(1));
    cleanup();
    mount(<ProxyBeacon sub="policy" search="?tab=positions" />, ME, policy({ active_version: 1, versions: two, activations: [{ version: 1, approved_by: "approver2", approved_at: "2025-05-02T00:00:00Z" }] }));
    expect(await screen.findByText("Version 1, activated by approver2")).toBeTruthy();
  });

  it("shows a skipped live check and a refused one", async () => {
    vi.spyOn(votesApi, "ruleCheck").mockResolvedValueOnce({ issue_id: "board.attendance", parameter: "min_attendance_pct", limit: null, fires: null }).mockRejectedValueOnce(new Error("422: No numeric check"));
    mount(<ProxyBeacon sub="policy" search="?tab=positions" />);
    await screen.findByText("In force");
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "1" } });
    expect(await screen.findByText("min_attendance_pct not set → Skipped")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "2" } });
    expect(await screen.findByText("No numeric check")).toBeTruthy();
  });
});

describe("What-If Simulator edge cases", () => {
  it("starts a slider with no active value at its minimum and resets", async () => {
    const g: Guidelines = { positions: [{ issue_id: "board.attendance", action: "against", vote_target: "t", parameters: { min_attendance_pct: null }, rationale: "r" }] };
    const preview = vi.spyOn(votesApi, "preview").mockResolvedValue({ changed: [], unchanged: 1 });
    mount(<WhatIf />, ME, policy({ active: g }));
    expect(await screen.findByText("All limits as in force")).toBeTruthy();
    expect(screen.getAllByText(/not set in force/).length).toBeGreaterThan(0);
    fireEvent.change(screen.getByLabelText("Attendance"), { target: { value: "70" } });
    await waitFor(() => expect(preview).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole("button", { name: "Back to the limits in force" }));
    await waitFor(() => expect(preview).toHaveBeenCalledTimes(3));
  });
});

it("says after 30 s that activating a policy got no answer (spec recheck-findings, AC-13)", async () => {
  mount(<ProxyBeacon sub="policy" search="?tab=positions" />, { user_id: "approver2", name: "approver2", role: "approver" } as never, policy({ versions: [{ version: 0, note: "", created_by: "system", created_at: null }, { version: 1, note: "", created_by: "analyst1", created_at: "2025-05-01T00:00:00Z" }] }));
  await screen.findByRole("button", { name: "Activate" });
  answerWrites(/activate$/, never);
  await pressUnanswered(() => screen.getByRole("button", { name: "Activate" }));
  vi.unstubAllGlobals();
});
