// Proxy Desk (spec proxy-desk, slice 4): policies, their limits, release and backtest, against a mocked API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { limitRows, policiesApi, type PolicyComparison, type VotingPolicy } from "../src/features/stewardiq/proxybeacon/policies";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import { reviewsApi, type Correction } from "../src/features/stewardiq/proxybeacon/reviews";
import { votesApi, type Guidelines, type Rule } from "../src/features/stewardiq/proxybeacon/votes";
import { WithPanel } from "./panelHarness";

const rule = (issue_id: string, fact: string, op: string, param: string): Rule =>
  ({ rule_id: issue_id, issue_id, level: "house", kinds: ["director_election"], fires_if: { fact, op, value: { param } }, result: "against", rationale: "r" });
const HOUSE: Guidelines = {
  positions: [
    { issue_id: "board.attendance", action: "against", vote_target: "d", parameters: { min_attendance_pct: 75 }, rationale: "r" },
    { issue_id: "own.issue", action: "against", vote_target: "d", parameters: { deep: { max: 4 }, unset: null }, rationale: "r" },
  ],
  rules: [rule("board.attendance", "attendance_pct", "<", "min_attendance_pct"), { ...rule("own.issue", "mandates", ">", "deep.max"), rationale: "Too many" }, rule("own.issue", "mandates", ">", "unset")],
  tests: [],
};
const STRICT: Guidelines = { ...HOUSE, positions: [{ ...HOUSE.positions[0], parameters: { min_attendance_pct: 90 } }, HOUSE.positions[1]], rules: [...HOUSE.rules!, { ...rule("x", "mandates", ">", "none"), rule_id: "own.rule", rationale: "New one" }] };
const numbers = { version: 1, for: 0, against: 3, abstain: 0, refer: 20, decided: 3, compared: 3, agree: 3, comparison_id: "vcmp_1", compared_with: "own" as const, provider: null };
const house: VotingPolicy = { version: 1, name: "House policy", status: "active", author: "approver1", created_at: null, changed_limits: [], numbers };
const strict: VotingPolicy = { version: 2, name: "Strict board", status: "own", author: "analyst1", created_at: "2026-12-22T10:00:00Z", numbers: null, changed_limits: [{ issue_id: "board.attendance", parameter: "min_attendance_pct", house: 75, value: 90 }] };
const comparison = (over: Partial<PolicyComparison> = {}): PolicyComparison => ({
  comparison_id: "vcmp_1", status: "done", requested: [1, 2], against: "own", provider: null, with_corrections: false, created_by: "analyst1", created_at: "2026-12-22T10:00:00Z", error: null,
  versions: [{ ...numbers }, { version: 2, for: 1, against: 5, abstain: 1, refer: 16, decided: 7, compared: 6, agree: 4 }],
  items: [
    { item_id: "I1", meeting_id: "M1", description: "Elect Anna Berg", company_name: "Test Corp", meeting_date: "2026-05-14", directions: { "1": "refer", "2": "against" }, vote: "for" },
    { item_id: "I2", meeting_id: "M1", description: "Ratify the auditor", company_name: "Test Corp", meeting_date: "2026-05-14", directions: { "1": "against", "2": "against" }, vote: null },
  ],
  items_total: 23, years: [{ year: 2026, own_items: 34657, researched_items: 23 }, { year: 2025, own_items: 35484, researched_items: 0 }], left_out: 0, ...over,
});

