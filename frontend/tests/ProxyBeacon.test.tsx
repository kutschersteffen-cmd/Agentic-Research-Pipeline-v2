// Proxy Desk: dates and quotes, and the search for missing facts, against a mocked API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/lib/queryClient";
import { GapSearch } from "../src/features/stewardiq/proxybeacon/GapSearch";
import { factName } from "../src/features/stewardiq/proxybeacon/reviews";
import { around, dateText, dateTimeText, ordinal, votesApi, type MeetingDetail } from "../src/features/stewardiq/proxybeacon/votes";

const MEETING = { meeting_id: "M1", frozen_at: null } as MeetingDetail;
const gaps = (over = {}) => ({ meeting_id: "M1", status: null, started_by: null, queued_at: null, finished_at: null, error: null, results: [], documents: [], ...over });

function setup(canWrite = true) {
  if (!vi.isMockFunction(votesApi.gaps)) vi.spyOn(votesApi, "gaps").mockResolvedValue(gaps());
  const client = createQueryClient();
  render(<QueryClientProvider client={client}><GapSearch meeting={MEETING} canWrite={canWrite} label={factName} unread="Check by hand" /></QueryClientProvider>);
  return client;
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("votes helpers", () => {
  it("writes ordinals and dates the way the spec words them", () => {
    expect([1, 2, 3, 4, 11, 12, 13, 17, 21, 22].map(ordinal)).toEqual(["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "17th", "21st", "22nd"]);
    expect(dateText("2025-05-14T00:00:00Z")).toBe("14 May 2025");
    expect(dateText("2025-03-17")).toBe("17 Mar 2025");
    expect(dateTimeText("2025-05-12T16:00:00Z")).toBe("12 May 2025, 16:00");
  });

  it("finds a quote in its page", () => {
    expect(around("abc QUOTE def", "QUOTE", 2)).toEqual({ before: "c ", hit: "QUOTE", after: " d" });
    expect(around("abc", "missing")).toBeNull();
  });
});

describe("Find missing facts", () => {
  it("starts a search for missing facts, shows it running and what it gave, and reloads the votes when it ends", async () => {
    const client = setup();
    const log = vi.spyOn(votesApi, "gaps").mockResolvedValue(gaps());
    const find = vi.spyOn(votesApi, "findGaps").mockResolvedValue({ meeting_id: "M1", status: "queued" } as never);
    log.mockResolvedValue(gaps({ status: "running" }));
    fireEvent.click(await screen.findByRole("button", { name: "Find missing facts" }));
    await waitFor(() => expect(find).toHaveBeenCalledWith("M1"));
    expect((await screen.findByText("Searching the other filings …")).getAttribute("role")).toBe("status");
    expect((screen.getByRole("button", { name: "Find missing facts" }) as HTMLButtonElement).disabled).toBe(true);
    const reload = vi.spyOn(client, "invalidateQueries");
    log.mockResolvedValue(gaps({ status: "done", results: [
      { fact_key: "qualified_opinion", director: null, status: "found", documents: ["Test Corp 10-K"] },
      { fact_key: "targets_disclosed", director: null, status: "not_found", documents: [] },
      { fact_key: "attendance_pct", director: "Anna Berg", status: "error", documents: [] },
    ] }));
    const done = await screen.findByText("Search done · 1 found · 1 not disclosed · 1 check by hand", {}, { timeout: 5000 });
    expect(done.getAttribute("role")).toBe("status");  // the counts come first, the keys behind them
    expect(screen.getByText("Check by hand: Meeting attendance (Anna Berg)")).toBeTruthy();
    expect(screen.getByText("Found: Audit opinion is qualified")).toBeTruthy();
    await waitFor(() => expect(reload).toHaveBeenCalledWith({ queryKey: ["stewardiq", "vote"] }));
  });

  it("says a search failed and why, also for a viewer, who has no button", async () => {
    vi.spyOn(votesApi, "gaps").mockResolvedValue(gaps({ status: "failed", error: "EDGAR could not be reached" }));
    setup(false);
    expect((await screen.findByRole("alert")).textContent).toBe("Search failed: EDGAR could not be reached");
    expect(screen.queryByRole("button", { name: "Find missing facts" })).toBeNull();
  });

  it("shows a refused search's message", async () => {
    setup();
    vi.spyOn(votesApi, "findGaps").mockRejectedValue(new Error("409: The active guidelines have no rules"));
    fireEvent.click(await screen.findByRole("button", { name: "Find missing facts" }));
    expect((await screen.findByRole("alert")).textContent).toBe("The active guidelines have no rules");
  });
});
