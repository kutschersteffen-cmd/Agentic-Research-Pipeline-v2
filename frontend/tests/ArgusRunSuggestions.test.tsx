// The Run review page (spec run-review-agent, slice 2): AC-45..AC-55 against a mocked API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { ArgusRunSuggestions } from "../src/pages/ArgusRunSuggestions";
import type { RunReviewSuggestions } from "../src/types";

const LOOKED = [["Values", 4], ["Review decisions", 2], ["Notes from reviewers", 1], ["Model calls", 3], ["Failed company stages", 1], ["Earlier runs with the same schema", 0]]
  .map(([label, count]) => ({ label, count })) as RunReviewSuggestions["looked_at"];
const COSTS = [["read", "Reading", 0, 0, 0], ["find", "Finding", 0, 0, 0], ["extract", "Extracting", 0.3, 2, 4], ["check", "Checking", 0.1, 1, 1], ["combine", "Combining", 0, 0, 0]]
  .map(([stage, label, cost_usd, calls, seconds]) => ({ stage, label, cost_usd, calls, seconds })) as RunReviewSuggestions["cost_by_stage"];
const SETTINGS = {
  id: "s1", kind: "settings", title: "Look at fewer passages", why: "Checking failed once.", expected_effect: "Cheaper checks.", state: "open", state_by: null, state_at: null,
  evidence: [{ id: "run:values", text: "4 values in 2 companies", href: null }, { id: "note:1", text: "Alpha note", href: "#/argus/review/R/k" }],
  action: { label: "Create profile Standard · review 2026-12-13", method: "POST", path: "/api/argus/profiles", body: { name: "x", settings: {} } },
} as RunReviewSuggestions["suggestions"][number];
const review = (o: Partial<RunReviewSuggestions> = {}): RunReviewSuggestions => ({
  run_id: "R", status: "done", started_at: "t", finished_at: "t", error: null, suggestions: [SETTINGS], dropped: 0, looked_at: LOOKED, cost_by_stage: COSTS, ...o,
});
const RUN = { run_id: "R", run_type: "extraction", status: "completed", created_at: "2026-12-12T10:00:00Z", updated_at: "2026-12-12T10:05:00Z", params: { schema_name: "S" }, company_count: 2 };

