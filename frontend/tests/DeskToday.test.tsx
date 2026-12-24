// Spec engagement-desk, slice 5: Today, Log contact and the search against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { logPath, stepAfter } from "../src/features/stewardiq/desk/contacts";
import { LogContactPage } from "../src/features/stewardiq/desk/LogContactPage";
import { TodayPage } from "../src/features/stewardiq/desk/TodayPage";
import { actPath, type Line } from "../src/features/stewardiq/desk/today";
import { ContactPage } from "../src/features/data_hub/companies/ContactPage";
import { PanelHost } from "./PanelHost";

const YEAR = new Date().getUTCFullYear();
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const LINE = { category: "missed", company_uuid: "c-a", company: "Alpha Steel", engagement_id: "e1", due: "2026-01-02", days: 3, note: "Last contact 2026-01-01", meeting_id: null, event_id: null };
const NOTHING = { waiting: [], next: [], calendar: null, setup: null };
const OBJECTIVE = { objective_id: "o1", description: "Publish a plan", target_date: "2099-01-01" };
const OPEN = { engagement_id: "e1", company_id: "isin_A", theme: "AI", open: true, step: "Contacted", steps: [], promises: [], objectives: [OBJECTIVE] };
const CONTACT = {
  contact_id: "c1", engagement_id: "e1", theme: "AI", kind: "shareholder_meeting", title: "Shareholder meeting", date: "2026-05-01", summary: "We asked.", step_after: "Contacted",
  points: [{ question: "Who checks?", answer: "Audit" }, { question: "Which loans?", answer: null }], attachments: [], answered: true, simulated: false,
};

type Sent = { path: string; body: Record<string, unknown> };
let sent: Sent[];
let ready: boolean;
let today: Record<string, unknown>;
let engagements: unknown[];
let answer: Record<string, unknown>; // to a POST, by the end of its path
let failOnce: string | null;

