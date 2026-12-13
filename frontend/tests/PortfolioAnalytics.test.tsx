import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";

const api = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn(), DELETE: vi.fn() }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: api,
  unwrap: (r: { data?: unknown; error?: { detail?: string } }) => {
    if (r.error) throw new Error(`422: ${r.error.detail}`);
    return r.data;
  },
}));
vi.mock("../src/context/usePortfolioPane", () => ({ usePortfolioPane: () => ({ selectedPortfolioIds: ["P1", "P1"], effectiveAsOf: undefined, portfolios: [{ portfolio_id: "P1", name: "Fund One" }] }) }));
vi.mock("../src/lib/reviewer", () => ({ useMe: () => ({ user_id: "monitor1", name: "monitor1", role: "analyst" }) }));

HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };

import { PortfolioAnalytics } from "../src/pages/portfolio-monitoring/PortfolioAnalytics";

const view = (view_id: string, name: string, author: string | null, extra = {}) =>
  ({ view_id, name, metric_ids: ["market_value_eur"], group_by: "company_id", show: "table", author, created_at: null, ...extra });
const metrics = ["Market value", "WACI", "Weight", "Holdings", "Emissions", "Capex", "Walk share"].map((name, i) => ({ field_id: i === 0 ? "market_value_eur" : `m${i}`, name, domain: i < 2 ? "climate" : null }));
const analytics = {
  as_of: null, group_by: "company_id", rows_before_filter: 1,
  metrics: [{ metric_id: "market_value_eur", name: "Market value", unit: "EUR", aggregation: "sum", covered_weight_pct: 100 }],
  rows: [{ key: "u1", label: "Alpha Power", values: { market_value_eur: 120000000 }, matched_rule_ids: [] }],
};
const ok = (data: unknown) => ({ data, response: { ok: true, status: 200 } });

const rule = (rule_id: string, name: string, status = "ratified") => ({ rule_id, name, metric_id: "market_value_eur", comparator: "gt", threshold: 1, status });
const programmes = [{ programme_id: "coal", name: "Coal exit" }];

function setup(post: (path: string) => unknown, views = [view("standard", "Financed emissions", null), view("aview_1", "Mine", "monitor1")], rules: unknown[] = [], send?: () => unknown) {
  const routes: Record<string, unknown> = { "analytics-views": { views }, "screen-rules": { rules }, programmes: { programmes } };
  api.GET.mockImplementation(async (path: string) => ok(Object.entries(routes).find(([k]) => path.includes(k))?.[1] ?? metrics));
  api.POST.mockImplementation(async (path: string) => post(path));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrap = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return render(<PortfolioAnalytics onSendUniverse={send} />, { wrapper: wrap });
}