function Where() {
  const l = useLocation();
  return <output aria-label="address">{l.pathname + l.search}</output>;
}
function Desk() {
  const l = useLocation();
  return <ProxyBeacon sub={l.pathname.split("/")[2]} search={l.search} />;
}
let api: Record<"save" | "release" | "compare" | "latest" | "list", ReturnType<typeof vi.fn>>;
function mount(address = "/proxybeacon/policy", role: "analyst" | "viewer" | "approver" = "analyst", approves_own = false) {
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u1", name: "u1", role, approves_own });
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[address]}><WithPanel><Desk /></WithPanel><Where /></MemoryRouter></QueryClientProvider>);
}
const at = () => screen.getByLabelText("address").textContent;
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
beforeEach(() => {
  api = {
    list: vi.spyOn(policiesApi, "list").mockResolvedValue([house, strict]) as never,
    latest: vi.spyOn(policiesApi, "latest").mockResolvedValue(comparison()) as never,
    save: vi.spyOn(policiesApi, "save").mockResolvedValue(3) as never,
    release: vi.spyOn(policiesApi, "release").mockResolvedValue({ backtest_id: "vbt_1" }) as never,
    compare: vi.spyOn(policiesApi, "compare").mockResolvedValue({ comparison_id: "vcmp_2" }) as never,
  };
  vi.spyOn(reviewsApi, "corrections").mockResolvedValue([]);
  vi.spyOn(votesApi, "version").mockImplementation((v) => Promise.resolve(v === 1 ? HOUSE : STRICT));
  vi.spyOn(votesApi, "providers").mockResolvedValue(["ISS"]);
  vi.spyOn(votesApi, "rulesCheck").mockResolvedValue({ errors: [], tests: [], untested: [] } as never);
  vi.spyOn(votesApi, "rulesFacts").mockResolvedValue([{ key: "mandates", type: "number", level: "director", unit: null }] as never);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Policies", () => {
  it("tells the dev sign-in, which works alone, that it releases its own policy", async () => {
    api.list.mockResolvedValue([house, { ...strict, status: "waiting" }]);
    mount("/proxybeacon/policy", "approver", true);
    expect(await screen.findByText("Waiting for your release")).toBeTruthy();
    expect(screen.getByText(/test them before you release one\./)).toBeTruthy();
    cleanup();
    mount("/proxybeacon/policy?version=2", "approver", true);
    expect(await screen.findByText(/^Release it in the/)).toBeTruthy();
    expect(screen.queryByText(/second person/)).toBeNull();
  });

  it("names the limits in words and leaves out what is no number", () => {
    expect(limitRows(HOUSE).map((r) => [r.name, r.does, r.value, r.unit])).toEqual([["Attendance", "Against a director who attended less", 75, "%"], ["Own, issue", "Too many", 4, ""]]);
  });

  it("lists the house policy and own ones with their numbers", async () => {
    mount();
    const rows = within(await screen.findByRole("region", { name: "Policies" })).getAllByRole("row").slice(1).map((r) => [...r.querySelectorAll("td")].map((d) => d.textContent));
    expect(rows).toEqual([["House policy", "Active, version 1", "0", "3", "20", "–", "Open"], ["Strict board", "Own policy, version 2", "–", "–", "–", "1", "Edit"]]);
    expect(screen.getByText("Counts on the 23 items with finished research.")).toBeTruthy();
    click("Edit Strict board");
    expect(at()).toBe("/proxybeacon/policy?version=2");
  });

  it("creates a policy, and asks for a name that is free", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "New policy" }));
    click("Create policy");
    expect(screen.getByRole("alert").textContent).toBe("Give the policy a name.");
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "strict BOARD " } });
    click("Create policy");
    expect(screen.getByRole("alert").textContent).toBe("A policy with this name exists. Choose another name.");
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: " Strict pay " } });
    fireEvent.change(screen.getByLabelText("Start from"), { target: { value: "2" } });
    click("Create policy");
    await waitFor(() => expect(at()).toBe("/proxybeacon/policy?version=3"));
    expect(api.save.mock.calls[0][0]).toEqual({ name: "Strict pay", from_version: 2, limits: {} });
    expect(await screen.findByText(/Version 3 is not in use any more/)).toBeTruthy(); // the mocked list has no version 3
  });

  it("shows the house policy read-only and copies it", async () => {
    mount("/proxybeacon/policy?version=1");
    expect(await screen.findByText("The house policy is read-only here. Copy it to try other limits.")).toBeTruthy();
    expect(screen.queryByRole("textbox")).toBeNull();
    click("Copy as own policy");
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("House policy, copy");
  });

  it("changes a limit, shows the house value and saves before the backtest", async () => {
    mount("/proxybeacon/policy?version=2");
    const field = async () => (await screen.findByLabelText("Attendance")) as HTMLInputElement;
    expect(screen.queryByText("House: 75") ?? (await screen.findByText("House: 75"))).toBeTruthy();
    expect(screen.getByText("New rule")).toBeTruthy();
    fireEvent.change(await field(), { target: { value: "lots" } });
    fireEvent.blur(await field());
    expect(screen.getByText(/Enter a number/)).toBeTruthy();
    expect((await field()).value).toBe("90");
    fireEvent.change(await field(), { target: { value: "92,5" } });
    fireEvent.keyDown(await field(), { key: "Enter" });
    expect(screen.getByText("Draft, not saved")).toBeTruthy();
    fireEvent.change(await field(), { target: { value: "90" } });
    fireEvent.blur(await field());
    expect(screen.queryByText("Draft, not saved")).toBeNull();
    fireEvent.change(await field(), { target: { value: "95" } });
    fireEvent.blur(await field());
    click("Backtest");
    await waitFor(() => expect(at()).toBe("/proxybeacon/policy?view=backtest"));
    expect(api.save.mock.calls).toEqual([[{ name: "Strict board", from_version: 2, limits: { "board.attendance": { min_attendance_pct: 95 } } }]]);
    expect(api.compare).not.toHaveBeenCalled(); // saving compares with the house policy itself
  });

  it("compares an unchanged policy with the house policy", async () => {
    mount("/proxybeacon/policy?version=2");
    await screen.findByLabelText("Attendance");
    click("Backtest");
    await waitFor(() => expect(api.compare.mock.calls[0][0]).toEqual({ versions: [1, 2], against: "own", with_corrections: false }));
  });

  it("asks before it sends a policy for release, and says who has to act then", async () => {
    HTMLDialogElement.prototype.showModal = function () { this.open = true; };
    mount("/proxybeacon/policy?version=2");
    await screen.findByLabelText("Attendance");
    click("Save and send for release");
    expect(screen.getByText(/“Strict board” goes out together with its backtest/)).toBeTruthy();
    api.list.mockResolvedValue([house, { ...strict, status: "waiting" }]);
    click("Send for release");
    expect(await screen.findByText("Waiting for a second person")).toBeTruthy();
    expect(api.release.mock.calls).toEqual([[2]]);
    expect((screen.getByRole("button", { name: "Waiting for release" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("link", { name: "Review Queue" }).getAttribute("href")).toBe("#/stewardship/review");
  });

  it("keeps saved limits when only the release is refused", async () => {
    HTMLDialogElement.prototype.showModal = function () { this.open = true; };
    api.release.mockRejectedValue(new Error("422: No meeting has finished research, so there is nothing to test the policy on"));
    mount("/proxybeacon/policy?version=2");
    fireEvent.change(await screen.findByLabelText("Attendance"), { target: { value: "95" } });
    fireEvent.blur(screen.getByLabelText("Attendance"));
    click("Save and send for release");
    click("Send for release");
    await waitFor(() => expect(at()).toBe("/proxybeacon/policy?version=3"));
    expect(api.release.mock.calls).toEqual([[3]]);
  });

  it("names the rules whose tests fail or are missing, with a link to them", async () => {
    vi.spyOn(votesApi, "rulesCheck").mockResolvedValue({ errors: [], tests: [{ rule_id: "board.attendance", name: "n", ok: false, got: "passed" }], untested: [{ rule_id: "own.rule", needs: ["fired"] }] } as never);
    mount("/proxybeacon/policy?version=2");
    expect((await screen.findByText(/cannot be released yet/)).textContent).toContain("A test is missing or fails for: Attendance, Own, rule.");
    expect(screen.getByRole("link", { name: "Open the rule tests" }).getAttribute("href")).toBe("#/proxybeacon/policy?view=rules&version=2");
    expect((screen.getByRole("button", { name: "Save and send for release" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("keeps the changed limits and says so when somebody saved a newer version", async () => {
    api.save.mockRejectedValue(new Error("409: Version 7 of this policy was saved after you opened version 2."));
    mount("/proxybeacon/policy?version=2");
    fireEvent.change(await screen.findByLabelText("Attendance"), { target: { value: "-5" } });
    fireEvent.blur(screen.getByLabelText("Attendance"));
    expect((screen.getByLabelText("Attendance") as HTMLInputElement).value).toBe("90");
    fireEvent.change(screen.getByLabelText("Attendance"), { target: { value: "95" } });
    fireEvent.blur(screen.getByLabelText("Attendance"));
    click("Save");
    expect((await screen.findByRole("alert")).textContent).toContain("Version 7 of this policy was saved");
    expect((screen.getByLabelText("Attendance") as HTMLInputElement).value).toBe("95");
    expect(at()).toBe("/proxybeacon/policy?version=2");
  });

  it("adds a rule and the changed limits as one new version", async () => {
    api.save.mockResolvedValue(4);
    mount("/proxybeacon/policy?version=2");
    fireEvent.change(await screen.findByLabelText("Attendance"), { target: { value: "95" } });
    fireEvent.blur(screen.getByLabelText("Attendance"));
    click("Add rule");
    const panel = within(screen.getByLabelText("Panel"));
    fireEvent.change(await panel.findByLabelText("Rule id"), { target: { value: "audit_chair_seats" } });
    fireEvent.click(panel.getByRole("button", { name: "Add rule" }));
    await waitFor(() => expect(at()).toBe("/proxybeacon/policy?version=4"));
    const [saved, ...more] = api.save.mock.calls.map(([body]) => body);
    expect([saved.from_version, saved.limits, saved.content.rules.at(-1).rule_id, more]).toEqual([2, { "board.attendance": { min_attendance_pct: 95 } }, "audit_chair_seats", []]);
  });

  it("goes back to the version that the rules view has just saved", async () => {
    vi.spyOn(votesApi, "policy").mockResolvedValue({ active_version: 1, active: HOUSE, versions: [{ version: 1 }, { version: 2 }] } as never);
    vi.spyOn(votesApi, "catalogue").mockResolvedValue({ issues: [] } as never);
    vi.spyOn(votesApi, "newestWithRules").mockResolvedValue({ version: 2, content: STRICT });
    vi.spyOn(votesApi, "version").mockImplementation((v) => Promise.resolve(v === 1 ? HOUSE : { ...STRICT, name: "Strict board" }));
    mount("/proxybeacon/policy?view=rules&version=2");
    api.list.mockResolvedValue([house, { ...strict, version: 3 }]);
    fireEvent.click(await screen.findByRole("button", { name: "New rule" }));
    click("Save as version");
    await waitFor(() => expect(at()).toBe("/proxybeacon/policy?view=rules&version=3"));
    click("Back to the policy");
    expect(at()).toBe("/proxybeacon/policy?version=3");
    expect(await screen.findByText("Own policy, version 3")).toBeTruthy();
  });

  it("lets a viewer read only", async () => {
    mount("/proxybeacon/policy?version=2", "viewer");
    expect(await screen.findByText("House: 75")).toBeTruthy();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("button", { name: /release|Add rule|Backtest/ })).toBeNull();
  });

  it("opens the rules and the guidelines behind a policy", async () => {
    vi.spyOn(votesApi, "policy").mockReturnValue(new Promise(() => undefined));
    vi.spyOn(votesApi, "catalogue").mockReturnValue(new Promise(() => undefined));
    mount("/proxybeacon/policy?view=guidelines&version=2");
    click("Back to the policy");
    expect(at()).toBe("/proxybeacon/policy?version=2");
  });
});

describe("Backtest of policies", () => {
  const OPEN = "/proxybeacon/policy?view=backtest";

  it("shows what each policy decides, item by item, and where research is missing", async () => {
    mount(OPEN);
    expect(await screen.findByText("House policy decides 3 of 23 items and agrees with our votes on 3.")).toBeTruthy();
    expect(screen.getByText("Strict board decides 7 of 23 items and agrees with our votes on 4 of 6.")).toBeTruthy();
    const table = within(screen.getByRole("region", { name: "Item by item" }));
    expect(table.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Item", "House policy", "Strict board", "Our vote"]);
    expect(table.getAllByRole("row")).toHaveLength(3);
    click("Only where policies differ");
    expect(table.getAllByRole("row")).toHaveLength(2);
    expect(screen.getByText("Needs research from Argus first")).toBeTruthy();
    expect(screen.getByText("The newest 2 of 23 items.")).toBeTruthy();
  });

  it("runs again with what is chosen", async () => {
    mount(OPEN);
    fireEvent.change(await screen.findByLabelText("Compare with"), { target: { value: "provider:ISS" } });
    await waitFor(() => expect(api.compare.mock.calls[0][0]).toEqual({ versions: [1, 2], against: "provider", provider: "ISS", with_corrections: false }));
    await waitFor(() => expect((screen.getByLabelText("Strict board") as HTMLInputElement).disabled).toBe(false));
    fireEvent.click(screen.getByLabelText("Strict board"));
    await waitFor(() => expect(api.compare.mock.calls[1][0].versions).toEqual([1]));
    await waitFor(() => expect((screen.getByLabelText("Strict board") as HTMLInputElement).disabled).toBe(false));
    fireEvent.click(screen.getByLabelText("Count the open corrections to facts as done"));
    await waitFor(() => expect(api.compare.mock.calls[2][0].with_corrections).toBe(true));
  });

  it("says that it runs, that it failed or that there is none yet", async () => {
    api.latest.mockResolvedValue(comparison({ status: "running" }));
    mount(OPEN);
    expect(await screen.findByText("You can leave this page. The result stays here.")).toBeTruthy();
    cleanup();
    api.latest.mockResolvedValue(comparison({ status: "queued", requested: [1] }));
    mount(OPEN);
    expect((await screen.findByText("Testing 1 policy on every item with finished research…")).className).toContain("loading");
    expect(screen.getByRole("button", { name: "Run again" }).getAttribute("aria-busy")).toBe("true");
    cleanup();
    api.latest.mockResolvedValue(comparison({ status: "failed", error: "boom" }));
    mount(OPEN);
    expect((await screen.findByRole("alert")).textContent).toBe("The backtest failed: boom");
    cleanup();
    api.latest.mockResolvedValue(null);
    mount(OPEN);
    expect(await screen.findByText(/No backtest yet/)).toBeTruthy();
    click("Run backtest");
    await waitFor(() => expect(api.compare.mock.calls[0][0].versions).toEqual([1]));
  });
});

describe("From a correction to a draft", () => {
  it("adds a rule that does not fit to the draft and opens it", async () => { // AC-61a
    const c = { item_id: "M1-1", meeting_id: "M1", company_name: "Test Corp", meeting_date: null, description: "Elect Anna Berg", policy_direction: "against", now: "against", direction: "for", cause: "rule_misfit",
      reason: "Two seats are fine here.", fact_key: null, fact_id: null, director_name: null, rule_id: "board.attendance", by: "u1", at: "2025-05-02T00:00:00Z", status: "new", would_change: null, changes: [] } as unknown as Correction;
    vi.spyOn(reviewsApi, "corrections").mockResolvedValue([c]);
    const draft = vi.spyOn(policiesApi, "draft").mockResolvedValue({} as never);
    api.list.mockResolvedValue([house, { ...strict, version: 5, name: "House policy, draft" }]);
    mount("/proxybeacon/corrections");
    fireEvent.click(await screen.findByRole("button", { name: "Elect Anna Berg" }));
    click("Add to a policy draft");
    await waitFor(() => expect(at()).toBe("/proxybeacon/policy?version=5"));
    expect(draft).toHaveBeenCalledWith("M1-1");
  });
});
