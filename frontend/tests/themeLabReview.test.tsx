// Theme Lab, Search & Results, tab Review (spec theme-lab-three-pages, slice 4): one list for what a person decides, and the clear results by group.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { FoundBy, Preliminary } from "../src/pages/theme-lab/FoundBy";
import { ReviewTab } from "../src/pages/theme-lab/ReviewTab";
import { TABS } from "../src/pages/theme-lab/tabs";
import { nextOpen, proposal, tally } from "../src/pages/theme-lab/reviewLogic";
import { fieldsOf, searchClause, settingsLine } from "../src/pages/theme-builder/stagesLogic";
import type { CompanyRating, StageCompany, ThemeState } from "../src/pages/theme-builder/themeApi";
import { PanelHost } from "./PanelHost";
import { answerWrites, never, pressUnanswered } from "./noAnswer";

const rating = (company_id: string, name: string, over: Partial<CompanyRating> = {}): CompanyRating => ({
  company_id, name, run_id: "r1", rated_at: "2026-12-30T10:00:00Z", activity_id: "a1", activity: "Makes electrolysers", rating: "Low", verdict: "include", confidence: 0.5,
  rationale: "It makes small stacks.", source: { quote: "We make stacks.", title: "Annual report", page: 3 }, not_read: null, decision: null, correction: null, kept: false, ...over,
}) as CompanyRating;
const theme = (points: number, clear: number, state = "draft"): ThemeState => ({
  taxonomy_id: "t1", version: 1, name: "Electrolyser makers", status: "approved", run_status: "completed", run_id: "r1",
  ratings: { state, submission: null, rated: 4, unclear: points, unclear_levels: 0, clear_open: clear, points_open: points, submitted_by: null, reason: null, sent_at: null, sent_count: 0 },
}) as unknown as ThemeState;

const B = rating("GHS", "Green Hydrogen Systems", { decision: "open" });
const A = rating("NEL", "Nel ASA", { rating: "High", confidence: 0.9 });
const UNCLEAR = rating("SUN", "Sungrow", { rating: "Unclear", decision: null });
const GROUPS = [
  { group: "in_theme", companies: [{ company_id: "NEL", name: "Nel ASA", approved_by: null, approved_at: null }] },
  { group: "no_link", companies: [] },
  { group: "not_found", companies: [{ company_id: "SAP", name: "SAP", approved_by: "ana", approved_at: "2026-12-30T16:54:00Z" }] },
];

