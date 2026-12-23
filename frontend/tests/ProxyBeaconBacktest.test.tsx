// voting-rules-engine slice 3: the Backtest view of the policy screen, against a mocked API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import * as votes from "../src/features/stewardiq/proxybeacon/votes";
import { votesApi, type Backtest, type BacktestBlock } from "../src/features/stewardiq/proxybeacon/votes";
import { WithPanel } from "./panelHarness";

const block = (over: Partial<BacktestBlock> = {}): BacktestBlock => ({
  items: 4, meetings: 1, refer_pct: 25, against_pct: 66.7, changed: 1, changed_companies: 1, directions: { for: 1, against: 2, refer: 1 }, by_kind: {}, conflicts: [],
  vs_votes: { checked: 3, agreement_pct: 66.7 }, vs_provider: null,
  baseline: { items: 4, meetings: 1, refer_pct: 50, against_pct: 33.3, directions: {}, vs_votes: { checked: 3, agreement_pct: 33.3 }, vs_provider: null }, ...over,
});
const RUN: Backtest = {
  backtest_id: "vbt_1", status: "done", version: 1, baseline_version: 0, years: [2025], vote_source: "npx", provider: null, created_by: "analyst1", created_at: "2026-12-22T10:00:00Z",
  error: null, seasons: { "2025": block() }, total: block(), changes_total: 1,
  changes: [{ item_id: "M1-3", company: "Test Corp", season: 2025, kind: "say_on_pay", from: "refer", to: "against", rule_ids: ["pay.a"] }],
};
const VERSIONS = [{ version: 0, note: "", created_by: "system", created_at: null }, { version: 1, note: "", created_by: "analyst1", created_at: "2025-05-01T00:00:00Z" }];
const POLICY = { active_version: 0, active: { positions: [] }, versions: VERSIONS, activations: [] };
const ME = { user_id: "analyst1", name: "analyst1", role: "analyst" as const };

function mount(role: "viewer" | "analyst" = "analyst", list: Backtest[] = []) {
  vi.spyOn(reviewer, "useMe").mockReturnValue({ ...ME, role });
  vi.spyOn(votesApi, "meetings").mockResolvedValue([]);
  vi.spyOn(votesApi, "check").mockResolvedValue({ source: "npx", frozen_meetings: 0, reopened_meetings: 0, policy_versions: [], checked: 0, agreement_pct: null, not_checkable: 0, disagreements: [], by_class: {} } as never);
  vi.spyOn(votesApi, "significant").mockResolvedValue([] as never);
  vi.spyOn(votesApi, "readiness").mockResolvedValue({ meetings: 0, items: 0, ready: 0, ready_pct: null, late: 0, automatic: { items: 0, ready: 0 }, specialist: { items: 0, ready: 0 }, target_pct: 95 });
  vi.spyOn(votesApi, "providers").mockResolvedValue(["Provider A", "Provider B"]);
  vi.spyOn(votesApi, "policy").mockResolvedValue(POLICY as never);
  vi.spyOn(votesApi, "catalogue").mockResolvedValue({ categories: [], issues: [] });
  vi.spyOn(votesApi, "backtests").mockResolvedValue(list as never);
  return render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><WithPanel><ProxyBeacon sub="policy" search="?view=guidelines" /></WithPanel></MemoryRouter></QueryClientProvider>);
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
const open = async () => { fireEvent.click(await screen.findByRole("button", { name: "Backtest" })); };

