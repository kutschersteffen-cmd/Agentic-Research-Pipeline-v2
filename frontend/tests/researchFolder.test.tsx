// Research in Theme Lab (spec research-folder, AC-24 to AC-31), against a stubbed server. Every company, study and number is invented.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter, useLocation } from "react-router-dom";
import type { components } from "../src/api/schema.gen";
import { edited, typedOf } from "../src/features/rd_lab/research/assumptionDraft";
import type { CompanyCase, Contents, FolderView, Shown, Step, WatchView } from "../src/features/rd_lab/research/contents";
import { ResearchNav, ResearchSteps } from "../src/features/rd_lab/research/ResearchNav";
import { ResearchPage } from "../src/features/rd_lab/research/ResearchPage";
import { STEPS, around, folderState, num, numbers } from "../src/features/rd_lab/research/words";
import { setMe } from "../src/lib/auth";
import { setLeaveGuard } from "../src/lib/leaveGuard";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelHost } from "./PanelHost";
import { answerWrites, never, pressUnanswered } from "./noAnswer";

const QUOTE = "Cable makers pass on 90 percent of a higher copper price after one year.";
const FIGURES = { unit: "EUR m", revenue: 1000, material_cost: 400, other_cost: 450, other_cost_variable_pct: 0, depreciation: 50, capex: 50, working_capital: 200, tax_rate_pct: 25 };
const CASE: CompanyCase = {
  company: "Cable Co", notes: ["Figures given by a person: page 3"],
  valuation: {
    figures: FIGURES, years: 5, revenue_growth_pct: [2, 1], terminal_growth_pct: 0, wacc_pct: 8,
    effects: [{ cause: "copper price", line: "material_cost", change: 30, unit: "pct", change_range: [20, 40], pass_through_pct: [60, 90], start_year: 1, basis: "evidence", source: "s1-1" }],
  },
};
const year = (n: number, revenue: number, fcf: number) => ({
  year: n, revenue, free_cash_flow: fcf, operating_income: 50, material_cost: 400, energy_cost: 0, other_cost: 450, depreciation: 50, tax: 12, capex: 50, working_capital: 200, working_capital_increase: 0, wacc_pct: 8,
});
const value = (ev: number, revenue: number, fcf: number) => ({
  enterprise_value: ev, years: [year(1, revenue, fcf), year(2, revenue, fcf)], value_of_forecast: 1, value_of_terminal: 1, terminal_share_pct: 60, equity_value: null, value_per_share: null,
});
const CONTENTS: Contents = {
  question: { question: "What does dearer copper do?", companies: ["Cable Co"], figures: [], plan: "One study.", searches: ["copper"], counter_searches: [] },
  sources: { sources: [
    { id: "s1", title: "Copper and cables", authors: "A. Example", year: 2020, url: "https://example.org/a", text: `Results. ${QUOTE} End.`, abstract_only: true, why: "It measures the effect." },
    { id: "s2", title: "Tin cans", authors: "", year: null, url: "https://example.org/b", text: "Cans are made of tin.", abstract_only: true, why: "" },
  ] },
  findings: { findings: [{ id: "s1-1", source_id: "s1", cause: "copper price", effect: "selling price", direction: "up", size: 90, unit: "percent", method: "panel", period: "", region: "", quote: QUOTE }], left_out: ["s1-2: the quote does not stand in s1"] },
  assumptions: { cases: [CASE] },
  calculation: { results: [{ company: "Cable Co", answer: {
    unit: "EUR m", wacc_pct: 8, before: value(937.5, 1000, 75), after: value(780.5, 1072, 52), value_change: -157, value_change_pct: -16.75, value_change_range: [-209, -105],
    joint_change: 0, warnings: ["80 pct of the value lies after the forecast"], effects: [{ cause: "copper price", line: "material_cost", basis: "evidence", source: "s1-1", value_change: -157, value_change_range: null }],
  } }] },
  check: { checked_with: "second-model", companies: [{ company: "Cable Co", enterprise_value: 937.5, value_change: -100 }], objections: [], remarks: ["One study only."], counter_evidence: [{ claim: "No effect found.", url: "https://example.org/c" }] },
  report: { text: "## Answer\nThe value falls by 16.75 %.", limits: ["Read only as an abstract: s1."] },
};
const GATES: Step[] = ["sources", "assumptions", "report"];
type State = FolderView["steps"][number]["state"];

