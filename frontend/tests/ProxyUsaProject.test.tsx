// Proxy USA (spec argus-project-screens, slice 4): where a meeting stands, its items, the missing facts, reasons, release, Setup and Calibration.
import { holdOn } from "./hold";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ArgusProject } from "../src/pages/ArgusProject";
import { standText, type Line, type Meeting, type MeetingPage } from "../src/features/argus/projects/proxy/meetings";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const P = "/api/argus/projects/proxy-usa";
const PROJECT = { project_id: "proxy-usa", name: "Proxy USA", universe: ["c1"], document_kinds: [], settings: {}, setup: SETUP, schema_ref: null, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1 };

const meeting = (over: Partial<Meeting> = {}): Meeting => ({
  meeting_id: "m1", company: "Nucor", meeting_date: "2027-05-14T00:00:00Z", cutoff_at: "2027-05-11T00:00:00Z", items: 2, for: 1, against: 0, abstain: 0, open: 1, facts_missing: 1, differs: 0, reasons_missing: 0, not_evaluated: 0,
  provider_received: false, steps: { filing: "done", facts: "needs_you", recommendation: "waiting", compared: "waiting", released: "waiting" }, released_at: null, ...over,
});
const FACT = { fact_id: "f1", meeting_id: "m1", fact_key: "auditor_tenure_years", director_name: null, value_num: 37, value_bool: null, value_text: null, fiscal_period: null, document_id: "d1", page: 28, quote: "in such capacity since 1989", grounded: true, source: "sec", created_by: "arp", created_at: "2026-12-01T00:00:00Z", benchmark: null };
const recommendation = (item_id: string, direction: string, over = {}) => ({
  rec_id: `r-${item_id}`, item_id, meeting_id: "m1", policy_version: 1, item_kind: "auditor_ratification", director_name: null, policy_direction: direction, final_direction: direction, status: "evaluated",
  trace: direction === "against" ? [{ issue_id: "audit.auditor_tenure", rule_id: "audit.auditor_tenure", outcome: "fired", level: "house", result: "against", reason: "auditor_tenure_years 37 is above the limit 20", fact_ids: ["f1"], value: "37", limit: "20", basis: null, rationale: "Very long auditor tenure risks independence." }] : [],
  evaluated_by: "arp", override_by: null, override_reason: null, approved_by: null, approved_at: null, created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", ...over,
});
const line = (n: number, description: string, direction: string, over: Partial<Line> = {}, rec = {}): Line => ({
  item: { item_id: `i${n}`, item_number: String(n), description, kind: "other", director_name: null, management_recommendation: "for", recommendation: recommendation(`i${n}`, direction, rec) as Line["item"]["recommendation"], filed_votes: [] },
  direction, open: direction === "refer", providers: {}, differs: false, reason_missing: false, reason: null, missing: [], ...over,
});
const page = (lines: Line[], over: Partial<MeetingPage> = {}): MeetingPage => ({
  ...meeting(), release: null, document: { document_id: "d1", title: "Nucor DEF 14A", form: "DEF 14A", filed_at: "2027-03-27", source_url: null }, facts: [FACT], lines, ...over,
});
const MISSING = line(1, "Ratify the auditor", "refer", { missing: [{ fact_key: "auditor_tenure_years", director_name: null }] });
const DIFFERS = line(1, "Ratify the auditor", "against", { providers: { Adviser: "for" }, differs: true, reason_missing: true });

interface World { answers: Record<string, unknown>; calls: { method: string; path: string; body?: any }[] }

function open(address: string, answers: Record<string, unknown> = {}): World {
  const w: World = { answers, calls: [] };
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const path = new URL(req ? req.url : String(input), "http://x").pathname;
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    const text = method === "GET" ? "" : req ? await req.clone().text() : String(init?.body ?? "");
    w.calls.push({ method, path, body: text.startsWith("{") ? JSON.parse(text) : text });
    const answer = w.answers[`${method} ${path}`];
    if (answer instanceof Response) return answer.clone();
    if (answer !== undefined) return json(answer);
    if (path === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    if (path === "/api/argus/projects") return json({ projects: [{ project_id: "proxy-usa", name: "Proxy USA", runs: 0, open_review: 0, companies: 1, covered: 0, rev: 1 }] });
    if (path === P) return json(PROJECT);
    if (path === `${P}/meetings`) return json({ meetings: [meeting()] });
    if (path === "/api/runs") return json({ runs: [] });
    if (path === "/api/stewardship/voting/rules/facts") return json([{ key: "auditor_tenure_years", type: "number", level: "company", unit: "years", period_field: null, sources: ["DEF 14A"] }]);
    if (path.endsWith("/calibration/latest")) return json({ detail: "none" }, 404);
    if (["/api/argus/company-lists", "/api/argus/held-companies", "/api/extraction/schemas", "/api/stewardship/voting/providers"].includes(path)) return json([]);
    return json({});
  }));
  const [at, search = ""] = address.split("?");
  render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusProject params={["proxy-usa", ...at.split("/").filter(Boolean)]} search={search && `?${search}`} /></PanelHost></QueryClientProvider>);
  return w;
}
const sent = (w: World, method: string, path: string) => w.calls.filter((c) => c.method === method && c.path === path).map((c) => c.body);
const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;
const row = (text: string) => screen.getByText(text).closest("tr")!;