describe("Backtest view", () => {
  it("starts a backtest, follows it until done and shows a column per season, the total and the changed items", async () => {
    const start = vi.spyOn(votesApi, "startBacktest").mockResolvedValue({ backtest_id: "vbt_1" });
    const get = vi.spyOn(votesApi, "backtest").mockResolvedValueOnce({ ...RUN, status: "running", total: null, seasons: {}, changes: [] }).mockResolvedValue(RUN);
    mount();
    await open();
    expect(screen.getByText("Tune on earlier seasons, then check once on the latest season.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Seasons"), { target: { value: "2025" } });
    fireEvent.change(screen.getByLabelText("Version"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("Baseline"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Start backtest" }));
    await waitFor(() => expect(start).toHaveBeenCalledWith({ version: 1, baseline_version: 0, seasons: [2025], vote_source: "npx", provider: null }));
    expect(await screen.findByText("Running…")).toBeTruthy();
    const table = await screen.findByRole("table", { name: "Backtest" }, { timeout: 4000 });
    expect(within(table).getByText("2025")).toBeTruthy();
    expect(within(table).getByText("Total")).toBeTruthy();
    expect(within(table).getAllByText("25 %").length).toBe(2);
    expect(within(table).getAllByText("66.7 % of 3").length).toBe(2);
    expect(screen.getByText("Done: 4 items")).toBeTruthy();
    const changes = screen.getByRole("table", { name: "Changed items" });
    expect(within(changes).getByText("Test Corp")).toBeTruthy();
    expect(within(changes).getByText("M1-3")).toBeTruthy();
    expect(get).toHaveBeenCalled();
  });

  it("lists earlier backtests of the version, shows the newest, and offers the changes as CSV", async () => {
    const save = vi.spyOn(votes, "saveText").mockImplementation(() => undefined);
    vi.spyOn(votesApi, "backtest").mockResolvedValue(RUN);
    mount("analyst", [RUN]);
    await open();
    expect(await screen.findByRole("table", { name: "Backtest" })).toBeTruthy();
    expect(screen.getByLabelText("Earlier backtests of version 1")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Download CSV" }));
    expect(save).toHaveBeenCalledTimes(1);
    expect(save.mock.calls[0][0]).toBe('"item_id","company","season","kind","from","to","rules"\n"M1-3","Test Corp","2025","say_on_pay","refer","against","pay.a"');
    expect(save.mock.calls[0][2]).toBe("backtest-vbt_1.csv");
  });

  it("shows conflicts and a failure, and starts nothing for a viewer or without a season", async () => {
    const conflicted = { ...RUN, backtest_id: "vbt_2", total: block({ conflicts: [{ item_id: "M1-4", rule_ids: ["a", "b"] }] }), changes: [], changes_total: 0 };
    const failed: Backtest = { ...RUN, backtest_id: "vbt_3", status: "failed", error: "No meetings", total: null, seasons: {}, changes: [], changes_total: 0 };
    vi.spyOn(votesApi, "backtest").mockImplementation(async (id: string) => (id === "vbt_2" ? conflicted : failed));
    mount("viewer", [conflicted, failed]);
    await open();
    expect(await screen.findByText("M1-4: a, b")).toBeTruthy();
    expect(screen.getByText("No item changed its direction.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Start backtest" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Earlier backtests of version 1"), { target: { value: "vbt_3" } });
    expect(await screen.findByText("Failed: No meetings")).toBeTruthy();
    cleanup();
    vi.restoreAllMocks();
    mount("analyst");
    await open();
    fireEvent.change(await screen.findByLabelText("Seasons"), { target: { value: "" } });
    expect(screen.getByText("Name at least one season, such as 2025.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Start backtest" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("needs a provider when the votes to compare with are a provider's, and sends it", async () => {
    const start = vi.spyOn(votesApi, "startBacktest").mockResolvedValue({ backtest_id: "vbt_1" });
    vi.spyOn(votesApi, "backtest").mockResolvedValue(RUN);
    mount();
    await open();
    fireEvent.change(await screen.findByLabelText("Votes to compare with"), { target: { value: "provider" } });
    const button = screen.getByRole("button", { name: "Start backtest" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    await screen.findByRole("option", { name: "Provider B" });
    fireEvent.change(screen.getByLabelText("Provider"), { target: { value: "Provider B" } });
    expect(button.disabled).toBe(false);
    fireEvent.click(button);
    await waitFor(() => expect(start.mock.calls[0][0]).toMatchObject({ vote_source: "provider", provider: "Provider B" }));
  });

  it("says when starting is refused", async () => {
    vi.spyOn(votesApi, "startBacktest").mockRejectedValue(new Error("seasons must name at least one year"));
    mount();
    await open();
    fireEvent.click(await screen.findByRole("button", { name: "Start backtest" }));
    expect((await screen.findByRole("alert")).textContent).toContain("seasons must name at least one year");
  });

  it("names the agreement row after the votes the run compared with", async () => {
    const byProvider: Backtest = { ...RUN, vote_source: "provider", provider: "Provider B" };
    vi.spyOn(votesApi, "backtest").mockResolvedValue(byProvider);
    mount("analyst", [byProvider]);
    await open();
    const table = await screen.findByRole("table", { name: "Backtest" });
    expect(within(table).getAllByText("Agreement with the provider")).toHaveLength(1);
    expect(within(table).getByText("Baseline: agreement with the provider")).toBeTruthy();
    expect(within(table).queryByText("Agreement with filed votes")).toBeNull();
    cleanup();
    vi.restoreAllMocks();
    vi.spyOn(votesApi, "backtest").mockResolvedValue({ ...RUN, provider: "Provider B", total: block({ vs_provider: { checked: 1, agreement_pct: 100 } }) });
    mount("analyst", [RUN]);
    await open();
    const filed = await screen.findByRole("table", { name: "Backtest" });
    expect(within(filed).getByText("Agreement with filed votes")).toBeTruthy();
    expect(within(filed).getByText("100 % of 1")).toBeTruthy();
  });

  it("drops the baseline when the same version is picked, says which seasons it left out and refreshes the list when a run ends", async () => {
    const start = vi.spyOn(votesApi, "startBacktest").mockResolvedValue({ backtest_id: "vbt_1" });
    vi.spyOn(votesApi, "backtest").mockResolvedValueOnce({ ...RUN, status: "running", total: null, seasons: {}, changes: [] }).mockResolvedValue(RUN);
    mount();
    await open();
    const list = vi.mocked(votesApi.backtests);
    fireEvent.change(await screen.findByLabelText("Version"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("Baseline"), { target: { value: "0" } });
    fireEvent.change(screen.getByLabelText("Version"), { target: { value: "0" } });
    expect((screen.getByLabelText("Baseline") as HTMLSelectElement).value).toBe("none");
    fireEvent.change(screen.getByLabelText("Seasons"), { target: { value: "2023, 20x4" } });
    expect((await screen.findByRole("alert")).textContent).toContain("20x4");
    fireEvent.click(screen.getByRole("button", { name: "Start backtest" }));
    await waitFor(() => expect(start).toHaveBeenCalledWith({ version: 0, baseline_version: null, seasons: [2023], vote_source: "npx", provider: null }));
    const calls = list.mock.calls.length;
    await screen.findByRole("table", { name: "Backtest" }, { timeout: 4000 });
    await waitFor(() => expect(list.mock.calls.length).toBeGreaterThan(calls));
  });
});
