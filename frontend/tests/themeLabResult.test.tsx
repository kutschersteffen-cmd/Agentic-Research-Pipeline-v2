// Theme Lab's tab Result after the move of the delivery: no button to submit, approve, export or send; a kept row and the review it belongs to are named.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import type { CompanyRating, ThemeState } from "../src/pages/theme-builder/themeApi";
import { ResultTab } from "../src/pages/theme-lab/ResultTab";
import { PanelHost } from "./PanelHost";

const T = "/api/theme-builder/themes/t1/1";
const theme = (over: Partial<ThemeState> = {}, ratings: Partial<ThemeState["ratings"]> = {}): ThemeState => ({
  taxonomy_id: "t1", version: 1, name: "Electrolyser makers", description: "", status: "approved", activities: [], not_in_theme: [], sources: [], signal_id: null, boxes: 3, boxes_open: 0,
  submitted_by: null, approved_by: "boss", reason: null, run_id: "r1", run_status: "completed", new_filings: 0, next_step: "result", next_text: "", reviews: "none", open_review: null, last_approved: null,
  build: { state: "idle", started_at: null, error: null, instruction: "" },
  ratings: { rated: 2, unclear: 0, unclear_levels: 0, state: "draft", reason: null, sent_at: null, sent_count: 0, submitted_by: null, ...ratings },
  ...over,
}) as unknown as ThemeState;
const rated = (company_id: string, over: Partial<CompanyRating> = {}): CompanyRating => ({
  company_id, name: company_id, activity: "Makes electrolysers", activity_id: "x", rating: "High", confidence: 0.9, rationale: "Its main business.", rated_at: "2026-12-01T00:00:00Z", run_id: "r1", decision: null, correction: null,
  source: { title: "Report", page: 7, quote: "We make stacks", url: null }, ...over,
});

let answers: Record<string, unknown>;
beforeEach(() => {
  answers = { [`GET ${T}/ratings`]: [rated("Alpha"), rated("Beta", { kept: true } as Partial<CompanyRating>)], [`GET ${T}/stages`]: null, [`GET ${T}/run`]: { run_id: "r1", state: "finished", error: null, earlier: [], has_results: true, rows: [] } };
  setMe({ user_id: "ana", display_name: "Ana", role: "analyst" } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const value = answers[`${request.method} ${new URL(request.url).pathname}`];
    return value === undefined ? Response.json({ detail: "no answer" }, { status: 404 }) : Response.json(value);
  });
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); window.location.hash = ""; });

const show = (t: ThemeState) => render(<HashRouter><QueryClientProvider client={createQueryClient()}><PanelHost><ResultTab theme={t} onSendUniverse={vi.fn()} /></PanelHost></QueryClientProvider></HashRouter>);

describe("the tab Result", () => {
  it.each([["draft"], ["in_review"], ["approved"]])("has no button to submit, approve, export or send a list in the state %s (AC-113)", async (state) => {
    show(theme({}, { state } as never));
    await screen.findByText("Alpha");
    for (const name of [/Submit/, /Take back/, /Send back/, /Approve/, /Export/, /Save or send/, /Send to project/]) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("says that a kept company is kept from the last list (AC-130)", async () => {
    show(theme());
    await screen.findByText("Beta");
    expect(await screen.findAllByText("Kept from the last list")).toHaveLength(1);
  });

  it("names the review the list is part of, with a link to Changes, and says nothing without one (AC-130)", async () => {
    show(theme({ reviews: "open", open_review: { review_id: "q1", name: "Q1 2027", version: 1 } } as never));
    expect(await screen.findByText('Part of the review "Q1 2027".')).toBeTruthy();
    expect(screen.getByRole("link", { name: "See the changes" }).getAttribute("href")).toBe("#/rdLab/search/t1/1/changes");
    cleanup();
    show(theme());
    await screen.findByText("Alpha");
    expect(screen.queryByText(/Part of the review/)).toBeNull();
  });

  it("does not repeat the open assignments under the preliminary line, and says nothing of an unfinished run once it is done", async () => {
    show(theme({}, { unclear: 2, points_open: 2 } as never));
    await screen.findByText("Alpha");
    expect(screen.queryByText(/still to decide/)).toBeNull();
    expect(screen.queryByRole("link", { name: "Go to the run" })).toBeNull();
    cleanup();
    show(theme({ run_status: "running" }));
    expect(await screen.findByRole("link", { name: "Go to the run" })).toBeTruthy();
  });

  it("counts a company no model read that waits for you apart from the ones checked against the theme, and lists it under its own button (AC-37, AC-38, AC-39)", async () => {
    const entry = (company_id: string, over: object) => ({ company_id, name: company_id, stopped_at: null, reason: null, outcome: "High", detail: null, not_read: null, ...over });
    answers[`GET ${T}/ratings`] = [rated("Alpha"), rated("Held", { rating: "None", decision: "belongs", not_read: "no_matching_chunks" } as Partial<CompanyRating>)];
    answers[`GET ${T}/stages`] = { list_stored: true, scope: null, companies: [entry("Alpha", {}), entry("Held", { outcome: "needs_person", not_read: "no_matching_chunks" })] };
    show(theme());
    const button = await screen.findByRole("button", { name: /1 not read/ });
    expect(button.textContent).toBe("1 not readNo matching passage in the report, goes to you");
    expect(screen.getByText("checked against the theme").closest("p")?.textContent).toBe("1 checked against the theme");
    expect(screen.getByText("have a usable report").closest("p")?.textContent).toBe("2 have a usable report");
    expect(screen.getByRole("button", { name: /Needs you/ }).textContent).toBe("1 Needs you");
    fireEvent.click(button);
    expect(screen.getByRole("heading", { name: "Search words: 1 not read" })).toBeTruthy();
    const rows = within(screen.getByRole("table", { name: "Companies" })).getAllByRole("row").slice(1);
    expect(rows.map((r) => r.children[0].textContent + " | " + r.children[1].textContent)).toEqual(["Held | No matching passage in the report, goes to you"]);
  });
});
