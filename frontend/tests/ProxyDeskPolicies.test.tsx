// Proxy Desk (spec proxy-desk, slice 4): the backtest of policies and the way from a correction to a draft, against a mocked API.
// The policy screen itself is the Voting Policy Engine, tested in ProxyDeskPolicyEngine.test.tsx.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { policiesApi, type PolicyComparison, type VotingPolicy } from "../src/features/stewardiq/proxybeacon/policies";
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
  it("keeps the version when the tabs of a policy change", async () => {
    vi.spyOn(votesApi, "policy").mockReturnValue(new Promise(() => undefined));
    vi.spyOn(votesApi, "catalogue").mockReturnValue(new Promise(() => undefined));
    mount("/proxybeacon/policy?tab=positions&version=2");
    const tabs = within(screen.getByRole("navigation", { name: "Voting Policy Engine" }));
    expect(tabs.getAllByRole("link").map((a) => a.textContent)).toEqual(["Rules", "Positions", "Client mandates", "Season test", "Rule tests"]);
    expect(tabs.getByRole("link", { name: "Positions" }).getAttribute("aria-current")).toBe("page");
    expect(tabs.getByRole("link", { name: "Rules" }).getAttribute("href")).toBe("#/proxybeacon/policy?version=2");
    expect(tabs.getByRole("link", { name: "Rule tests" }).getAttribute("href")).toBe("#/proxybeacon/policy?tab=tests&version=2");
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
