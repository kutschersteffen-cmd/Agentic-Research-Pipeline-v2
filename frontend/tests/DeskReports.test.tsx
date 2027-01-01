// Spec engagement-desk, slice 8: the list of reports, a new one, and one report from draft to approved, against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useParams } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ReportsPage } from "../src/features/stewardiq/desk/reports/ReportsPage";
import { classCounts, figureRows, stateText, type Report } from "../src/features/stewardiq/desk/reports/reports";

const YEAR = new Date().getUTCFullYear();
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const FIGURES = { entities: 1, engagements: 2, by_pillar: { E: 2, S: 0, G: 0, none: 0 }, with_goal_and_contacts: { n: 0, of: 0, pct: null }, steps: { "Goal set": 2, Delivered: 0 }, escalated: 0, goals_reached: 0 };
const CASE = { engagement_id: "e1", company_id: "isin_A", version: 3, company: "Steel company", released: false, content: {} };
const DRAFT = {
  id: "r1", version: 4, kind: "annual", year: YEAR, title: `Annual stewardship report ${YEAR}`, audience: "Public", due: null, state: "draft", authors: ["ana"], sent_back: null, approved_by: null, approved_at: null,
  open_points: [{ section: "next", question: "Which steps and promises are open?", proposal: "One company, AI: a promise is open." }], figures: FIGURES, case_studies: [],
  sections: [{ key: "summary", title: "What we did", text: "We held 2 engagements.", from_record: true }, { key: "next", title: "What comes next", text: "", from_record: false }],
} as unknown as Report;
const LINE = { id: "r1", kind: "annual", year: YEAR, title: DRAFT.title, audience: "Public", due: null, state: "draft", open_points: 2, authors: ["ana"] };

const TALKS = Array.from({ length: 12 }, (_, n) => ({ engagement_id: `t${n}`, company: `Company ${n}`, theme: "Nature", theme_id: "nature", goal: `Goal ${n}`, purpose: "change", step: "Contacted", result: null }));

