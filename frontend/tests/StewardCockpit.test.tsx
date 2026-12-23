// The StewardIQ cockpit (spec research-workbench, slice 7, AC-58) against a stubbed API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StewardCockpit } from "../src/features/stewardiq/cockpit/StewardCockpit";
import { typedApi } from "../src/api/typedClient";
import { api } from "../src/api/client";

const NOW = new Date(2026, 11, 14, 21, 0);
const ISSUE = { issue_id: "i1", theme: "board_governance", status: "open", opened_at: "2026-12-01", milestone_stage: "contacted", milestone_history: [], escalation_stage: "private_engagement",
  escalation_history: [], correspondence: [], tags: [], objectives: [], commitments: [{ commitment_id: "c1", text: "Publish a target", made_at: "2026-11-01", target_date: "2026-12-20", status: "open" }] };
const meeting = (id: string, name: string, date: string, against: number) => ({ meeting_id: id, company_uuid: `u-${id}`, company_name: name, meeting_date: date, items: 4, open_items: 2, open_recommendations: 1, against_items: against, for_items: 1, abstain_items: 0, frozen_at: null, record_date: null, cutoff_at: null, market_tz: null, ready_by: null });

import { PanelHost } from "./PanelHost";

// 1,240 items voted this year, 310 against management: the figures of Voting Analytics
const figures = (items: number, against: number) => ({ meetings: 96, items, voted: items, against_management: against, against_pct: (100 * against) / items });
const voteStats = (group: string) => ({ totals: figures(1240, 310), rows: (group === "sector" ? ["Energy", "Utilities"] : ["US", "DE"]).map((key, i) => ({ key, ...figures(1000 - i * 760, 300 - i * 290) })) });

function mount() {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  vi.spyOn(api, "listEngagementRecords").mockResolvedValue({ records: [{ company_id: "u-M1", name: "Test Corp", sector: null, contacts: [], issues: [ISSUE], created_at: "x", updated_at: "x" }] });
  const meetings = [meeting("M1", "Test Corp", "2026-12-20T00:00:00Z", 2), meeting("M2", "Far Corp", "2027-03-01T00:00:00Z", 1), { ...meeting("M3", "Done Corp", "2026-03-01T00:00:00Z", 1), open_items: 0 }];
  const get = vi.spyOn(typedApi, "GET").mockImplementation((async (path: string, options: { params: { query: { group_by: string } } }) => ({
    data: path.endsWith("/voting/meetings") ? meetings : path.endsWith("/votes/stats") ? voteStats(options.params.query.group_by) : { issuers: [{ company_uuid: "u-M1", name: "Test Corp", sector: "Utilities", country: "DE", engagement_count: 1 }] },
    response: new Response(),
  })) as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PanelHost><StewardCockpit /></PanelHost></QueryClientProvider>);
  return get;
}
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("StewardIQ cockpit", () => {
  it("has the five sections in order, with only the meeting and the next action of the next 30 days", async () => {
    const get = mount();
    expect((await screen.findAllByRole("link", { name: "Test Corp" })).length).toBe(2); // the vote and the engagement
    expect(get).toHaveBeenCalledWith("/api/stewardship/voting/meetings", { params: { query: { status: "all", limit: 5000, since: "2026-12-14" } } }); // not only the open meetings
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["Upcoming votes", "Upcoming engagements", "Statistics", "Voting", "Pipeline"]);
    expect(screen.queryByText("Far Corp")).toBeNull();
    expect(screen.queryByText("Done Corp")).toBeNull(); // decided and long past: counted in the statistics, not an upcoming vote
    const head = screen.getByText("Companies engaged").closest("dl")!;
    await waitFor(() => expect(within(head).getByText("Meetings 2026").parentElement!.textContent).toBe("Meetings 202696"));
    expect(within(head).getByText("Share against").parentElement!.textContent).toBe("Share against25.0%");
    expect(await screen.findByText("Publish a target")).toBeTruthy();
    expect(screen.getAllByRole("group", { name: "Group by" }).length).toBe(1);
    expect(screen.getAllByRole("button", { name: /^(Region|Sector|Topic)$/ }).map((b) => b.textContent)).toEqual(["Region", "Sector", "Topic"]);
  });

  it("opens Right Panel Ballot and Action summaries when clicking vote or engagement rows", async () => {
    mount();
    const votesSec = (await screen.findByRole("heading", { name: "Upcoming votes" })).closest("section")!;
    const voteLink = await within(votesSec).findByRole("link", { name: "Test Corp" });
    fireEvent.click(voteLink.closest("tr")!);
    expect(await screen.findByRole("tabpanel", { name: "Ballot" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open ballot in ProxyBeacon" })).toBeTruthy();

    const engSec = screen.getByRole("heading", { name: "Upcoming engagements" }).closest("section")!;
    const engCell = await within(engSec).findByText("Publish a target");
    fireEvent.click(engCell.closest("tr")!);
    expect(await screen.findByRole("tabpanel", { name: "Action" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open in Engagements" })).toBeTruthy();
  });

  it("groups the statistics by region, sector or topic", async () => {
    mount();
    const stats = (await screen.findByRole("heading", { name: "Statistics" })).closest("section")!;
    const rows = () => within(stats).getAllByRole("row").slice(1).map((r) => [...r.children].map((c) => c.textContent));
    await waitFor(() => expect(rows()).toEqual([["Germany", "1", "10"], ["United States", "0", "300"]])); // the engaged country first, then most votes against
    fireEvent.click(within(stats).getByRole("button", { name: "Sector" }));
    await waitFor(() => expect(rows()).toEqual([["Utilities", "1", "10"], ["Energy", "0", "300"]]));
    fireEvent.click(within(stats).getByRole("button", { name: "Topic" }));
    expect(within(stats).getByText("board governance")).toBeTruthy();
    expect(within(stats).getAllByText("—").length).toBeGreaterThan(0);
  });

  it("counts this year's votes and draws the pipeline as dots", async () => {
    mount();
    const voting = (await screen.findByRole("heading", { name: "Voting" })).closest("section")!;
    await waitFor(() => expect([...voting.querySelectorAll("dl > div")].map((d) => d.textContent)).toEqual(["Items voted1,240", "With management930", "Against management310"]));
    const pipe = (await screen.findByRole("heading", { name: "Pipeline" })).closest("section")!;
    expect(pipe.querySelectorAll(".hub-mark-wait").length).toBe(0); // amber waits for a person, not an empty stage
    expect(within(pipe).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Identified · 0", "Contacted · 1", "Dialogue opened · 0", "Response received · 0", "Commitment made · 0", "Commitment verified · 0"]);
    expect(pipe.querySelector("progress, .bar")).toBeNull();
  });
});
