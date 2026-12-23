// Dates, arrows and links on the Data Hub pages and in the engagement panel read as on every other page: "1 Dec 2026", "Fix →".
import { useState, type ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { EngagementIssuePanel } from "../src/components/EngagementIssuePanel";
import { DataLibrary } from "../src/pages/DataLibrary";
import { Feeds } from "../src/pages/Feeds";
import { Issues } from "../src/pages/Issues";
import { LoadMasterPanel } from "../src/features/data_hub/master/LoadMasterPanel";
import { LoadHoldingsPage } from "../src/features/data_hub/portfolios/LoadHoldingsPage";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";
import { createQueryClient } from "../src/lib/queryClient";

const AT = "2026-12-01T12:00:00Z";
const stub = (method: keyof typeof api, value: unknown) => vi.spyOn(api, method as never).mockResolvedValue(value as never);

/** Shows what a page puts into the right panel. */
function InPanel({ children }: { children: ReactNode }) {
  const [panel, setPanel] = useState<PanelSelection | null>(null);
  return <PanelSelectionContext.Provider value={setPanel}>{children}{panel?.panes?.[0].content}</PanelSelectionContext.Provider>;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("dates and links on the Data Hub pages", () => {
  it("Feeds: the last load, its result and the way to load", async () => {
    stub("listFeeds", { feeds: [
      { feed: "holdings", source_id: "dax", channel: "file", as_of: "2026-11", last_load: { at: AT, status: "ok", detail: "40 rows" }, stale: false, detail: null },
      { feed: "news", source_id: "wire", channel: "api", as_of: null, last_load: { at: AT, status: "failed", detail: null }, stale: true, detail: null },
    ] });
    render(<Feeds />);
    const holdings = (await screen.findByText("dax")).closest("tr")!;
    expect(holdings.textContent).toContain("1 Dec 2026 · ok · 40 rows");
    expect(within(holdings).getByRole("link", { name: /^Load\s→$/ }).getAttribute("href")).toBe("#/portfolios/load");
    const news = screen.getByText("wire").closest("tr")!;
    expect(news.textContent).toContain("1 Dec 2026 · failed");
    expect(within(news).getByRole("button", { name: "Pull now" })).toBeTruthy();
  });

  it("Issues: a data check is reviewed, a feed is fixed", async () => {
    stub("listIssues", { issues: [
      { source: "check", severity: "block", title: "Sum differs", detail: "d", ref: "a", run_id: "run_1" },
      { source: "feed", severity: "warn", title: "Behind", detail: "d", ref: "b", run_id: null },
    ] });
    render(<Issues />);
    expect((await screen.findByRole("link", { name: /^Review\s→$/ })).getAttribute("href")).toBe("#/review/extraction/run_1");
    expect(screen.getByRole("link", { name: /^Fix\s→$/ }).getAttribute("href")).toBe("#/feeds");
  });

  it("Data Library: a run is listed with its date", async () => {
    stub("listRuns", { runs: [{ run_id: "extraction_1", created_at: AT, completed_count: 1, company_count: 2 }] });
    render(<DataLibrary />);
    expect((await screen.findByRole("option", { name: /extraction_1/ })).textContent).toMatch(/^extraction_1 — 1 Dec 2026, \d\d:\d\d \(1\/2 companies\)$/);
  });

  it("Security Master: the last load", async () => {
    stub("securityMasterStatus", { issuers: 2, identifiers: { isin: 2 }, last_load: { at: AT, status: "ok", detail: "2 issuers" } });
    render(<QueryClientProvider client={createQueryClient()}><InPanel><LoadMasterPanel onClose={() => undefined} /></InPanel></QueryClientProvider>);
    expect((await screen.findByText(/^Last load/)).textContent).toMatch(/^Last load 1 Dec 2026, \d\d:\d\d: loaded, 2 issuers$/);
  });

  it("Load holdings: a holder's last pull", async () => {
    stub("listHolders", { holders: [{ kind: "portfolio", holder_id: "dax", name: "DAX", source: "api", as_of: "2026-11-30", age_days: 3, last_pull_at: AT, stale: false, last_error: null }] });
    stub("monthlyRunStatus", null);
    stub("listPortfolios", []);
    render(<QueryClientProvider client={createQueryClient()}><LoadHoldingsPage /></QueryClientProvider>);
    const row = (await screen.findByRole("cell", { name: "DAX" })).closest("tr")!;
    expect(within(row).getByText(/^1 Dec 2026, \d\d:\d\d$/)).toBeTruthy();
  });
});

describe("the engagement panel", () => {
  it("dates a logged letter", async () => {
    const issue = { issue_id: "i1", theme: "coal_exit", severity: "high", source: "manual", status: "open", opened_at: AT, milestone_stage: "contacted", milestone_history: [], escalation_stage: "private_engagement", escalation_history: [], tags: [], objectives: [], commitments: [],
      correspondence: [{ entry_id: "c1", type: "letter", summary: "Asked for a date", date: AT, logged_by: "analyst1" }] };
    const record = { company_id: "u1", name: "Alpha AG", sector: null, contacts: [], issues: [issue], created_at: AT, updated_at: AT };
    render(<EngagementIssuePanel record={record as never} issue={issue as never} onUpdated={() => undefined} onClose={() => undefined} />);
    const entry = (await screen.findByText(/Asked for a date/)).closest("li")!;
    expect(entry.textContent).toMatch(/1 Dec 2026, \d\d:\d\d · logged by analyst1/);
  });
});