/** A folder whose steps before `at` are done; `at` has `state`. */
function folder(at: Step | null, state: State = "empty", over: Partial<FolderView> = {}, problems: string[] = []): FolderView {
  const reach = at === null ? STEPS.length : STEPS.findIndex(([id]) => id === at);
  return {
    folder_id: "copper-1", title: "What does dearer copper do?", question: "What does dearer copper do?", companies: 1, created_by: "ana", created_at: "2026-12-27T10:00:00Z", run: null, watch: null, watch_phase: null, next_step: at, next_state: at && state,
    steps: STEPS.map(([step], i) => {
      const now: State = i < reach ? "done" : i === reach ? state : "empty";
      return {
        step, state: now, needs_approval: GATES.includes(step),
        record: now === "empty" ? null : {
          version: 1, content: CONTENTS[step] as unknown as Record<string, unknown>, saved_by: "agent (model)", saved_at: "2026-12-27T10:00:00Z", based_on: {}, problems: i === reach ? problems : [],
          approval: now === "done" && GATES.includes(step) ? { by: "pia", at: "2026-12-27T11:00:00Z" } : null,
        },
      };
    }),
    ...over,
  };
}
const running = (step: Step): components["schemas"]["Run"] => ({ state: "running", started_by: "ana", started_at: "2026-12-27T10:00:00Z", step, message: "" });
const failed = (step: Step, message: string): components["schemas"]["Run"] => ({ ...running(step), state: "failed", message });

const F = "/api/research-folders";
const ONE = `${F}/copper-1`;
type Answer = unknown | ((body: never) => unknown);
class Refused { constructor(public status: number, public detail: string) {} }
let answers: Record<string, Answer>;
let calls: { what: string; body: unknown }[];
const sent = async (what: string) => { await waitFor(() => expect(calls.some((c) => c.what === what)).toBe(true)); return calls.find((c) => c.what === what)!.body as Record<string, never>; };
const press = async (name: string) => fireEvent.click(await screen.findByRole("button", { name }));

beforeEach(() => {
  calls = [];
  answers = { [`GET ${F}`]: [], [`GET /api/companies`]: [], [`GET ${F}/filing-year`]: { company: "Cable Co", period_end: "2025-12-31", missing: ["material_cost"] } };
  setMe({ user_id: "pia", name: "Pia", role: "approver", approves_own: false } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    const body = text ? JSON.parse(text) : undefined;
    if (request.method !== "GET") calls.push({ what, body });
    const answer = answers[what];
    const out = typeof answer === "function" ? answer(body as never) : answer;
    if (out === undefined || out instanceof Refused) return Response.json({ detail: out?.detail ?? `no answer for ${what}` }, { status: out?.status ?? 404 });
    return Response.json(out);
  });
});
afterEach(() => { cleanup(); setMe(null); setLeaveGuard(null); vi.unstubAllGlobals(); window.location.hash = ""; });

function Screens() {
  const params = useLocation().pathname.split("/").slice(2).filter(Boolean);
  return <><nav aria-label="Theme Lab"><ResearchNav /><ResearchSteps /></nav><ResearchPage params={params} /></>;
}
function open(hash: string) {
  window.location.hash = hash;
  render(<QueryClientProvider client={createQueryClient()}><HashRouter><PanelHost><Screens /></PanelHost></HashRouter></QueryClientProvider>);
}
const show = (view: FolderView, step?: Shown) => { answers[`GET ${ONE}`] = view; answers[`GET ${F}`] = [view]; open(`#/research/copper-1${step ? `/${step}` : ""}`); };