beforeEach(() => {
  [sent, ready, today, engagements, failOnce] = [[], false, NOTHING, [OPEN], null];
  answer = {};
  setMe({ user_id: "u", name: "Ana", role: "analyst", roles: ["holdings_reader"], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname, searchParams } = new URL(request.url);
    if (request.method !== "GET") {
      if (pathname.endsWith("/meetings/text")) return json({ detail: "This file has no readable text. Paste the text instead." }, 422);
      sent.push({ path: pathname, body: await request.json().catch(() => ({})) });
      if (failOnce && pathname.endsWith(failOnce)) { failOnce = null; return json({ detail: "Try again" }, 500); }
      const key = Object.keys(answer).find((end) => pathname.endsWith(end));
      return key ? json(answer[key], 201) : json({}, 404);
    }
    if (pathname.endsWith("/desk/today")) return json({ ...today, scope: searchParams.get("scope") });
    if (pathname.endsWith("/versions")) return json([{ version: 1, at: "2026-01-02", cause: "Goal set" }, { version: 2, at: "2026-05-01", cause: pathname.includes("/e2/") ? "Shareholder meeting" : "Call" }]);
    if (pathname.endsWith("/desk/engagements")) return json({ engagements: (engagements as object[]).map((e) => ({ company_uuid: "c-a", ...e })) });
    if (pathname.endsWith("/desk/model")) return json({ ready });
    if (pathname.endsWith("/desk/search")) return json({ companies: [], people: [{ name: "R. Lind", company_uuid: "c-a", company: "Alpha Steel" }], contacts: [{ contact_id: "c1", company_uuid: "c-a", company: "Alpha Steel", title: "Call", date: "2026-05-01" }] });
    if (pathname.includes("/desk/lists/")) return json({ year: YEAR, version: 1, holdings_as_of: null, held_companies: null, history: [], companies: [{ company_uuid: "c-a", themes: ["ai", ...sent.flatMap((s) => (s.body.add_to_list as { themes: string[] } | null)?.themes ?? [])], individual_theme: null, lead: "Ben" }] });
    if (pathname.endsWith("/ledger")) return json({ head: { id: "c-a", name: "Alpha Steel" }, tab: "profile", content: {} });
    if (pathname.endsWith("/meetings")) return json({ meetings: [] });
    if (pathname.endsWith("/stewardship")) return json({ programmes: [], engagements, contacts: [CONTACT] });
    if (pathname === "/api/companies") return json([{ id: "c-a", name: "Alpha Steel", identifiers: [] }]);
    if (pathname === "/api/companies/c-a") return json({ id: "c-a", name: "Alpha Steel", identifiers: [] });
    return json({}, 404);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

const open = (path: string) => render(
  <QueryClientProvider client={createQueryClient()}>
    <MemoryRouter initialEntries={[path]}><PanelHost><Routes>
      <Route path="/stewardiq" element={<TodayPage />} /><Route path="/stewardiq/log" element={<LogContactPage />} />
      <Route path="/contact" element={<ContactPage companyRef="c-a" contactId="c1" />} />
    </Routes></PanelHost></MemoryRouter>
  </QueryClientProvider>,
);
const LOG = logPath({ company: "c-a" }).slice(1);
const press = async (name: string) => fireEvent.click(await screen.findByRole("button", { name }));
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const lastBody = () => sent[sent.length - 1].body;

describe("Today", () => {
  it("leads every waiting line to where it is done", async () => { // AC-74
    today = { ...NOTHING, waiting: [{ ...LINE, kind: "next_step", text: "Call the chair", action: "Log contact" }, { ...LINE, kind: "promise", text: "Publish the audits", action: "Check" }] };
    open("/stewardiq");
    expect((await screen.findByRole("link", { name: "Log contact" })).getAttribute("href")).toBe("#/stewardiq/log?company=c-a&engagement=e1");
    expect(screen.getByRole("link", { name: "Check" }).getAttribute("href")).toBe("#/engagements/e1");
    expect(screen.queryByText("Nothing is waiting for you.")).toBeNull();
  });
  it("offers the next companies when nothing waits", async () => { // AC-75
    today = { ...NOTHING, next: [{ company_uuid: "c-b", company: "Beta Power", themes: ["ai"] }] };
    open("/stewardiq");
    expect(await screen.findByText("Nothing is waiting for you.")).toBeTruthy();
    expect(screen.getByText("Beta Power")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Log contact" }).getAttribute("href")).toBe("#/stewardiq/log?company=c-b");
  });
  it("shows the four steps while there is no list", async () => { // AC-76
    today = { ...NOTHING, setup: { holdings: true, guidelines: false, first_contact: false } };
    open("/stewardiq");
    expect(await screen.findByRole("heading", { name: "Set up in four steps" })).toBeTruthy();
    expect(screen.getAllByText(/^Done: /)).toHaveLength(1);
    expect(screen.queryByRole("group", { name: "Category" })).toBeNull();
  });
  it("counts each category and shows the one that is picked", async () => { // TC-1
    today = { ...NOTHING, waiting: [{ ...LINE, kind: "promise", text: "Publish the audits", action: "Check" }, { ...LINE, category: "stalled", kind: "stalled", text: "Set a target", action: "Open", due: null, days: 200, note: null }] };
    open("/stewardiq");
    const missed = await screen.findByRole("button", { name: "1Missed timelines" });
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["Missed timelines", "Stalled"]);
    expect(screen.getByText("3 days late")).toBeTruthy();
    expect(screen.getByText("Last contact 1 Jan 2026")).toBeTruthy();
    fireEvent.click(missed);
    expect(screen.queryByText("Set a target")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "0Meetings" }));
    expect(screen.getByText("No meeting is planned, and none is without an entry.")).toBeTruthy();
    expect(screen.getByLabelText("Load calendar")).toBeTruthy();
  });
  it("looks 30 days ahead, or further when asked", async () => { // TC-3
    const ahead = { ...LINE, category: "approaching", kind: "promise", action: "Prepare" };
    today = { ...NOTHING, waiting: [{ ...ahead, text: "Soon", days: 30 }, { ...ahead, text: "Later", days: 31 }] };
    open("/stewardiq");
    expect(await screen.findByText("Soon")).toBeTruthy();
    expect(screen.queryByText("Later")).toBeNull();
    await press("60 days");
    expect(screen.getByText("Later")).toBeTruthy();
    expect(screen.getByRole("button", { name: "2Approaching timelines" })).toBeTruthy();
  });
  it("logs a forgotten meeting on its day and can leave it out", async () => { // TC-10, TC-12
    today = { ...NOTHING, waiting: [{ ...LINE, category: "meetings", kind: "unlogged", text: "Climate call", action: "Log contact", event_id: "v1" }] };
    open("/stewardiq");
    expect((await screen.findByRole("link", { name: "Log contact" })).getAttribute("href")).toBe("#/stewardiq/log?company=c-a&engagement=e1&date=2026-01-02");
    await press("Not needed");
    await waitFor(() => expect(sent.map((s) => s.path)).toEqual(["/api/engagement/desk/calendar/events/v1/dismiss"]));
  });
  it("starts with one's own, or with the team where nobody signs in", async () => {
    open("/stewardiq");
    expect((await screen.findByRole("button", { name: "Mine" })).getAttribute("aria-pressed")).toBe("true");
    cleanup();
    setMe({ user_id: "dev", name: "dev", role: "approver", roles: [], entitled_sources: null, wall_id: null, approves_own: true } as Parameters<typeof setMe>[0]);
    open("/stewardiq");
    expect((await screen.findByRole("button", { name: "Whole team" })).getAttribute("aria-pressed")).toBe("true");
  });
  it("finds people and contacts", async () => {
    open("/stewardiq");
    type("Search the desk", "lind");
    expect((await screen.findByRole("link", { name: /R\. Lind/ })).getAttribute("href")).toBe("#/companies/c-a/stewardship");
    type("Search the desk", "");
    expect(screen.queryByRole("region", { name: "Found" })).toBeNull();
  });
});

describe("Log contact", () => {
  it("works by hand without a model, says what changed and starts again empty", async () => { // AC-77, AC-79
    answer = { "/contacts": { contact_id: "c9" } };
    open(LOG);
    expect(await screen.findByText("No model is set up. Fill in by hand.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Read notes" }) as HTMLButtonElement).disabled).toBe(true);
    type("Notes", "They named the budget.");
    await press("Fill in by hand");
    await screen.findByLabelText("Engagement");
    type("What was said", "They will publish a plan.");
    expect(screen.getByText("Acknowledged")).toBeTruthy();
    type("Promise", "Publish the plan");
    expect(screen.getByText("Promised")).toBeTruthy();
    await press("Save");
    expect(await screen.findByText(`Counts as engaged in ${YEAR}`)).toBeTruthy();
    expect(screen.getByText("Contacted, now Promised")).toBeTruthy();
    expect(await screen.findByText("Version 2, Call")).toBeTruthy();
    expect(lastBody()).toMatchObject({ engagement_id: "e1", kind: "call", summary: "They will publish a plan.", notes: "They named the budget.", promise: { text: "Publish the plan", due: null }, next_step: null, answered: false });
    fireEvent.click(screen.getByRole("link", { name: "Log another contact" }));
    expect((await screen.findByLabelText("Notes") as HTMLTextAreaElement).value).toBe("");
  });
  it("shows the next buttons, not yet usable, and why while no company is chosen", async () => {
    open("/stewardiq/log");
    const read = await screen.findByRole("button", { name: "Read notes", description: "Choose a company first." });
    expect((read as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: /Shareholder meeting/ }));
    expect(screen.getByRole("button", { name: "Read and summarize", description: "Choose a company first." })).toBeTruthy();
  });

  it("keeps what was typed when the company or the kind changes", async () => {
    open("/stewardiq/log");
    type("Notes", (await screen.findByLabelText("Notes")) && "They named the budget.");
    type("Company", "Alpha");
    fireEvent.click(await screen.findByRole("button", { name: /Alpha Steel/ }));
    fireEvent.click(screen.getByLabelText("E-mail or letter"));
    expect((screen.getByLabelText("Notes") as HTMLTextAreaElement).value).toBe("They named the budget.");
    fireEvent.click(screen.getByLabelText("Shareholder meeting"));
    type("Our questions", "Who checks?");
    fireEvent.click(screen.getByRole("button", { name: "Choose another" }));
    expect((screen.getByLabelText("Our questions") as HTMLTextAreaElement).value).toBe("Who checks?");
  });
  it("ends the step the contact was logged for, unless the person says otherwise", async () => {
    [engagements, answer] = [[{ ...OPEN, next_step: { text: "Ask again", due: "2026-01-02" } }], { "/contacts": { contact_id: "c9" } }];
    open(LOG);
    await press("Fill in by hand");
    const done = await screen.findByLabelText(/^Ask again, .* is done$/) as HTMLInputElement;
    expect(done.checked).toBe(true);
    type("What was said", "They called back.");
    await press("Save");
    expect(await screen.findByText(/^Ask again, /)).toBeTruthy();
    expect(lastBody()).toMatchObject({ next_step: null, next_step_done: true });
  });
  it("forgets a tick set by hand when another engagement is chosen", async () => {
    const step = (text: string) => ({ next_step: { text, due: "2999-01-02" } });
    engagements = [{ ...OPEN, ...step("Ask again") }, { ...OPEN, engagement_id: "E-other", ...step("Read the plan") }];
    open(LOG);
    await press("Fill in by hand");
    fireEvent.click(await screen.findByLabelText(/^Ask again, .* is done$/));
    type("Engagement", "E-other");
    expect((screen.getByLabelText(/^Read the plan, .* is done$/) as HTMLInputElement).checked).toBe(false);
  });
  it("counts a letter only once the company answered", async () => { // AC-80
    answer = { "/contacts": { contact_id: "c9" } };
    open(LOG);
    fireEvent.click(await screen.findByLabelText("E-mail or letter"));
    fireEvent.click(screen.getByLabelText("Letter"));
    await press("Fill in by hand");
    await screen.findByLabelText("Engagement");
    type("What was said", "We asked again.");
    await press("Save");
    expect(await screen.findByText("Written, no reply")).toBeTruthy();
    expect(lastBody()).toMatchObject({ kind: "letter", answered: false });
  });
  it("shows the passage behind each proposal of the model", async () => {
    [ready, answer] = [true, { "/notes/read": { fields: [{ name: "promise", value: "Publish the plan", passage: "we will publish the plan" }] } }];
    open(LOG);
    type("Notes", (await screen.findByLabelText("Notes")) && "we will publish the plan");
    await waitFor(() => expect((screen.getByRole("button", { name: "Read notes" }) as HTMLButtonElement).disabled).toBe(false));
    await press("Read notes");
    expect(await screen.findByText("From the notes: “we will publish the plan”")).toBeTruthy();
    expect(screen.getByDisplayValue("Publish the plan")).toBeTruthy();
  });
  it("starts an engagement once, also when saving the contact fails the first time", async () => {
    [engagements, answer, failOnce] = [[], { "/desk/engagements": { engagement_id: "e7" }, "/contacts": { contact_id: "c9" } }, "/contacts"];
    open(LOG);
    await press("Fill in by hand");
    await waitFor(() => expect((screen.getByLabelText("Start an engagement on") as HTMLSelectElement).value).toBe("ai"));
    type("What should change", "Publish a plan"); type("Until", "2099-01-01"); type("What was said", "First call.");
    await press("Save");
    expect(await screen.findByText("Try again")).toBeTruthy();
    await press("Save");
    expect(await screen.findByText(`Counts as engaged in ${YEAR}`)).toBeTruthy();
    expect(sent.filter((s) => s.path.endsWith("/desk/engagements"))).toHaveLength(1);
    expect(lastBody()).toMatchObject({ engagement_id: "e7" });
  });
  it("never moves a step back", () => {
    expect(stepAfter("Promised", "letter", false, false)).toBe("Promised");
    expect(stepAfter("Goal set", "letter", false, false)).toBe("Contacted");
    expect(stepAfter("Goal set", "letter", true, false)).toBe("Acknowledged");
  });
});