afterEach(() => {
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("where a meeting stands", () => {
  it.each([
    [{}, "1 fact to decide"],
    [{ facts_missing: 0, open: 2 }, "2 items to decide"],
    [{ open: 0, reasons_missing: 1 }, "1 reason missing"],
    [{ open: 0 }, "Ready to release"],
    [{ released_at: "2027-05-08T14:20:00Z" }, "Released"],
    [{ steps: { ...meeting().steps, filing: "waiting" as const } }, "Filing not read yet"],
    [{ items: 0, open: 0 }, "No agenda yet"],
    [{ facts_missing: 0, open: 2, not_evaluated: 2 }, "Guidelines not applied yet"],
  ])("%o reads %s", (over, text) => expect(standText(meeting(over))).toBe(text));
});

describe("the overview", () => {
  it("AC-62: five dots per meeting, and the way to the missing fact", async () => {
    open("");
    await screen.findByText("Meetings by cut-off date");
    expect(within(screen.getAllByRole("row", { name: /Nucor/ })[0]).getAllByRole("img").map((d) => d.getAttribute("aria-label"))).toEqual(["Filing read: done", "Facts: needs you", "Recommendation: waiting", "Compared: waiting", "Released: waiting"]);
    expect(screen.getByRole("link", { name: "Open Nucor: 1 fact to decide" }).getAttribute("href")).toBe("#/argus/projects/proxy-usa/review/m1");
  });

  it("without a coming meeting it points to the past ones", async () => {
    open("", { [`GET ${P}/meetings`]: { meetings: [] } });
    expect((await screen.findByRole("link", { name: "See the last 12 months" })).getAttribute("href")).toContain("results?past=1");
  });
});

describe("the results without companies", () => {
  it("AC-43, AC-44 of nine-medium-ux-findings: both lists say the project has no companies and link to Setup", async () => {
    for (const address of ["results", "results?past=1"]) {
      open(address, { [`GET ${P}`]: { ...PROJECT, universe: [] } });
      expect(await screen.findByText("This project has no companies yet.")).toBeTruthy();
      expect(screen.getByRole("link", { name: "Open Setup" }).getAttribute("href")).toBe("#/argus/projects/proxy-usa/setup");
      expect(screen.queryByText(/No meeting of this project/)).toBeNull();
      cleanup();
    }
    open("results", { [`GET ${P}/meetings`]: { meetings: [] } });
    expect(await screen.findByText("No meeting of this project's companies in the next 90 days.")).toBeTruthy();
  });
});

describe("a meeting", () => {
  it("AC-57, AC-94: a provider's word only where one was received", async () => {
    const withhold = line(1, "Ratify the auditor", "against", { providers: { Adviser: "withhold" } });
    open("results/m1", { [`GET ${P}/meetings/m1`]: page([withhold, line(2, "Split the shares", "for")]) });
    await screen.findByText("Ratify the auditor");
    expect(row("Ratify the auditor").textContent).toBe("1Ratify the auditorAgainstAuditor tenure: 37 years, limit 20WithholdSame");
    expect(row("Split the shares").textContent).toBe("2Split the sharesForAll rules passedNot received–");
  });

  it("opens the original behind the value that decided, and its text on a press", async () => {
    const w = open("results/m1?item=i1", { [`GET ${P}/meetings/m1`]: page([line(1, "Ratify the auditor", "against")]) });
    expect((await screen.findByRole("button", { name: "Original" })).getAttribute("aria-pressed")).toBe("true");
    await waitFor(() => expect(w.calls.some((c) => c.path.startsWith("/api/originals/vote/"))).toBe(true));
    fireEvent.click(button("Passage"));
    expect(screen.getByText("“in such capacity since 1989”")).toBeTruthy();
  });

  it("a filing ARP does not hold is a press away at the publisher", async () => {
    const sec = "https://www.sec.gov/Archives/edgar/data/73309/proxy.htm";
    const meetingPage = page([line(1, "Ratify the auditor", "against")]);
    open("results/m1?item=i1", { [`GET ${P}/meetings/m1`]: { ...meetingPage, document: { ...meetingPage.document!, source_url: sec } } });
    expect((await screen.findByRole("link", { name: "Open it at the publisher" })).getAttribute("href")).toBe(sec);
  });

  it("AC-93: an open item is decided by hand with a reason of 20 characters", async () => {
    const w = open("results/m1?item=i1", { [`GET ${P}/meetings/m1`]: page([MISSING]) });
    fireEvent.click(await screen.findByRole("radio", { name: "For" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Reason" }), { target: { value: "x".repeat(19) } });
    expect(button("Save").disabled).toBe(true);
    fireEvent.change(screen.getByRole("textbox", { name: "Reason" }), { target: { value: "x".repeat(20) } });
    w.answers[`GET ${P}/meetings/m1`] = page([line(1, "Ratify the auditor", "for", {}, { override_by: "u1", override_reason: "x".repeat(20), status: "override_requested" })], { open: 0, facts_missing: 0 });
    fireEvent.click(button("Save"));
    expect(await screen.findByText("Ready to release")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Items" })).getByText("By hand")).toBeTruthy();
    expect(sent(w, "POST", "/api/stewardship/voting/recommendations/r-i1/override")).toEqual([{ direction: "for", reason: "x".repeat(20) }]);
  });

  it("AC-96: the reason for a deviation starts from the rule, its value and its limit", async () => {
    const w = open("results/m1?item=i1", { [`GET ${P}/meetings/m1`]: page([DIFFERS], { open: 0, reasons_missing: 1 }) });
    const field = await screen.findByRole("textbox", { name: "Why ARP differs" }) as HTMLTextAreaElement;
    expect(field.value).toBe("Our guidelines recommend Against. Auditor tenure: 37 years, limit 20. Very long auditor tenure risks independence.");
    fireEvent.change(field, { target: { value: "Our own words." } });
    fireEvent.click(button("Save reason"));
    await waitFor(() => expect(sent(w, "PUT", `${P}/meetings/m1/reasons/i1`)).toEqual([{ reason: "Our own words." }]));
  });

  it("AC-62: release, then reopen with a reason", async () => {
    const decided = page([line(1, "Ratify the auditor", "for")], { open: 0, facts_missing: 0 });
    const w = open("results/m1", { [`GET ${P}/meetings/m1`]: decided });
    await holdOn("Release to Proxy Desk");
    await waitFor(() => expect(sent(w, "POST", `${P}/meetings/m1/release`)).toHaveLength(1));
    cleanup();
    const released = { ...decided, released_at: "2027-05-08T14:20:00Z", release: { version: 1, released_at: "2027-05-08T14:20:00Z", released_by: "u1" } };
    const again = open("results/m1?item=i1", { [`GET ${P}/meetings/m1`]: released });
    expect(await screen.findByText("Released 8 May 2027, 14:20 UTC by u1, version 1")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Change recommendation" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Reopen" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Why reopen it?" }), { target: { value: "The proxy team found an error." } });
    fireEvent.click(button("Reopen"));
    await waitFor(() => expect(sent(again, "POST", "/api/stewardship/voting/meetings/m1/reopen")).toEqual([{ reason: "The proxy team found an error." }]));
  });

  it("after a new policy version it offers the guidelines instead of the release", async () => {
    const outdated = line(1, "Ratify the auditor", "against", { direction: null, open: true });
    outdated.item.recommendation = null;
    const w = open("results/m1", { [`GET ${P}/meetings/m1`]: page([outdated], { facts_missing: 0, not_evaluated: 1 }) });
    fireEvent.click(await screen.findByRole("button", { name: "Apply the guidelines" }));
    await waitFor(() => expect(sent(w, "POST", "/api/stewardship/voting/meetings/m1/evaluate")).toHaveLength(1));
    expect(screen.queryByRole("button", { name: /release to Proxy Desk/i })).toBeNull();
  });

  it("the guidelines still run when the filing cannot be read", async () => {
    const unread = line(1, "Ratify the auditor", "refer");
    unread.item.recommendation = null;
    const w = open("results/m1", {
      [`GET ${P}/meetings/m1`]: page([unread], { steps: { ...meeting().steps, filing: "waiting", facts: "waiting" }, facts_missing: 0, document: null, facts: [] }),
      "POST /api/stewardship/voting/meetings/m1/lab": json({ detail: "No DEF 14A on EDGAR" }, 404),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Read the filing" }));
    expect((await screen.findByRole("alert")).textContent).toBe("No DEF 14A on EDGAR");
    expect(sent(w, "POST", "/api/stewardship/voting/meetings/m1/evaluate")).toHaveLength(1);
  });
});

describe("Review", () => {
  it("AC-58: a passage that is not in the filing is refused with the server's words", async () => {
    const w = open("review/m1", { [`GET ${P}/meetings/m1`]: page([MISSING]), [`POST ${P}/meetings/m1/facts`]: json({ detail: "This passage is not in the filing." }, 422) });
    fireEvent.change(await screen.findByRole("spinbutton", { name: "Your value (years)" }), { target: { value: "37" } });
    fireEvent.change(screen.getByRole("spinbutton", { name: "Page" }), { target: { value: "28" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Passage" }), { target: { value: "since 1989" } });
    fireEvent.click(button("Save"));
    expect((await screen.findByRole("alert")).textContent).toBe("This passage is not in the filing.");
    expect(sent(w, "POST", `${P}/meetings/m1/facts`)).toEqual([{ fact_key: "auditor_tenure_years", director_name: null, value_num: 37, page: 28, quote: "since 1989", document_id: "d1", fiscal_period: null }]);
  });
});

describe("Setup and Calibration", () => {
  const RULE = { rule_id: "audit.auditor_tenure", issue_id: "audit.auditor_tenure", level: "house", kinds: ["auditor_ratification"], fires_if: { fact: "auditor_tenure_years", op: ">", value: { param: "max_auditor_tenure_years" } }, result: "against" };
  const SEATS = { rule_id: "board.overboarding.non_executive", issue_id: "board.overboarding", level: "house", kinds: ["director_election"], fires_if: { fact: "mandates", op: ">", value: 5 }, result: "against" };
  const policy = (rules?: object[]) => ({ active_version: 3, active: { positions: [{ issue_id: "audit.auditor_tenure", parameters: { max_auditor_tenure_years: 20 } }], rules } });

  it("AC-63: the rules with their limits, read only, and the provider's upload", async () => {
    open("setup", { "GET /api/stewardship/policies/voting_guidelines": policy([RULE, SEATS]) });
    const guidelines = await screen.findByRole("region", { name: "Guidelines" });
    expect((await within(guidelines).findByText("Years with the same auditor is above 20")).closest("tr")!.textContent).toBe("Auditor tenureYears with the same auditor is above 20Against");
    expect(within(guidelines).getByText("Board seats, this company included is above 5")).toBeTruthy();
    expect(within(guidelines).queryAllByRole("textbox")).toEqual([]);
    expect(within(screen.getByRole("region", { name: "Voting provider" })).getByRole("button", { name: "Upload a file" })).toBeTruthy();
  });

  it("a viewer sees the provider without the upload", async () => {
    open("setup", { "GET /api/me": { user_id: "v1", role: "viewer", name: "Vic" }, "GET /api/stewardship/policies/voting_guidelines": policy([RULE]) });
    const provider = await screen.findByRole("region", { name: "Voting provider" });
    await waitFor(() => expect(within(provider).queryByRole("button", { name: "Upload a file" })).toBeNull());
  });

  it("says so when the version has no rules", async () => {
    open("setup", { "GET /api/stewardship/policies/voting_guidelines": policy() });
    expect(await screen.findByText("This version has no rules yet.")).toBeTruthy();
  });

  it("AC-64: the proxy team's correction with both directions and the reason", async () => {
    open("calibration", { [`GET ${P}/corrections`]: { corrections: [{ item_id: "i1", meeting_id: "m1", company_name: "Nucor", meeting_date: "2027-05-14T00:00:00Z", description: "Ratify the auditor", policy_direction: "against", direction: "for", cause: "judgement", reason: "Tenure is explained.", policy_version: 3 }] } });
    const table = within(await screen.findByRole("region", { name: "Corrections" }));
    expect(table.getByText("Against → For")).toBeTruthy();
    expect(table.getByText(/Tenure is explained/)).toBeTruthy();
    expect(table.getByRole("link", { name: "Open the policy" }).getAttribute("href")).toBe("#/proxybeacon/policy?version=3");
  });
});