function setup(data: RunReviewSuggestions, role: "viewer" | "analyst" = "analyst", run: object = RUN) {
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "Ana", role });
  vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [run] } as never);
  const get = vi.spyOn(api, "getRunReviewSuggestions").mockResolvedValue(data);
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter><ArgusRunSuggestions runId="R" /></MemoryRouter>
    </QueryClientProvider>,
  );
  return get;
}
beforeEach(() => { window.location.hash = ""; });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("Run review page", () => {
  it("says that it loads", async () => {
    setup(review());
    expect(screen.getAllByRole("status").some((s) => s.textContent === "Loading…")).toBe(true);
  });

  it("AC-45: Create profile sends the action, notes `applied` and shows who applied it", async () => {
    setup(review());
    const send = vi.spyOn(api, "sendSuggestionAction").mockResolvedValue({});
    const set = vi.spyOn(api, "setReviewSuggestionState").mockResolvedValue({ ...SETTINGS, state: "applied", state_by: "Ana", state_at: "t" });
    fireEvent.click(await screen.findByRole("button", { name: "Create profile Standard · review 2026-12-13" }));
    await screen.findByText(/Applied by Ana/);
    expect(send).toHaveBeenCalledWith(SETTINGS.action);
    expect(set).toHaveBeenCalledWith("R", "s1", "applied");
    expect(screen.queryByRole("button", { name: /Create profile|Dismiss/ })).toBeNull();
    expect(screen.getByText(/choose it as the settings template on Extraction Profile/)).toBeTruthy(); // AC-55: the settings screen is gone
  });

  it("AC-46: Dismiss notes `dismissed` and sends no action", async () => {
    setup(review());
    const send = vi.spyOn(api, "sendSuggestionAction");
    vi.spyOn(api, "setReviewSuggestionState").mockResolvedValue({ ...SETTINGS, state: "dismissed", state_by: "Ana", state_at: "t" });
    fireEvent.click(await screen.findByRole("button", { name: "Dismiss" }));
    await screen.findByText("Dismissed by Ana");
    expect(send).not.toHaveBeenCalled();
  });

  it("AC-46b: a LINK action notes `applied`, then opens the address", async () => {
    const link = { ...SETTINGS, kind: "documents", action: { label: "Open documents of this extraction", method: "LINK", path: "#/argus/F/2", body: null } } as typeof SETTINGS;
    setup(review({ suggestions: [link] }));
    const set = vi.spyOn(api, "setReviewSuggestionState").mockRejectedValue(new Error("500: down")); // opens even when the note fails
    fireEvent.click(await screen.findByRole("button", { name: "Open documents of this extraction" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/F/2"));
    expect(set).toHaveBeenCalledWith("R", "s1", "applied");
  });

  it("AC-48: a registry conflict shows its message in an alert, keeps the buttons and points to Review again", async () => {
    setup(review());
    vi.spyOn(api, "sendSuggestionAction").mockRejectedValue(new Error("409: Emissions now has version 2. Reload before saving."));
    const note = vi.spyOn(api, "setReviewSuggestionState");
    fireEvent.click(await screen.findByRole("button", { name: /Create profile/ }));
    expect((await screen.findByRole("alert")).textContent).toBe("Emissions now has version 2. Reload before saving.");
    expect(screen.getByText("Use Review again for fresh suggestions.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeTruthy();
    expect(note).not.toHaveBeenCalled();
  });

  it("AC-48b and AC-52/53: what I looked at and the cost by stage", async () => {
    setup(review());
    const looked = within((await screen.findByRole("heading", { name: "What I looked at" })).closest("section")!);
    expect(looked.getAllByRole("listitem").map((li) => li.textContent)).toEqual(
      ["Values4", "Review decisions2", "Notes from reviewers1", "Model calls3", "Failed company stages1", "Earlier runs with the same schema0"]);
    const cost = within(screen.getByRole("heading", { name: "Cost by stage" }).closest("section")!);
    const rows = cost.getAllByRole("listitem").map((li) => li.textContent);
    expect(rows).toContain("Extracting$0.302 calls4 s");
    expect(rows).toContain("Checking$0.101 calls1 s");
    expect(cost.getByText("Total").textContent).toBe("Total $0.40");
    const widths = Object.fromEntries([...document.querySelectorAll<HTMLElement>(".rs-seg")].map((e) => [e.dataset.stage, e.style.width]));
    expect(parseFloat(widths.extract) / parseFloat(widths.check)).toBeCloseTo(3);
  });

  it("AC-52: with no cost there is no bar", async () => {
    setup(review({ status: "none", suggestions: [], cost_by_stage: COSTS.map((r) => ({ ...r, cost_usd: 0 })) }));
    await screen.findByText("No model cost recorded for this run.");
    expect(document.querySelector(".rs-bar")).toBeNull();
    expect(screen.getByRole("button", { name: "Suggest changes" })).toBeTruthy();
  });

  it("before a review there are no zeros: nothing was looked at yet, and the cost is the run's own", async () => {
    setup(review({ status: "none", suggestions: [], looked_at: LOOKED.map((r) => ({ ...r, count: 0 })), cost_by_stage: COSTS.map((r) => ({ ...r, cost_usd: 0 })) }), "analyst", { ...RUN, estimated_cost_usd: 4.54 });
    await screen.findByText("The run cost $4.54. It was not recorded by stage.");
    expect(screen.queryByRole("heading", { name: "What I looked at" })).toBeNull();
    expect(screen.queryByText(/\$0\.00/)).toBeNull();
  });

  it("AC-49: no suggestions says so and counts the dropped drafts", async () => {
    setup(review({ suggestions: [], dropped: 2 }));
    await screen.findByText("No changes to suggest for this run.");
    expect(screen.getByText("2 suggestions did not pass the checks.")).toBeTruthy();
  });

  it("AC-50: a viewer sees the cards without any button", async () => {
    setup(review(), "viewer");
    await screen.findByText("Look at fewer passages");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("AC-46c: a failed review shows its error and Review again, which starts a new one", async () => {
    setup(review({ status: "failed", error: "The model could not answer: RuntimeError", suggestions: [] }));
    expect((await screen.findByRole("alert")).textContent).toBe("The model could not answer: RuntimeError");
    const start = vi.spyOn(api, "startRunReviewSuggestions").mockResolvedValue(review({ status: "running", suggestions: [] }));
    fireEvent.click(screen.getByRole("button", { name: "Review again" }));
    await screen.findByText("Reading the run…");
    expect(start).toHaveBeenCalledWith("R");
  });

  it("AC-51: a running review is polled until it is done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const get = setup(review({ status: "running", suggestions: [] }));
      await screen.findByText("Reading the run…");
      get.mockResolvedValue(review());
      await vi.advanceTimersByTimeAsync(2100);
      await screen.findByText("Look at fewer passages");
    } finally {
      vi.useRealTimers();
    }
  });
});