let report: Report;
let sent: { path: string; body: Record<string, unknown> }[];
let second: boolean;
const signIn = (user_id: string, role: string, roles = ["holdings_reader"]) =>
  setMe({ user_id, name: user_id, role, roles, entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);

beforeEach(() => {
  [report, sent, second] = [DRAFT, [], true];
  signIn("ana", "analyst");
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (request.method === "DELETE") { sent.push({ path: pathname, body: {} }); return new Response(null, { status: 204 }); }
    if (request.method !== "GET") {
      sent.push({ path: pathname, body: await request.json().catch(() => ({})) });
      if (pathname.endsWith("/approve")) report = { ...report, state: "approved", approved_by: "ben", approved_at: "2026-12-23T10:00:00Z" };
      return json(report);
    }
    if (pathname.endsWith("/desk/reports")) return json([LINE]);
    if (pathname.endsWith("/desk/reports/r1")) return json(report);
    if (pathname.endsWith("/desk/settings")) return json({ version: 1, no_reply_days: 60, second_reader_reports: second });
    if (pathname.endsWith("/desk/engagements")) return json({ engagements: new URL(request.url).searchParams.get("state") === "open" ? TALKS : [] });
    if (pathname === "/api/portfolio/portfolios") return json([{ portfolio_id: "p1", name: "Fund One" }]);
    return json({}, 404);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

const Page = () => <ReportsPage id={useParams().id} />;
const open = (path = "") => render(
  <QueryClientProvider client={createQueryClient()}>
    <MemoryRouter initialEntries={[`/stewardiq/reports/reports${path}`]}><Routes><Route path="/stewardiq/reports/reports/:id?" element={<Page />} /></Routes></MemoryRouter>
  </QueryClientProvider>,
);
const button = async (name: string) => await screen.findByRole("button", { name }) as HTMLButtonElement;
const last = () => sent[sent.length - 1];

describe("the list", () => {
  it("shows what is open and which yearly reports nobody has started", async () => {
    open();
    expect(await screen.findByText("2 points open")).toBeTruthy();
    expect(screen.getAllByText("Not started")).toHaveLength(2); // the annual one is there
    expect(screen.getByRole("link", { name: "Standard reports" }).getAttribute("href")).toBe("#/reports");
    expect(screen.getByRole("link", { name: "Engagement ledger" }).getAttribute("href")).toBe("#/stewardiq/reports/ledger"); // Layer A and B are tabs of Reports
    expect(screen.getByRole("link", { name: "Outcome texts" }).getAttribute("href")).toBe("#/stewardiq/reports/outcomes");
  });
  it("names every state", () => {
    expect([["draft", 0], ["draft", 1], ["in_review", 0], ["approved", 0]].map(([state, open_points]) => stateText({ state, open_points } as Parameters<typeof stateText>[0]))).toEqual(["Draft", "1 point open", "Being read", "Approved"]);
  });
  it("writes a figure of 0 as 0 and a missing one in words", () => {
    const rows = Object.fromEntries(figureRows(FIGURES as Parameters<typeof figureRows>[0]));
    expect([rows.Escalated, rows["With a goal and more than one contact"], rows["Reached: Delivered"]]).toEqual(["0", "Not recorded", "0"]);
  });
});

describe("a new report", () => {
  it("asks a client report for its portfolios", async () => {
    open("/new");
    fireEvent.click(await screen.findByLabelText("Client report"));
    fireEvent.click(await screen.findByLabelText("Fund One"));
    fireEvent.click(await button("Create"));
    await waitFor(() => expect(last()?.body).toEqual({ kind: "client", year: YEAR, due: null, portfolio_ids: ["p1"] }));
  });
  it("asks a VOICE influence report for its portfolios too", async () => {
    open(`/new?kind=voice&year=${YEAR}`);
    fireEvent.click(await screen.findByLabelText("Fund One"));
    fireEvent.click(await button("Create"));
    await waitFor(() => expect(last()?.body).toEqual({ kind: "voice", year: YEAR, due: null, portfolio_ids: ["p1"] }));
  });
  it("ticks a portfolio by a press on its name (ten-small-ux-findings AC-53)", async () => {
    open(`/new?kind=voice&year=${YEAR}`);
    fireEvent.click(await screen.findByText("Fund One"));
    expect((screen.getByLabelText("Fund One") as HTMLInputElement).checked).toBe(true);
  });
  it("offers no client report without access to holdings", async () => {
    signIn("cem", "analyst", []);
    open("/new");
    expect(await screen.findByText("A client report needs access to holdings.")).toBeTruthy();
    expect(screen.queryByLabelText("Client report")).toBeNull();
  });
});

describe("one report", () => {
  it("fills an open point from the record and cannot be sent before", async () => {
    open("/r1");
    expect((await button("Send for reading")).disabled).toBe(true);
    fireEvent.click(await button("Use the record"));
    await waitFor(() => expect(last()?.body).toEqual({ version: 4, sections: [{ key: "next", text: "One company, AI: a promise is open." }] }));
  });
  it("leads from a case study that is not released to its page", async () => {
    report = { ...DRAFT, case_studies: [CASE], open_points: [{ section: "case_studies", question: "The case study of Steel company is not released." }] } as unknown as Report;
    open("/r1");
    expect(await screen.findByText("The case study of Steel company is not released.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Steel company" }).getAttribute("href")).toBe("#/stewardiq/reports/case-studies/isin_A/e1");
  });
  it("finds an engagement by search and adds its case study", async () => {
    open("/r1");
    fireEvent.click(await button("Add a case study"));
    fireEvent.change(await screen.findByRole("searchbox", { name: "Search engagements" }), { target: { value: "goal 7" } });
    expect(screen.queryByText("Company 3")).toBeNull();
    fireEvent.click(await button("Add the case study of Company 7, Nature"));
    await waitFor(() => expect(last()?.body).toEqual({ version: 4, sections: [], case_studies: [{ engagement_id: "t7" }] }));
  });
  it("deletes a draft only after asking", async () => {
    open("/r1");
    fireEvent.click(await button("Delete this draft"));
    expect(sent).toEqual([]);
    fireEvent.click(await button("Delete"));
    expect(await screen.findAllByText("Not started")).toHaveLength(2);
    expect(last().path).toBe("/api/engagement/desk/reports/r1");
  });
  it("is approved by an approver who did not write it", async () => {
    report = { ...DRAFT, state: "in_review", open_points: [] };
    signIn("ana", "approver");
    open("/r1");
    expect(await screen.findByText("An approver who did not write it approves it.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    cleanup();
    signIn("ben", "approver");
    open("/r1");
    fireEvent.click(await button("Approve"));
    expect(await screen.findByText(/^Approved by ben on/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Edit What we did" })).toBeNull();
    expect(await button("Make a new version")).toBeTruthy();
  });
  it("lets the author approve when Settings ask for no second reader", async () => {
    [report, second] = [{ ...DRAFT, state: "in_review", open_points: [] }, false];
    signIn("ana", "approver");
    open("/r1");
    expect(await button("Approve")).toBeTruthy();
  });
  it("only shows the report to a viewer", async () => {
    signIn("vic", "viewer");
    open("/r1");
    expect(await button("Download")).toBeTruthy();
    for (const name of ["Send for reading", "Use the record", "Edit What we did"]) expect(screen.queryByRole("button", { name })).toBeNull();
  });
});

describe("a VOICE influence report", () => {
  const CRITERIA = { request: "yes", follow_up: "yes", outcome: "yes", clues: "no", obstacle: "no_data", recognised: "no" };
  const GOAL = { engagement_id: "e1", company: "Company X", named: true, goal: "Publish a target", goal_type: "Strategic", role: "bilateral", started_on: "2026-01-05", contacts: 3, escalated: false, closed_on: `${YEAR}-02-01`, result: "reached", level: "3", level_name: "3 Probable", voice_class: "Contributory", criteria: CRITERIA, sources: [{ shows: "Change", source: "Press release, 1 Feb 2026" }] };
  const NO_LEVEL = { ...GOAL, engagement_id: "e2", company: "Steel company", named: false, goal_type: null, level: null, level_name: null, voice_class: null, sources: [] };
  const voiced = (goals: unknown[], open_goals: unknown[], unnamed: number) =>
    ({ ...DRAFT, kind: "voice", title: `VOICE influence report ${YEAR}`, sections: [], open_points: [], voice: { goals, open_goals, unnamed } }) as unknown as Report;

  it("shows the goals, their criteria and sources, and no case studies", async () => {
    report = voiced([GOAL, NO_LEVEL], [{ ...GOAL, company: "A company" }, { ...GOAL, company: "B company", started_with_engagement: true }], 1);
    open("/r1");
    expect(await screen.findByText(`2 goals closed in ${YEAR}, 1 of them at level 3 or higher. 2 goals still open.`)).toBeTruthy();
    expect(screen.getByText(/^1 company is shown without a name/)).toBeTruthy();
    const rows = (name: string) => Array.from(screen.getByRole("region", { name }).querySelectorAll("tbody tr"), (tr) => Array.from(tr.children, (td) => td.textContent));
    expect(rows(`Goals closed in ${YEAR}`)).toEqual([["Company X", "Publish a target", "Strategic", "Bilateral", "3 Probable", "Contributory"], ["Steel company", "Publish a target", "–", "Bilateral", "No level", "No class"]]);
    expect(rows("Criteria met")[0]).toEqual(["Company X", "Yes", "Yes", "Yes", "No", "No", "No"]);
    expect(rows("Sources")).toEqual([["Company X", "Change", "Press release, 1 Feb 2026"]]);
    expect(rows("Goals still open")).toEqual([["A company", "Publish a target", "Bilateral", "5 Jan 2026", "3"], ["B company", "Publish a target", "Bilateral", "5 Jan 2026 (engagement)", "3"]]);
    expect(screen.queryByText("Case studies", { selector: "h3" })).toBeNull();
    for (const format of ["PDF", "PowerPoint", "Excel"]) expect(await button(format)).toBeTruthy();
  });
  it("says so when nothing was closed", async () => {
    report = voiced([], [], 2);
    open("/r1");
    expect(await screen.findAllByText("No goal was closed in the year.")).toHaveLength(3);
    expect(screen.getByText(/^2 companies are shown/)).toBeTruthy();
  });
  it("counts the classes with their totals", () => {
    const { rows } = classCounts([{ voice_class: "Signal", goal_type: "Transparency" }, { voice_class: "Not an engagement", goal_type: null }]);
    expect(rows).toEqual([["Transformation", 0, 0, 0, 0, 0], ["Contributory", 0, 0, 0, 0, 0], ["Signal", 1, 0, 0, 0, 1], ["No influence", 0, 0, 0, 0, 0], ["No class", 0, 0, 0, 1, 1], ["All", 1, 0, 0, 1, 2]]);
  });
});