beforeEach(() => vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("PortfolioAnalytics", () => {
  it("opens the built-in view, sends the de-duplicated pane scope and shows the table with coverage", async () => {
    setup(() => ok(analytics));
    expect(await screen.findByText("Alpha Power")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Financed emissions" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("link", { name: "Alpha Power" }).getAttribute("href")).toBe("#/companies/u1");
    expect(screen.getByText("Coverage: Market value 100%")).toBeTruthy();
    expect(api.POST.mock.calls[0][1].body).toMatchObject({ portfolio_ids: ["P1"], group_by: "company_id", as_of: null });
  });

  it("a scatter with one measure explains itself and sends no further request", async () => {
    setup(() => ok(analytics));
    await screen.findByText("Alpha Power");
    api.POST.mockClear();
    fireEvent.change(screen.getByLabelText("Show"), { target: { value: "scatter" } });
    expect(await screen.findByText("Scatter needs exactly two measures.")).toBeTruthy();
    expect(api.POST).not.toHaveBeenCalled();
  });

  it("Over time fixes Group by to Portfolio and disables it", async () => {
    setup((path) => ok(path.endsWith("/series") ? { metric_id: "market_value_eur", unit: "EUR", labels: { P1: "Fund One" }, points: [{ as_of: "2026-07-31", values: { P1: 1 } }, { as_of: "2026-08-31", values: { P1: 2 } }] } : analytics));
    await screen.findByText("Alpha Power");
    fireEvent.change(screen.getByLabelText("Show"), { target: { value: "series" } });
    const group = screen.getByLabelText("Group by") as HTMLSelectElement;
    expect(group.value).toBe("portfolio_id");
    expect(group.disabled).toBe(true);
    expect(await screen.findByRole("img", { name: /Fund One over 2 months/ })).toBeTruthy();
  });

  it("with six measures pressed, every other chip is disabled", async () => {
    setup(() => ok(analytics));
    await screen.findByText("Alpha Power");
    const picker = await screen.findByRole("group", { name: "Measures" });
    const chips = Array.from(picker.querySelectorAll("button"));
    for (const chip of chips.slice(0, 6)) if (chip.getAttribute("aria-pressed") === "false") fireEvent.click(chip);
    await waitFor(() => expect(chips.filter((c) => c.getAttribute("aria-pressed") === "true")).toHaveLength(6));
    expect(chips.filter((c) => c.disabled)).toHaveLength(1);
  });

  it("a 403 shows the grant message instead of figures", async () => {
    setup(() => ({ error: { detail: "Requires role 'holdings_reader'" }, response: { ok: false, status: 403 } }));
    expect(await screen.findByText("Portfolio figures need holdings access. Ask an admin for the holdings_reader grant.")).toBeTruthy();
  });

  it("Delete view shows only for the author's own saved view", async () => {
    setup(() => ok(analytics));
    await screen.findByText("Alpha Power");
    expect(screen.queryByRole("button", { name: "Delete view" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Mine" }));
    expect(await screen.findByRole("button", { name: "Delete view" })).toBeTruthy();
  });

  describe("filter, save and send (slice 6)", () => {
    const filtered = { ...analytics, rows_before_filter: 3, rows: [{ ...analytics.rows[0], matched_rule_ids: ["r1"] }] };
    const post = (extra: Record<string, unknown> = {}) => (path: string) => {
      if (path.endsWith("/universe")) return ok({ path: "/u/x.json", company_count: 2, skipped: ["c3"] });
      if (path.endsWith("/handoff")) return ok({ programme_id: "p", programme_name: "New one", added: ["a"], already: ["b"], skipped: [] });
      return ok(extra.analytics ?? analytics);
    };

    it("without a ratified rule it says so, links to Rules and counts the companies in scope", async () => {
      setup(post());
      expect(await screen.findByText("No ratified screen rule yet.")).toBeTruthy();
      expect(screen.getByRole("link", { name: "Rules" }).getAttribute("href")).toBe("#/transition/rules");
      expect(await screen.findByText("1 company in scope")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Any rule" })).toBeNull();
    });

    it("a pressed rule chip sends rule_ids and match, adds the Matched column and counts matches; drafts get no chip", async () => {
      setup(post({ analytics: filtered }), undefined, [rule("r1", "Big"), rule("r2", "Draft one", "draft")]);
      fireEvent.click(await screen.findByRole("button", { name: "Big" }));
      expect(await screen.findByText("1 company matches")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Draft one" })).toBeNull();
      expect(screen.getByRole("columnheader", { name: "Matched" })).toBeTruthy();
      fireEvent.click(screen.getByRole("button", { name: "All rules" }));
      await waitFor(() => expect(api.POST.mock.calls.at(-1)?.[1].body).toMatchObject({ rule_ids: ["r1"], match: "all" }));
    });

    it("Save as universe proposes the pane name, saves and reports companies without a universe id", async () => {
      setup(post());
      await screen.findByText("1 company in scope");
      fireEvent.click(screen.getByRole("button", { name: "Save as universe" }));
      const name = (await screen.findByLabelText("Name")) as HTMLInputElement;
      expect(name.value).toBe("Fund One latest");
      fireEvent.click(screen.getByRole("button", { name: "Save" }));
      expect(await screen.findByText("Saved 2 companies as a universe. 1 without a universe id.")).toBeTruthy();
      expect(api.POST).toHaveBeenCalledWith("/api/design-studio/universe", { body: { company_ids: ["u1"], name: "Fund One latest" } });
    });

    it("StewardIQ programme: a new programme name is sent and the result line lists the counts", async () => {
      setup(post());
      await screen.findByText("1 company in scope");
      fireEvent.click(screen.getByRole("button", { name: "StewardIQ programme" }));
      fireEvent.change(await screen.findByLabelText("Programme"), { target: { value: "__new__" } });
      fireEvent.change(screen.getByLabelText("Name"), { target: { value: "New one" } });
      fireEvent.click(screen.getByRole("button", { name: "Send" }));
      expect(await screen.findByText("Sent 1 to New one as proposed members. 1 already there.")).toBeTruthy();
      expect(api.POST).toHaveBeenCalledWith("/api/design-studio/handoff", { body: { company_ids: ["u1"], programme_name: "New one" } });
    });

    it("an existing programme is sent by id", async () => {
      setup(post());
      await screen.findByText("1 company in scope");
      fireEvent.click(screen.getByRole("button", { name: "StewardIQ programme" }));
      await screen.findByRole("option", { name: "Coal exit" });
      fireEvent.click(screen.getByRole("button", { name: "Send" }));
      await waitFor(() => expect(api.POST).toHaveBeenCalledWith("/api/design-studio/handoff", { body: { company_ids: ["u1"], programme_id: "coal" } }));
    });

    it("Extract data saves a universe and hands its path on", async () => {
      const send = vi.fn();
      setup(post(), undefined, [], send);
      await screen.findByText("1 company in scope");
      fireEvent.click(screen.getByRole("button", { name: "Extract data" }));
      await waitFor(() => expect(send).toHaveBeenCalledWith("argus", "/u/x.json", 2));
    });

    it("with no rows every send button is disabled", async () => {
      setup(post({ analytics: { ...analytics, rows: [] } }));
      expect(await screen.findByText("0 companies in scope")).toBeTruthy();
      for (const name of ["Save as universe", "StewardIQ programme", "Extract data", "Assess transition plans"]) {
        expect((screen.getByRole("button", { name }) as HTMLButtonElement).disabled).toBe(true);
      }
    });

    it("a rule refusal from the server shows in the figures message", async () => {
      setup(() => ({ error: { detail: "Only ratified screen rules can be used: r1." }, response: { ok: false, status: 422 } }), undefined, [rule("r1", "Big")]);
      expect(await screen.findByText(/The figures could not be loaded/)).toBeTruthy();
    });
  });
});