describe("a shareholder meeting", () => {
  it("keeps the texts when a file cannot be read", async () => { // AC-82
    open(`${LOG}&kind=shareholder_meeting`);
    await screen.findByText("No model is set up. Fill in by hand.");
    type("Our remarks and statement", "Ladies and gentlemen");
    fireEvent.change(screen.getByLabelText("Our questions, file"), { target: { files: [new File(["x"], "scan.pdf")] } });
    expect(await screen.findByText(/This file has no readable text\. Paste the text instead\./)).toBeTruthy();
    expect((screen.getByLabelText("Our remarks and statement") as HTMLTextAreaElement).value).toBe("Ladies and gentlemen");
  });
  it("asks for a theme per question and offers a theme the list lacks", async () => { // AC-81, AC-83
    answer = { "/meetings/questions": { questions: ["A?", "B?", "C?"] }, "/desk/meetings": { contacts: [{ theme_id: "ai", contact_id: "c1", engagement_id: "e1" }, { theme_id: "nature", contact_id: "c2", engagement_id: "e2" }] } };
    open(`${LOG}&kind=shareholder_meeting`);
    await screen.findByText("No model is set up. Fill in by hand.");
    type("Our questions", "1. A?\n2. B?\n3. C?");
    await press("Fill in by hand");
    await screen.findByLabelText("Question 3");
    type("Summary", "We asked three."); type("Answer 1", "Yes");
    ["ai", "ai", "nature"].forEach((theme, i) => type(`Theme of question ${i + 1}`, theme));
    expect(screen.getByText("1 of 3 answered")).toBeTruthy();
    fireEvent.click(await screen.findByLabelText("Add Nature for Alpha Steel"));
    expect(screen.queryByLabelText("Add AI for Alpha Steel")).toBeNull();
    type("Reason", "Raised at the meeting");
    await press("Save");
    expect(await screen.findByRole("heading", { name: "Saved" })).toBeTruthy();
    expect((await screen.findByText("Version 2, Shareholder meeting")).previousSibling?.textContent).toBe("Case study, Nature");
    await waitFor(() => expect(screen.getByText("Added to the list").nextSibling?.textContent).toBe("Nature"));
    expect(lastBody()).toMatchObject({
      themes: ["nature", "ai"], add_to_list: { themes: ["nature"], reason: "Raised at the meeting" }, next_step: null,
      questions: [{ question: "A?", theme_id: "ai", answer: "Yes" }, { question: "B?", theme_id: "ai", answer: null }, { question: "C?", theme_id: "nature", answer: null }],
    });
  });
  it("ends the planned step of a theme that was due", async () => {
    engagements = [{ ...OPEN, theme_id: "ai", next_step: { text: "Ask again", due: "2026-01-02" } }];
    answer = { "/meetings/questions": { questions: ["A?"] }, "/desk/meetings": { contacts: [{ theme_id: "ai", contact_id: "c1", engagement_id: "e1" }] } };
    open(`${LOG}&kind=shareholder_meeting`);
    await screen.findByText("No model is set up. Fill in by hand.");
    type("Our questions", "1. A?");
    await press("Fill in by hand");
    await screen.findByLabelText("Question 1");
    type("Summary", "We asked."); type("Theme of question 1", "ai");
    expect(((await screen.findByLabelText(/^AI: Ask again.* is done$/)) as HTMLInputElement).checked).toBe(true);
    await press("Save");
    expect((await screen.findByText("Planned step done")).nextSibling?.textContent).toBe("AI");
    expect(lastBody()).toMatchObject({ next_step: null, steps_done: ["ai"] });
  });
  it("takes a missing answer later", async () => { // AC-84
    answer = { "/answers": { contact_id: "c1" } };
    open("/contact");
    await press("Add answers later");
    expect(screen.queryByLabelText("Who checks?")).toBeNull();
    type("Which loans?", "All of them");
    await press("Save");
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(lastBody()).toEqual({ answers: [{ index: 1, answer: "All of them" }] });
  });
});

it("leads from a report and a letter to where they are finished", () => { // today-categories TC-22
  const to = (more: object) => actPath({ ...LINE, report_id: null, campaign_id: null, ...more } as unknown as Line);
  expect(to({ kind: "report", engagement_id: null, report_id: "r1" })).toContain("r1");
  expect(to({ kind: "letter", engagement_id: null, campaign_id: "c1" })).toContain("c1");
  expect([to({ kind: "letter" }), to({ kind: "legal_check" })]).toEqual(["#/engagements/e1/letter", "#/engagements/e1/letter"]);
});