const T = "/api/theme-builder/themes/t1/1";
let answers: Record<string, unknown>;
let calls: { what: string; body: unknown }[];
beforeEach(() => {
  calls = [];
  answers = { [`GET ${T}/ratings`]: [B, A], [`GET ${T}/clear`]: GROUPS, [`GET ${T}/run`]: { rows: [{ company_id: "X", status: "no_report" }, { company_id: "Y", status: "no_report" }], earlier: [] }, [`GET ${T}/stages`]: null };
  setMe({ user_id: "ana", display_name: "Ana", role: "analyst" } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    if (request.method !== "GET") calls.push({ what, body: text.startsWith("{") || text.startsWith("[") ? JSON.parse(text) : undefined });
    const value = what in answers ? answers[what] : request.method === "GET" ? undefined : {};
    return value === undefined ? Response.json({ detail: `no answer for ${what}` }, { status: 404 }) : Response.json(value);
  });
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const show = (t: ThemeState) => render(<HashRouter><QueryClientProvider client={createQueryClient()}><PanelHost><ReviewTab theme={t} /></PanelHost></QueryClientProvider></HashRouter>);
const sent = (what: string) => waitFor(() => { const call = calls.find((c) => c.what === what); expect(call, `${what} in ${JSON.stringify(calls)}`).toBeTruthy(); return call!.body; });

describe("the words of the list", () => {
  it("says what ARP proposes", () => {
    expect([proposal(B), proposal(A), proposal(UNCLEAR), proposal(rating("Z", "Z", { rating: "None" }))]).toEqual(["In the theme, minor", "In the theme, pure play", "Unclear", "No level yet"]);
  });
  it("counts approved, overridden and rejected", () => {
    const rows = [A, rating("1", "One", { decision: "belongs" }), rating("2", "Two", { decision: "belongs", rating: "High", correction: { before: "Low", reason: "r", by: "ana", non_public: false } }), rating("3", "Three", { decision: "left_out", rating: "None" })];
    expect(tally(rows)).toEqual({ approved: 1, overridden: 1, rejected: 1 });
  });
  it("goes to the next company that needs you, not to the one just decided", () => {
    expect(nextOpen([B, A, UNCLEAR], "GHS")).toBe("SUN");
    expect(nextOpen([B, A], "GHS")).toBeUndefined();
  });
});

describe("Review", () => {
  it("says how many need a decision and keeps Next: Result off", async () => {
    show(theme(1, 3));
    expect(await screen.findByRole("heading", { name: "1 needs your decision" })).toBeTruthy();
    const row = screen.getByRole("row", { name: /Green Hydrogen Systems/ });
    expect(within(row).getByText("In the theme, minor")).toBeTruthy();
    expect(within(row).getByText("50%")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Next: Result" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole("row", { name: /Nel ASA/ })).toBeNull();
  });

  it("shows no confidence where ARP proposes no level, and 0% where it proposes one (AC-41, AC-42)", async () => {
    answers[`GET ${T}/ratings`] = [
      rating("NOL", "No Level Corp", { decision: "belongs", rating: "None", confidence: 0 }), rating("MIN", "Minor Corp", { decision: "open", rating: "Low", confidence: 0 }),
      rating("UNC", "Unclear Corp", { decision: "open", rating: "Unclear", confidence: 0 })];
    show(theme(3, 0));
    const cell = async (name: RegExp) => within(await screen.findByRole("row", { name })).getAllByRole("cell").find((c) => c.getAttribute("data-label") === "Confidence")!;
    const none = await cell(/No Level Corp/);
    expect(none.textContent).toBe("–");
    expect(none.querySelector(".badge, [class*=badge]")).toBeNull();
    expect((await cell(/Minor Corp/)).textContent).toBe("0%");
    expect((await cell(/Unclear Corp/)).textContent).toBe("0%");
    fireEvent.click(within(await screen.findByRole("row", { name: /No Level Corp/ })).getByRole("button", { name: "No Level Corp" }));
    expect((await screen.findByText(/ARP proposes: No level yet\./)).textContent).toBe("ARP proposes: No level yet.");
  });

  it("counts only the points on the tab, as the menu does, and puts Next: Result in the page head", async () => {
    expect(TABS.find((t) => t.id === "review")!.useBadge!(theme(2, 9))).toBe(2);
    show(theme(1, 3));
    const next = await screen.findByRole("button", { name: "Next: Result" });
    expect(next.closest(".tb-theme")).not.toBeNull();
  });

  it("shows a rejected company under All with what ARP proposed and the word Rejected", async () => {
    answers[`GET ${T}/ratings`] = [rating("GHS", "Green Hydrogen Systems", { decision: "left_out", rating: "None", proposed: "Low" }), rating("NEL", "Nel ASA", { rating: "High", decision: "belongs", proposed: "High" })];
    show(theme(0, 0));
    fireEvent.click(await screen.findByRole("button", { name: /^All/ }));
    const row = await screen.findByRole("row", { name: /Green Hydrogen Systems/ });
    expect(within(row).getByText("In the theme, minor")).toBeTruthy();
    expect(within(row).getByText("Rejected")).toBeTruthy();
    expect(within(screen.getByRole("row", { name: /Nel ASA/ })).getByText("Approved")).toBeTruthy();
  });

  it("shows the level of an open company, and lets a rejected one be approved again", async () => {
    answers[`GET ${T}/ratings`] = [rating("GHS", "Green Hydrogen Systems", { decision: "open", rating: "Low", proposed: "None" }), rating("SUN", "Sungrow", { decision: "left_out", rating: "None", proposed: "Low" })];
    show(theme(1, 0));
    expect(within(await screen.findByRole("row", { name: /Green Hydrogen Systems/ })).getByText("In the theme, minor")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^All/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Sungrow" }));
    expect((await screen.findByRole("button", { name: "Approve A" }) as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Approve A" }));
    await waitFor(() => expect(calls.filter((c) => c.what === `POST ${T}/companies/SUN/assignment`).map((c) => (c.body as { decision: string }).decision)).toEqual(["open", "belongs"]));
  });

  it("keeps Next: Result off while only clear results are open", async () => {
    answers[`GET ${T}/ratings`] = [A];
    show(theme(0, 3));
    expect(await screen.findByRole("heading", { name: "Nothing left to review" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Next: Result" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole("table", { name: "Companies to review" })).toBeNull();
    expect(screen.getByText("Nothing needs a decision.")).toBeTruthy();
  });

  it("approves the clear result of a company that nobody had to decide, with the key A under All", async () => {
    show(theme(1, 3));
    fireEvent.click(await screen.findByRole("button", { name: /^All/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Nel ASA" }));
    fireEvent.keyDown(document.body, { key: "a" });
    expect(await sent(`PUT ${T}/clear`)).toEqual({ company_ids: ["NEL"], approved: true });
    expect(calls.some((c) => c.what.endsWith("/assignment"))).toBe(false);
    const toast = (await screen.findByText("Approved Nel ASA.")).closest(".toast") as HTMLElement;
    fireEvent.click(within(toast).getByRole("button", { name: /Undo/ }));
    await waitFor(() => expect(calls.filter((c) => c.what === `PUT ${T}/clear`).map((c) => (c.body as { approved: boolean }).approved)).toEqual([true, false]));
  });

  it("does not carry a typed note to the company the arrow key picks next", async () => {
    show(theme(1, 3));
    fireEvent.click(await screen.findByRole("button", { name: /^All/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Green Hydrogen Systems" }));
    const note = await screen.findByLabelText("Note");
    fireEvent.change(note, { target: { value: "Pilot plant only" } });
    (note as HTMLTextAreaElement).blur();
    fireEvent.keyDown(document.body, { key: "ArrowDown" });
    expect(await screen.findByRole("heading", { name: "Nel ASA" })).toBeTruthy();
    expect((screen.getByLabelText("Note") as HTMLTextAreaElement).value).toBe("");
  });

  it("approves with the note, and a toast offers Undo", async () => {
    show(theme(1, 3));
    fireEvent.click(await screen.findByRole("button", { name: "Green Hydrogen Systems" }));
    fireEvent.change(await screen.findByLabelText("Note"), { target: { value: "Pilot plant only" } });
    fireEvent.click(screen.getByRole("button", { name: "Approve A" }));
    expect(await sent(`POST ${T}/companies/GHS/assignment`)).toEqual({ decision: "belongs", note: "Pilot plant only" });
    const toast = (await screen.findByText("Approved Green Hydrogen Systems.")).closest(".toast") as HTMLElement;
    fireEvent.click(within(toast).getByRole("button", { name: /Undo/ }));
    await waitFor(() => expect(calls.filter((c) => c.what === `POST ${T}/companies/GHS/assignment`).map((c) => (c.body as { decision: string }).decision)).toEqual(["belongs", "open"]));
  });

  it("approves with the key A, but not while a note is typed", async () => {
    show(theme(1, 3));
    fireEvent.click(await screen.findByRole("button", { name: "Green Hydrogen Systems" }));
    const note = await screen.findByLabelText("Note");
    note.focus();
    fireEvent.keyDown(note, { key: "a" });
    expect(calls).toEqual([]);
    (note as HTMLTextAreaElement).blur();
    fireEvent.keyDown(document.body, { key: "a" });
    await sent(`POST ${T}/companies/GHS/assignment`);
  });

  it("cannot approve a company without a level and says how to give it one", async () => {
    answers[`GET ${T}/ratings`] = [UNCLEAR];
    show(theme(1, 0));
    fireEvent.click(await screen.findByRole("button", { name: "Sungrow" }));
    expect(await screen.findByText("ARP has no level for it. Choose one with Change.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Approve A" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("needs a reason for an override and sends the level", async () => {
    show(theme(1, 3));
    fireEvent.click(await screen.findByRole("button", { name: "Green Hydrogen Systems" }));
    fireEvent.click(await screen.findByRole("button", { name: /Change/ }));
    const save = screen.getByRole("button", { name: /Save change/ }) as HTMLButtonElement;
    fireEvent.change(screen.getByLabelText("Level"), { target: { value: "Medium" } });
    expect(save.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Why?"), { target: { value: "Segment note" } });
    fireEvent.click(save);
    expect(await sent(`POST ${T}/ratings/GHS/correction`)).toEqual({ rating: "Medium", reason: "Segment note", non_public: false });
  });

  it("rejects an unclear level that nobody decided by a correction to None", async () => {
    answers[`GET ${T}/ratings`] = [UNCLEAR];
    show(theme(1, 0));
    fireEvent.click(await screen.findByRole("button", { name: "Sungrow" }));
    fireEvent.click(await screen.findByRole("button", { name: /Reject/ }));
    expect(await sent(`POST ${T}/ratings/SUN/correction`)).toEqual({ rating: "None", reason: "Rejected in Review", non_public: false });
  });

  it("approves a whole group of clear results at once", async () => {
    show(theme(1, 1));
    expect(await screen.findByText("Clear results")).toBeTruthy();
    expect(screen.queryByText(/Read, no link to the theme/)).toBeNull();
    const approveAll = await screen.findByRole("button", { name: "Approve all 1" });
    expect(approveAll.classList.contains("secondary")).toBe(true); // ten-small-ux-findings AC-32: only Next: Result is blue
    fireEvent.click(approveAll);
    expect(await sent(`PUT ${T}/clear`)).toEqual({ company_ids: ["NEL"], approved: true });
    expect(screen.getByText(/Approved by ana at/)).toBeTruthy();
    expect(screen.getByText("2 companies have no report. They are not part of the list.")).toBeTruthy();
  });

  it("approves several selected companies and names the ones without a level", async () => {
    answers[`GET ${T}/ratings`] = [B, UNCLEAR];
    show(theme(2, 0));
    fireEvent.click(await screen.findByRole("checkbox", { name: "Select Green Hydrogen Systems" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select Sungrow" }));
    expect(screen.getByRole("button", { name: "Approve 2" }).classList.contains("secondary")).toBe(true); // ten-small-ux-findings AC-32
    fireEvent.click(screen.getByRole("button", { name: "Approve 2" }));
    await sent(`POST ${T}/companies/GHS/assignment`);
    expect(await screen.findByText("1 has no level and stays open.")).toBeTruthy();
    expect(calls.some((c) => c.what.includes("SUN"))).toBe(false);
  });

  it("says once that nothing needs a decision, with few rows and with many", async () => {
    answers[`GET ${T}/ratings`] = [A];
    show(theme(0, 3));
    await screen.findByRole("heading", { name: "Nothing left to review" });
    expect(screen.getAllByText(/Nothing needs a decision|Nothing here/)).toHaveLength(1);
    cleanup();
    answers[`GET ${T}/ratings`] = Array.from({ length: 12 }, (_, i) => rating(`C${i}`, `Company ${i}`, { decision: "belongs" }));
    show(theme(0, 3));
    await screen.findByRole("heading", { name: "Nothing left to review" });
    expect(screen.getAllByText(/Nothing needs a decision|Nothing here/).map((e) => e.textContent)).toEqual(["Nothing needs a decision."]);
  });

  it("is done when nothing is open, and shows what was decided", async () => {
    answers[`GET ${T}/ratings`] = [rating("GHS", "Green Hydrogen Systems", { decision: "belongs" }), A];
    answers[`GET ${T}/clear`] = [{ group: "in_theme", companies: [{ company_id: "NEL", name: "Nel ASA", approved_by: "ana", approved_at: "2026-12-30T16:54:00Z" }] }];
    show(theme(0, 0));
    expect(await screen.findByRole("heading", { name: "Nothing left to review" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Next: Result" }).getAttribute("href")).toBe("#/rdLab/search/t1/1/result");
    expect(screen.getByRole("link", { name: "Next: Result" }).classList.contains("secondary")).toBe(false);
    const table = screen.getByRole("table", { name: "What you decided" });
    expect(within(table).getAllByRole("cell").map((c) => c.textContent)).toEqual(["1", "0", "0"]);
  });

  it("changes nothing while the list waits for approval", async () => {
    show(theme(0, 0, "in_review"));
    expect(await screen.findByText(/The list waits for approval/)).toBeTruthy();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.queryByRole("button", { name: /Approve all/ })).toBeNull();
  });
});

describe("Result", () => {
  it("says that what it shows is preliminary while Review is open", () => {
    render(<Preliminary theme={theme(1, 4)} />);
    expect(screen.getByRole("status").textContent).toContain("Preliminary. 1 point and 4 clear results are open.");
    cleanup();
    render(<Preliminary theme={theme(7, 0)} />);
    expect(screen.getByRole("status").textContent).toContain("Preliminary. 7 points are open.");
    cleanup();
    render(<Preliminary theme={theme(1, 0)} />);
    expect(screen.getByRole("status").textContent).toContain("Preliminary. 1 point is open.");
    cleanup();
    render(<Preliminary theme={theme(0, 1)} />);
    expect(screen.getByRole("status").textContent).toContain("Preliminary. 1 clear result is open.");
    cleanup();
    render(<Preliminary theme={theme(1, 1)} />);
    expect(screen.getByRole("status").textContent).toContain("Preliminary. 1 point and 1 clear result are open.");
    cleanup();
    render(<Preliminary theme={theme(0, 0)} />);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("puts a company left out for having no report under the filters", () => {
    const left = { company_id: "D", name: "Delta", stopped_at: "filters", reason: "no_report", outcome: null, detail: "ARP has no report of this company, and you left these out." } as unknown as StageCompany;
    const filters = fieldsOf([left], false).find((f) => f.stage === "filters")!;
    expect(filters.out.map((c) => c.company_id)).toEqual(["D"]);
    expect(filters.reasons).toEqual([["No report found", 1]]);
  });

  it("names the way that found a company", () => {
    render(<FoundBy rating={{ found_by: ["code"] }} />);
    expect(screen.getByText("Found by: industry.")).toBeTruthy();
    cleanup();
    render(<FoundBy rating={{ found_by: null }} />);
    expect(document.body.textContent).toBe("");
  });

  const stopped = (company_id: string, stopped_at: StageCompany["stopped_at"], reason: StageCompany["reason"]) => ({ company_id, name: company_id, stopped_at, reason, outcome: null, detail: null }) as StageCompany;
  const goes = (company_id: string) => ({ company_id, name: company_id, stopped_at: null, reason: null, outcome: "High", detail: null }) as StageCompany;

  it("calls the search stage Search when ways beyond the search words were used, and shows the reranker only when it left a company out", () => {
    const rows = [goes("A"), stopped("B", "words", "not_found"), stopped("C", "words", "not_found"), stopped("D", "words", "not_found")];
    const by = (fields: ReturnType<typeof fieldsOf>) => fields.map((f) => `${f.name}: ${f.button}`);
    expect(by(fieldsOf(rows, true, true))).toEqual(["Report: None dropped out", "Search: 3 dropped out", "Theme check: None dropped out"]);
    expect(fieldsOf(rows, true)[1].name).toBe("Search words");
    expect(fieldsOf(rows, true, true)[1].reasons).toEqual([["Not found by any way", 3]]);
    expect(by(fieldsOf([goes("A"), stopped("B", "models", "screened_out")], true))).toEqual(["Report: None dropped out", "Search words: None dropped out", "Reranker and NLI: 1 dropped out", "Theme check: None dropped out"]);
  });

  it("puts the ways of the run in the line of the settings", () => {
    const used = { search_words: false, can_find: ["words", "code"], must_match: [], code_must_match: false } as never;
    expect(searchClause(used)).toBe("found by any of: search words, industry");
    expect(searchClause({ search_words: true, can_find: [], must_match: ["meaning"], code_must_match: false } as never)).toBe("must match: search words, similar meaning");
  });

  it("keeps the old line for a run without ways", () => {
    const scope = { regions: [], sectors: [], industry_codes: [], without_code: true, links: null } as never;
    expect(settingsLine(scope, null, true)).toContain("search words must match");
    expect(settingsLine(scope, null, true, { search_words: true, can_find: [], must_match: [], code_must_match: false } as never)).toContain("search words must match");
  });
});

it("says after 30 s that a decision on a company got no answer (spec recheck-findings, AC-13)", async () => {
  answers[`GET ${T}/values`] = null;
  show(theme(1, 3));
  fireEvent.click(await screen.findByRole("button", { name: "Green Hydrogen Systems" }));
  await waitFor(() => expect((screen.getByRole("button", { name: "Approve A" }) as HTMLButtonElement).disabled).toBe(false));
  answerWrites(/assignment$/, never);
  await pressUnanswered(() => screen.getByRole("button", { name: "Approve A" }));
});