describe("the list", () => {
  it("says what each question waits for and counts those that need a person", async () => { // AC-24
    answers[`GET ${F}`] = [folder("sources", "to_approve", { folder_id: "a", title: "First" }), folder("findings", "empty", { folder_id: "b", title: "Second", run: running("findings") }),
      folder("assumptions", "empty", { folder_id: "c", title: "Third", run: failed("assumptions", "No figures.") }), folder(null, "done", { folder_id: "d", title: "Fourth" })];
    open("#/research");
    const row = async (name: string) => within((await screen.findByRole("link", { name })).closest("tr")!);
    expect((await row("First")).getByText("Approve sources")).toBeTruthy();
    expect((await row("Second")).getByText("Agent works: findings")).toBeTruthy();
    expect((await row("Third")).getByText("Stopped")).toBeTruthy();
    expect((await row("Fourth")).getByText("Complete")).toBeTruthy();
    expect(screen.getByText("4 questions, 2 need you")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Research 2" })).toBeTruthy();
  });
  it("offers no new question to a viewer", async () => {
    setMe({ user_id: "v", name: "V", role: "viewer", approves_own: false } as never);
    open("#/research");
    expect(await screen.findByText(/No questions yet/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "New question" })).toBeNull();
  });
  it("puts a waiting approval before an older stopped run", () => {
    expect(folderState(folder("sources", "to_approve", { run: failed("sources", "x") }))).toMatchObject({ text: "Approve sources", needsYou: true });
  });
});

describe("a new question", () => {
  const ask = async (company: string) => {
    fireEvent.change(await screen.findByLabelText("Question"), { target: { value: "What does dearer copper do?" } });
    fireEvent.change(screen.getByLabelText("Companies"), { target: { value: company } });
    fireEvent.keyDown(screen.getByLabelText("Companies"), { key: "Enter" });
  };
  it("creates the folder, saves the question and starts the agent", async () => { // AC-25
    answers[`POST ${F}`] = folder("question");
    answers[`PUT ${ONE}/steps/question`] = folder("sources");
    answers[`POST ${ONE}/run`] = answers[`GET ${ONE}`] = folder("sources", "empty", { run: running("sources") });
    open("#/research/new");
    await ask("Cable Co");
    expect(await screen.findByText("Figures from the 10-K for the year to 31 Dec 2025. Not stated on their own: material cost")).toBeTruthy();
    await press("Start research");
    expect(await sent(`PUT ${ONE}/steps/question`)).toMatchObject({ version: 0, content: { question: "What does dearer copper do?", companies: ["Cable Co"], plan: "" } });
    expect(await screen.findByText("The agent searches studies and reads their abstracts")).toBeTruthy();
    expect(window.location.hash).toBe("#/research/copper-1");
  });
  it("asks for the figures of a company the SEC does not have before anything starts", async () => { // AC-26
    answers[`GET ${F}/filing-year`] = new Refused(422, "ARP knows no company named Kabel AG.");
    open("#/research/new");
    await ask("Kabel AG");
    expect(await screen.findByText(/ARP knows no company named Kabel AG. Enter the figures/)).toBeTruthy();
    await press("Start research");
    expect(await screen.findByText("Enter the figures of Kabel AG first.")).toBeTruthy();
    expect(calls).toEqual([]);
    await press("Enter figures of Kabel AG");
    const window_ = within(await screen.findByRole("dialog"));
    for (const [label, typed] of [["Revenue", "1000"], ["Other operating cost", "850"], ["Depreciation", "50"], ["Capital expenditure", "50"], ["Working capital", "200"], ["Tax rate, %", "25"], ["Where they stand", "Page 3"]])
      fireEvent.change(window_.getByLabelText(label), { target: { value: typed } });
    fireEvent.click(window_.getByRole("button", { name: "Save figures" }));
    expect(await screen.findByText("Your figures: Page 3")).toBeTruthy();
    answers[`POST ${F}`] = folder("question"); answers[`PUT ${ONE}/steps/question`] = answers[`POST ${ONE}/run`] = answers[`GET ${ONE}`] = folder("sources");
    await press("Start research");
    expect((await sent(`PUT ${ONE}/steps/question`)).content).toMatchObject({ figures: [{ company: "Kabel AG", source: "Page 3", figures: { unit: "EUR m", revenue: 1000, other_cost: 850, other_cost_variable_pct: 0 } }] });
  });
  it("goes on with the same folder when saving was refused once", async () => {
    let tries = 0;
    answers[`POST ${F}`] = folder("question");
    answers[`PUT ${ONE}/steps/question`] = () => (++tries === 1 ? new Refused(503, "Try again") : folder("sources"));
    answers[`POST ${ONE}/run`] = answers[`GET ${ONE}`] = folder("sources", "empty", { run: running("sources") });
    open("#/research/new");
    await ask("Cable Co");
    await screen.findByText(/Figures from the 10-K/);
    await press("Start research");
    expect(await screen.findByText("Try again")).toBeTruthy();
    await press("Start research");
    await waitFor(() => expect(window.location.hash).toBe("#/research/copper-1"));
    expect(calls.filter((c) => c.what === `POST ${F}`)).toHaveLength(1);
  });
});

