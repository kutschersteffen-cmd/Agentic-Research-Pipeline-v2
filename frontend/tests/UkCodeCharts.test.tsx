// Spec uk-stewardship-report, slices 4 and 5: the charts and the key votes of the report under the UK Code, its preview and its slides.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { catalogue, filtersOf, widgetOf, withFilters, withWidget, wordsIn, type Chart, type Picture, type VotesChart } from "../src/features/stewardiq/desk/reports/charts";
import { ReportsPage } from "../src/features/stewardiq/desk/reports/ReportsPage";
import type { Report } from "../src/features/stewardiq/desk/reports/reports";
import { figuresOf } from "./engagementFigures.fixture";
import { PanelHost } from "./PanelHost";
import { cube, guidelines, line } from "./votingFixture";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const offer = (title: string) => catalogue().find((o) => o.title === title)!.make("p4");
const VOTES = { ...offer("Share against, by region"), id: "v1" } as VotesChart;
const STEPS: Chart = { ...offer("What engagements with a goal led to"), id: "d1" };
const asTable = (chart: Chart) => ({ ...chart, widget: { ...chart.widget, table: true } }) as Chart;
const KEY_VOTE = { item_id: "i1", company: "Acme AG", day: "2025-05-03", item: "Elect Ann Lee", proponent: "issuer", vote: "against", against_management: true, reason: "Not independent.", result: null };
const draft = (charts: Chart[], more: object = {}): Report => ({
  id: "r1", version: 4, kind: "uk_code", year: 2025, title: "UK Stewardship Code 2025", audience: "Financial Reporting Council", due: null, state: "draft", authors: ["ana"], sent_back: null, approved_by: null, approved_at: null,
  open_points: [], case_studies: [], figures: { entities: 0, engagements: 0, by_pillar: {}, with_goal_and_contacts: { n: 0, of: 0, pct: null }, steps: {}, escalated: 0, goals_reached: 0 },
  sections: [{ key: "key_votes", title: "Results of the key votes", text: "", from_record: false }],
  code: {
    sections: [{ key: "p4", title: "Principle 4: Rights and responsibilities", short: "4 Voting rights", parts: ["key_votes"] }],
    parts: [{ key: "key_votes", title: "Results of the key votes", question: "Which votes mattered most?", rhythm: "yearly", follows_record: false, kept: false, last: null, segments: [], same_pct: null, unchecked: false, sources: [], own_words_pct: null }],
    eligible_items: null, signature: null, drafting: null, draft_failed: false, check_failed: false, notes: [], requirements: [], charts, key_votes: [KEY_VOTE],
  }, ...more,
}) as unknown as Report;