describe("a folder", () => {
  it("approves the version that is shown and starts the agent again", async () => { // AC-27
    answers[`POST ${ONE}/steps/sources/approve`] = folder("findings");
    answers[`POST ${ONE}/run`] = folder("findings", "empty", { run: running("findings") });
    show(folder("sources", "to_approve"), "sources");
    await press("Approve and continue");
    expect(await sent(`POST ${ONE}/steps/sources/approve`)).toEqual({ version: 1 });
    expect(await screen.findByText("The agent reads the studies, one by one")).toBeTruthy();
    expect(window.location.hash).toBe("#/research/copper-1");
  });
  it("starts nothing after the report, the last approval", async () => { // AC-27
    answers[`POST ${ONE}/steps/report/approve`] = folder(null, "done");
    show(folder("report", "to_approve"));
    expect(await screen.findByRole("heading", { name: "Answer" })).toBeTruthy();
    await press("Approve");
    expect(await screen.findByText(/Approved by pia on 27 Dec 2026/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Export folder" })).toBeTruthy();
    expect(calls.map((c) => c.what)).toEqual([`POST ${ONE}/steps/report/approve`]);
  });
  it("lets an analyst see that an approver decides", async () => { // AC-27
    setMe({ user_id: "ana", name: "Ana", role: "analyst", approves_own: false } as never);
    show(folder("sources", "to_approve"));
    expect(await screen.findByText(/An approver decides/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Add study" })).toBeTruthy();
  });
  it("shows a finding's sentence marked in its study", async () => { // AC-28
    show(folder("assumptions", "empty"), "findings");
    await press("copper price → selling price");
    const marked = await waitFor(() => { const m = document.querySelector("aside mark"); expect(m).toBeTruthy(); return m!; });
    expect(marked.textContent).toBe(QUOTE);
    expect(screen.getByText("Left out: 1")).toBeTruthy();
  });
  it("removes a study after a question and adds one with a free id", async () => { // AC-28
    answers[`PUT ${ONE}/steps/sources`] = folder("sources", "to_approve");
    show(folder("sources", "to_approve"));
    await press("Remove Tin cans");
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Remove" }));
    expect((await sent(`PUT ${ONE}/steps/sources`)).content).toMatchObject({ sources: [{ id: "s1" }] });
    calls = [];
    await press("Add study");
    const add = within(await screen.findByRole("dialog"));
    for (const [label, typed] of [["Title", "My study"], ["Link", "https://example.org/m"], ["Text that the agent should read", "Text."]]) fireEvent.change(add.getByLabelText(label), { target: { value: typed } });
    fireEvent.click(add.getByRole("button", { name: "Add study" }));
    expect(((await sent(`PUT ${ONE}/steps/sources`)).content as { sources: { id: string }[] }).sources.map((s) => s.id)).toEqual(["s1", "s2", "s3"]);
  });
  it("saves changed assumptions, and no approval counts while they are not saved", async () => { // AC-29
    answers[`PUT ${ONE}/steps/assumptions`] = folder("assumptions", "to_approve");
    show(folder("assumptions", "to_approve"));
    const field = await screen.findByLabelText("Expected change of copper price");
    fireEvent.change(field, { target: { value: "x" } });
    expect(screen.getByText("Cable Co: the expected change of copper price is not a number.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Save changes" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(field, { target: { value: "25" } });
    expect((screen.getByRole("button", { name: "Approve and continue" }) as HTMLButtonElement).disabled).toBe(true);
    await press("Save changes");
    expect((await sent(`PUT ${ONE}/steps/assumptions`)).content).toMatchObject({ cases: [{ company: "Cable Co", valuation: { effects: [{ change: 25, change_range: [20, 40], pass_through_pct: [60, 90] }] } }] });
  });
  it("asks for missing figures where the agent stopped and lets it go on", async () => { // AC-30
    answers[`PUT ${ONE}/figures`] = folder("assumptions", "empty");
    answers[`POST ${ONE}/run`] = folder("assumptions", "empty", { run: running("assumptions") });
    show(folder("assumptions", "empty", { run: failed("assumptions", "Cable Co has no SEC number in ARP.") }));
    await press("Enter figures of Cable Co");
    const window_ = within(await screen.findByRole("dialog"));
    for (const [label, typed] of [["Revenue", "1000"], ["Other operating cost", "850"], ["Depreciation", "50"], ["Capital expenditure", "50"], ["Working capital", "200"], ["Tax rate, %", "25"], ["Where they stand", "Page 3"]])
      fireEvent.change(window_.getByLabelText(label), { target: { value: typed } });
    fireEvent.click(window_.getByRole("button", { name: "Save figures" }));
    expect(await sent(`PUT ${ONE}/figures`)).toMatchObject({ company: "Cable Co", source: "Page 3", figures: { revenue: 1000 } });
    expect(await screen.findByText("The agent takes the companies’ figures and proposes the effects")).toBeTruthy();
  });
  it("shows the calculation with its range and every forecast year of the cash flows", async () => { // AC-31
    show(folder("check", "empty"), "calculation");
    expect(await screen.findAllByText(/−16.8 %/)).toBeTruthy();
    expect(screen.getByText("−22.3 % to −11.2 %")).toBeTruthy();
    expect(within(screen.getByRole("table", { name: "Cash flows of Cable Co" })).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["With the effect, below without", "Year 1", "Year 2"]);
  });
  it("says where the two calculations differ and offers both ways out", async () => { // AC-31
    show(folder("check", "problem", {}, ["Cable Co: change in value -157.0 here, -100.0 in the check"]));
    expect(await screen.findByText("The check found something")).toBeTruthy();
    expect(within(screen.getByRole("table", { name: "Both calculations" })).getByText("No")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open assumptions" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Check again" })).toBeTruthy();
  });
  it("says on the check and on the report that a person entered the check", async () => { // AC-39
    const now = folder("report", "to_approve");
    now.steps.find((s) => s.step === "check")!.record!.saved_by = "ana";
    show(now, "check");
    expect(await screen.findByText(/^ana entered this check by hand and named "second-model"/)).toBeTruthy();
    cleanup();
    show(now, "report");
    expect(await screen.findByText(/^ana entered the check of this report by hand/)).toBeTruthy();
  });
  it("lets an approver overrule an objection with a reason, and never a result that differs", async () => { // AC-34, AC-35
    const objection = "Objection: The range is too narrow.", differs = "Cable Co: change in value -157.0 here, -100.0 in the check";
    answers[`POST ${ONE}/check/overrule`] = folder("report", "empty");
    answers[`POST ${ONE}/run`] = folder("report", "empty", { run: running("report") });
    show(folder("check", "problem", {}, [objection, differs]));
    expect(await screen.findAllByRole("button", { name: "Overrule" })).toHaveLength(1);
    cleanup();
    show(folder("check", "problem", {}, [objection]));
    await press("Overrule");
    const box = within(await screen.findByRole("dialog"));
    const send = box.getByRole("button", { name: "Overrule and continue" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.change(box.getByLabelText("Why it does not hold"), { target: { value: " It holds ten years. " } });
    fireEvent.click(send);
    expect(await sent(`POST ${ONE}/check/overrule`)).toEqual({ version: 1, problem: objection, reason: "It holds ten years." });
    await sent(`POST ${ONE}/run`);
    cleanup();
    setMe({ user_id: "ana", name: "Ana", role: "analyst", approves_own: false } as never);
    show(folder("check", "problem", {}, [objection]));
    expect(await screen.findByText(objection)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Overrule" })).toBeNull();
  });
  it("shows what was overruled, by whom and why", async () => { // AC-35
    const view = folder("report", "to_approve");
    view.steps.find((s) => s.step === "check")!.record!.overruled = [{ objection: "The range is too narrow.", reason: "It holds ten years.", by: "pia", at: "2026-12-27T11:00:00Z" }];
    show(view, "check");
    expect(await screen.findByRole("heading", { name: "Overruled by a person" })).toBeTruthy();
    expect(screen.getByText(/^pia, .*: It holds ten years\.$/)).toBeTruthy();
  });
  it("shows the annual report an effect rests on", async () => { // AC-35
    const view = folder("assumptions", "to_approve");
    const filing = { title: "Cable Co 10-K", url: "https://example.org/10-k", text: "Copper is 40 percent of cost.", quotes: ["Copper is 40 percent of cost."] };
    view.steps.find((s) => s.step === "assumptions")!.record!.content = { cases: [{ ...CASE, filing }] } as never;
    show(view);
    expect(await screen.findByText("Copper is 40 percent of cost.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open it at the publisher" }).getAttribute("href")).toBe("https://example.org/10-k"); // ARP does not hold it
  });
  it("marks the steps in the left pane and an unknown folder says so", async () => {
    show(folder("sources", "to_approve"));
    expect(await screen.findByRole("link", { name: "Sources 1" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Question" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Findings" })).toBeNull(); // not reached
    cleanup();
    answers = { [`GET ${F}`]: [] };
    open("#/research/gone-1");
    expect(await screen.findByText(/This question does not exist/)).toBeTruthy();
  });
});

const LONG = "Income tax expense was 8.8 million on income before taxes of 58.6 million.";
const WATCH: WatchView = {
  items: [
    { id: "a1", company: "Cable Co", name: "Tax rate", assumed: "25 %", kind: "tax_rate", expected: 25, low: 15, high: 35 },
    { id: "a2", company: "Cable Co", name: "Passing on copper", assumed: "60 % in year 1", kind: "judged", expected: null, low: null, high: null },
  ],
  reports: [{
    accession: "0000000001-27-000002", company: "Cable Co", form: "10-Q", period_end: "2027-03-31", filed_at: "2027-05-04", url: "https://example.org/q1", left_out: ["Growth: the quote does not stand in the report"],
    cells: {
      a1: { state: "against", reading: { item_id: "a1", verdict: "holds", announced: false, summary: "Tax is lower", why: "A one-off credit.", quote: LONG, value: 15, numbers: [{ role: "tax", label: "Income tax expense", value: 8.8, row: "" }, { role: "income", label: "Income before taxes", value: 58.6, row: "" }] } },
      a2: { state: "silent", reading: { item_id: "a2", verdict: "silent", announced: false, summary: "Nothing on prices", why: "", quote: "", value: null, numbers: [] } },
    },
  }],
  unread: [], not_watched: [], decisions: [], run: null,
} as unknown as WatchView;
const UNREAD = { accession: "0000000001-27-000009", company: "Cable Co", form: "10-Q", period_end: "2027-06-30", filed_at: "2027-08-03", url: "https://example.org/q2" } as WatchView["unread"][number];
const watched = (phase: FolderView["watch_phase"], over: Partial<WatchView> = {}) => folder(null, "empty", { watch: { ...WATCH, ...over }, watch_phase: phase });

describe("the watch", () => {
  it("shows every assumption against every report, and a cell's quote, numbers and limit", async () => { // thesis-watch AC-15
    show(watched("decide"));
    fireEvent.click(await screen.findByRole("button", { name: "Tax rate, 10-Q to 31 Mar 2027: Against" }));
    expect(await screen.findByText(LONG)).toBeTruthy();
    expect(screen.getByText("15 %. Allowed is 15 to 35 %.")).toBeTruthy();
    expect(screen.getByText("58.6 USD m")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open it at the publisher" }).getAttribute("href")).toBe("https://example.org/q1");
    expect(screen.getByRole("button", { name: /^Passing on copper.*Not stated$/ })).toBeTruthy();
    expect(screen.getByText("Left out: 1")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Decide" })).toHaveLength(1);
  });
  it("still opens the report of a cell without a quote", async () => {
    show(watched("decide"));
    fireEvent.click(await screen.findByRole("button", { name: /^Passing on copper.*Not stated$/ }));
    expect((await screen.findByRole("link", { name: "Open it at the publisher" })).getAttribute("href")).toBe("https://example.org/q1");
    expect(screen.queryByRole("button", { name: "Passage" })).toBeNull();
  });
  it("saves a decision only with a choice and a reason", async () => { // AC-16
    answers[`POST ${ONE}/watch/decision`] = watched("holds");
    show(watched("decide"), "watch");
    await press("Decide");
    await press("Save decision");
    expect((await screen.findByRole("alert")).textContent).toBe("Choose one of the three.");
    fireEvent.click(screen.getByRole("radio", { name: /^Keep the thesis/ }));
    await press("Save decision");
    expect(screen.getByRole("alert").textContent).toMatch(/^Write a reason/);
    expect(calls).toEqual([]);
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "One-off credit" } });
    await press("Save decision");
    expect(await sent(`POST ${ONE}/watch/decision`)).toEqual({ choice: "keep", reason: "One-off credit", reports: ["0000000001-27-000002"] });
    expect(await screen.findByText("Nothing to decide")).toBeTruthy();
  });
  it("lets an analyst see that an approver decides", async () => { // AC-16
    setMe({ user_id: "ana", name: "Ana", role: "analyst", approves_own: false } as never);
    show(watched("decide"), "watch");
    expect(await screen.findByText("An approver decides what happens with it.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^(Decide|Limits)$/ })).toBeNull();
  });
  it("saves limits, and none whose first number is not the smaller one", async () => {
    answers[`PUT ${ONE}/watch/limits`] = watched("holds");
    show(watched("decide"), "watch");
    await press("Limits");
    fireEvent.change(await screen.findByLabelText("Tax rate, from"), { target: { value: "40" } });
    await press("Save limits");
    expect(screen.getByRole("alert").textContent).toBe("Tax rate: the first number must be smaller than the second.");
    fireEvent.change(screen.getByLabelText("Tax rate, from"), { target: { value: "10" } });
    await press("Save limits");
    expect(await sent(`PUT ${ONE}/watch/limits`)).toEqual({ limits: { a1: [10, 35] } });
  });
  it("starts only when a person asks, and names the reports that wait", async () => {
    answers[`POST ${ONE}/watch`] = watched("running");
    show(folder(null), "watch");
    await press("Start watch");
    await sent(`POST ${ONE}/watch`);
    expect(await screen.findByText("The agent reads the new reports")).toBeTruthy();
    cleanup();
    show(watched("unread", { unread: [UNREAD] }), "watch");
    expect(await screen.findByText(/^Cable Co, 10-Q to 30 Jun 2027\. Each report takes one call/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Read it" })).toBeTruthy();
  });
  it("keeps the watch shut until the report is approved", async () => {
    show(folder("report", "to_approve"), "watch");
    expect(await screen.findByText("Not started")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Start watch" })).toBeNull();
  });
  it("says in the list and the left pane that a person is needed", async () => { // AC-17
    const says = (["decide", "unread", "running", "holds"] as const).map((phase) => folderState(watched(phase)));
    expect(says.map((s) => [s.text, s.needsYou])).toEqual([["Decide on the thesis", true], ["New report", true], ["Reads new reports", false], ["Watched", false]]);
    show(watched("decide"));
    expect(await screen.findByRole("link", { name: "Watch 1" })).toBeTruthy();
  });
  it("takes new figures of a company and lets the agent propose the assumptions again", async () => { // after a purchase, say
    answers[`PUT ${ONE}/figures`] = folder("assumptions");
    answers[`POST ${ONE}/run`] = folder("assumptions", "empty", { run: running("assumptions") });
    show(folder(null), "assumptions");
    await press("Enter new figures");
    fireEvent.change(await screen.findByLabelText("Revenue"), { target: { value: "1300" } });
    fireEvent.change(screen.getByLabelText("Where they stand"), { target: { value: "10-Q, page 5" } });
    await press("Save figures");
    expect(await sent(`PUT ${ONE}/figures`)).toMatchObject({ company: "Cable Co", source: "10-Q, page 5", figures: { revenue: 1300, material_cost: 400 } });
    await sent(`POST ${ONE}/run`);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

describe("words and typed numbers", () => {
  it("reads numbers and writes them with a real minus", () => {
    expect(numbers("3, 3; 2.5")).toEqual([3, 3, 2.5]);
    expect(numbers("3, x")).toBeNull();
    expect(numbers(" ")).toBeNull();
    expect([num(-1234.4), num(12.34), num(-0.01), num(5, { signed: true })]).toEqual(["−1,234", "12.3", "0", "+5"]);
  });
  it("finds a quote whatever the line breaks, and nothing when it is not there", () => {
    expect(around("Results.\nCable makers  pass on.", "cable makers pass on")).toEqual(["Results. ", "Cable makers pass on", "."]);
    expect(around("Other text", "cable makers")).toBeNull();
  });
  it("gives back what was not changed and keeps an empty range empty", () => {
    expect(edited(CASE, typedOf(CASE))).toMatchObject({ valuation: { revenue_growth_pct: [2, 1], wacc_pct: 8, effects: CASE.valuation.effects } });
    const typed = typedOf(CASE);
    typed.effects[0] = { ...typed.effects[0], low: "", high: "" };
    expect((edited(CASE, typed) as CompanyCase).valuation.effects![0].change_range).toBeNull();
    typed.effects[0].low = "1";
    expect(edited(CASE, typed)).toBe("Cable Co: the range of copper price is not a number.");
  });
});

it("says after 30 s that the approval of a step got no answer (spec recheck-findings, AC-13)", async () => {
  show(folder("sources", "to_approve"), "sources");
  await screen.findByRole("button", { name: "Approve and continue" });
  answerWrites(/approve$/, never);
  await pressUnanswered(() => screen.getByRole("button", { name: "Approve and continue" }));
});