const slide = (title: string, more: object = {}) => ({ title, lines: [], figures: [], charts: [], ...more });
const SLIDES: Record<string, object[]> = {
  board: [slide("UK Stewardship Code 2025"), slide("The year 2025 in figures", { figures: [{ name: "Items voted on", value: "5" }] }), slide("What did not succeed", { lines: ["Nothing recorded."] })],
  clients: [slide("Stewardship in 2025"), slide("How we voted", { lines: ["We voted.", "We said why."], charts: ["v1"] })],
};
let report: Report;
let kept: Picture[];
let sent: { path: string; body: Record<string, never> }[];
const signIn = (role: string) => setMe({ user_id: "ana", name: "ana", role, roles: [], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);

beforeEach(() => {
  [report, sent, kept] = [draft([VOTES, STEPS]), [], []];
  signIn("analyst");
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname, searchParams } = new URL(request.url);
    if (pathname.endsWith("/slides") && request.method === "GET") return json({ slides: SLIDES[searchParams.get("for")!] });
    if (request.method !== "GET") {
      const body = JSON.parse((await request.text()) || "null");
      sent.push({ path: pathname, body });
      if (body.charts) report = { ...report, version: report.version + 1, code: { ...report.code!, charts: body.charts } };
      return json(report);
    }
    if (pathname.endsWith("/votes/cube")) return json(cube());
    if (pathname.endsWith("/votes/guidelines")) return json(guidelines);
    if (pathname.endsWith("/votes")) return json({ items: [line({ item_id: "i1" }), line({ item_id: "i2", company: "Globex", issue: `Found ${searchParams.get("q")}` })], total: 2 });
    if (pathname.includes("/desk/figures/")) return json(figuresOf(Number(pathname.split("/").at(-1))));
    if (pathname.endsWith("/pictures")) return json(kept);
    return pathname.endsWith("/desk/reports/r1") ? json(report) : json({}, 404);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

const open = (query = "") => render(
  <QueryClientProvider client={createQueryClient()}>
    <MemoryRouter initialEntries={[`/r1${query}`]}><PanelHost><Routes><Route path="/:id" element={<ReportsPage id="r1" />} /></Routes></PanelHost></MemoryRouter>
  </QueryClientProvider>,
);
const chartsSent = () => (sent.at(-1)?.body.charts ?? []) as Chart[];

describe("the charts of the report under the UK Code", () => {
  it("edits a chart: another type, and the title follows what it shows until a person writes one", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit chart: Share against, by region" }));
    fireEvent.click(await screen.findByRole("button", { name: "Donut" }));
    await waitFor(() => expect(chartsSent()[0]?.widget).toMatchObject({ chart: "donut", measure: "items", title: "Votes by region" }));
    expect(chartsSent()[1]).toEqual(STEPS);
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Where we vote" } });
    await waitFor(() => expect(chartsSent()[0].widget.title).toBe("Where we vote"));
    fireEvent.change(screen.getByLabelText("What to show"), { target: { value: "sector" } });
    await waitFor(() => expect(chartsSent()[0].widget).toMatchObject({ group_by: "sector", title: "Where we vote" }));
  });
  it("stores no chart without a title", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit chart: Share against, by region" }));
    fireEvent.change(await screen.findByLabelText("Title"), { target: { value: " " } });
    await new Promise((done) => setTimeout(done, 600));
    expect(sent).toEqual([]);
  });
  it("adds any chart of the dashboards to the open section, opens its settings and removes it", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Add a chart" }));
    fireEvent.change(await screen.findByLabelText("Search charts"), { target: { value: "engagement by theme" } });
    expect(screen.queryByRole("button", { name: "Add Proxy season" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Add By theme" }));
    await waitFor(() => expect(chartsSent()).toHaveLength(3));
    expect(chartsSent()[2]).toMatchObject({ section: "p4", source: "desk", widget: { kind: "by_theme" } });
    fireEvent.click(await screen.findByRole("button", { name: "Remove widget" }));
    await waitFor(() => expect(chartsSent()).toHaveLength(2));
  });
  it("draws every chart for the reader and sends what it shows", async () => {
    report = draft([asTable(VOTES), asTable(STEPS)]);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Send for reading" }));
    await waitFor(() => expect(sent[0]?.path).toBe("/api/engagement/desk/reports/r1/review"), { timeout: 4000 });
    const { version, pictures } = sent[0].body as unknown as { version: number; pictures: Picture[] };
    expect([version, pictures.map((p) => [p.chart_id, p.title, p.png])]).toEqual([4, [["v1", "Share against, by region", null], ["d1", STEPS.widget.title, null]]]);
    expect(pictures[0].subtitle).toContain("2025");
    expect(pictures.every((p) => p.rows.length > 0 && p.rows.every((r) => r.length === p.columns.length))).toBe(true);
  });
  it("shows a sent report as it was read and says which chart a person may not see", async () => {
    kept = [{ chart_id: "v1", title: "As it was", subtitle: "Read on that day.", columns: ["Region", "Share"], rows: [["Mars", 1234.5]], png: null, words: "", total_rows: null }];
    report = draft([VOTES, STEPS], { state: "in_review" });
    open();
    expect(await screen.findByText("Mars")).toBeTruthy();
    expect(screen.getByText("1,234.5")).toBeTruthy();
    expect(screen.getByText("You may not see holdings.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Edit chart/ })).toBeNull();
  });
  it("closes the settings of a chart when the report is sent", async () => {
    report = draft([asTable(VOTES)]);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit chart: Share against, by region" }));
    expect(await screen.findByLabelText("Title")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Send for reading" }));
    report = { ...report, state: "in_review" }; // what the server answers
    await waitFor(() => expect(screen.queryByLabelText("Title")).toBeNull(), { timeout: 4000 });
    expect(sent).toHaveLength(1);
  });
  it("says nothing about holdings in the key figures", async () => {
    report = draft([{ ...offer("Key figures of the engagements"), id: "k1" }]);
    open();
    expect(await screen.findByText("Goals reached")).toBeTruthy();
    expect(screen.queryByText("Financed emissions")).toBeNull();
  });
  it("shows a chart whose title names a company as an open point of its section", async () => {
    report = draft([VOTES], { open_points: [{ section: "p4", question: "The chart “A” names Company X, but its case study is shown without its name.", proposal: null }] });
    open();
    expect(await screen.findByText(/^The chart “A” names Company X/)).toBeTruthy();
    expect(screen.getByRole("button", { name: /4 Voting rights.*open points/ })).toBeTruthy();
  });
  it("reads the words of a drawn chart, a cut name in full and no name that is only in a hint", () => {
    const drawn = document.createElement("section");
    drawn.innerHTML = `<div class="va-file-chart"><svg><text>Acme</text><text>Holding</text><text>Globex Internat…</text><rect data-tip="Globex International, 3"></rect><rect data-tip="Hidden AG, 1"></rect></svg></div><div class="va-file-table">Initech</div>`;
    expect(wordsIn(drawn).trim()).toBe("Acme Holding Globex Internat…\nGlobex International, 3");
    expect(wordsIn(document.createElement("section"))).toBe("");
  });
  it("offers a viewer no file of a draft, because only the browser of its authors draws it", async () => {
    signIn("viewer");
    open();
    expect(await screen.findByText("Share against, by region")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Download" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Add a chart" })).toBeNull();
  });
  it("counts the year of the report unless the chart says otherwise, and stores only the difference", () => {
    expect(filtersOf(VOTES, 2025)).toEqual({ source: ["vds"], year: ["2025"] });
    const other = withFilters(VOTES, { source: ["vds"], year: ["2024", "2025"], month: ["5"], region: ["Europe (ex-UK)"], against_only: true }, 2025);
    expect(other.filters).toMatchObject({ source: [], year: [2024, 2025], month: [5], region: ["Europe (ex-UK)"], against_only: true });
    expect(filtersOf(other, 2025)).toEqual({ source: ["vds"], year: ["2024", "2025"], month: ["5"], region: ["Europe (ex-UK)"], against_only: true });
    expect(withFilters(other, { source: ["vds"], year: ["2025"] }, 2025).filters).toEqual(VOTES.filters);
    expect(withWidget(VOTES, { ...widgetOf(VOTES), more: ["meetings"] }).widget.title).toBe("Share against, by region");
  });
  it("offers every chart once and none that is a page of its own", () => {
    const titles = catalogue().map((o) => o.title);
    expect(new Set(titles).size).toBe(titles.length);
    expect(titles).not.toContain("Vote lines");
    expect(catalogue()[0].title).toBe("A new chart of votes");
  });
});

describe("the key votes and the preview", () => {
  it("takes the result of a vote from a person and adds another one", async () => {
    open();
    fireEvent.change(await screen.findByLabelText("Result: Acme AG, Elect Ann Lee"), { target: { value: "passed" } });
    await waitFor(() => expect(sent[0]?.body).toEqual({ version: 4, sections: [], key_votes: [{ item_id: "i1", result: "passed" }] }));
    fireEvent.click(screen.getByRole("button", { name: "Add a key vote" }));
    fireEvent.change(await screen.findByLabelText("Search our votes"), { target: { value: "pay" } });
    fireEvent.click(await screen.findByRole("button", { name: "Add the vote at Globex: Found pay" }));
    await waitFor(() => expect(sent[1]?.body.key_votes).toEqual([{ item_id: "i1", result: null }, { item_id: "i2", result: null }]));
    expect(screen.queryByRole("button", { name: /^Add the vote at Acme/ })).toBeNull(); // named already
  });
  it("shows the whole report on pages and what is open where it belongs", async () => {
    report = draft([asTable(STEPS)], { open_points: [{ section: "key_votes", question: "How did this vote end?" }] });
    open("?view=preview");
    const page = within(await screen.findByRole("region", { name: "Principle 4: Rights and responsibilities" }));
    expect(page.getByText("1 point is still open here.")).toBeTruthy();
    expect(page.getByText("We voted: Against. Management recommended otherwise.")).toBeTruthy();
    expect(page.getByText("Not said yet")).toBeTruthy();
    expect(await page.findByText(STEPS.widget.title)).toBeTruthy();
    expect(page.queryByRole("combobox")).toBeNull();
  });
});

describe("the slides", () => {
  it("shows both sets as the server says them and sends the charts on them for the PowerPoint", async () => {
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
    report = draft([asTable(VOTES), asTable(STEPS)]);
    open("?view=slides");
    expect((await screen.findByRole("heading", { name: "The year 2025 in figures" })).closest("li")?.textContent).toContain("Items voted on5Draft2");
    fireEvent.click(screen.getByRole("button", { name: "Clients" }));
    expect(await screen.findByText("We said why.")).toBeTruthy();
    expect(screen.queryByText("Nothing recorded.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "PowerPoint" }));
    await waitFor(() => expect(sent[0]?.path).toBe("/api/engagement/desk/reports/r1/slides"), { timeout: 4000 });
    expect((sent[0].body.pictures as unknown as Picture[]).map((p) => p.chart_id)).toEqual(["v1"]);
  });
  it("offers a viewer the slides without the file", async () => {
    signIn("viewer");
    open("?view=slides&for=clients");
    expect(await screen.findByRole("heading", { name: "How we voted" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "PowerPoint" })).toBeNull();
  });
});
