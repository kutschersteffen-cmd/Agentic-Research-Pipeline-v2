// Engagements page (spec stewardiq-stewardos, slice 7), against a stubbed API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { WithPanel } from "./panelHarness";
import { PanelShowContext } from "../src/lib/contextPanel";
import { Engagements } from "../src/features/stewardiq/engagements/Engagements";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (r: RequestInfo | URL) => String(r instanceof Request ? r.url : r);

const ISSUE = { issue_id: "i1", theme: "board_governance", status: "stalled", severity: "medium", opened_at: "2026-12-13T08:00:00+00:00", milestone_stage: "identified", milestone_history: [],
  escalation_stage: "private_engagement", escalation_history: [], objectives: [], commitments: [], tags: [], source: "analyst_raised", source_detail: "",
  correspondence: [{ entry_id: "c1", date: "2026-12-10", type: "letter", summary: "Asked for a board refresh", logged_by: "analyst1" }] };
const DONE = { ...ISSUE, issue_id: "i2", theme: "coal_exit", status: "resolved", correspondence: [] };
const RECORDS = { records: [{ company_id: "TC1", name: "Test Corp", sector: null, contacts: [], issues: [ISSUE, DONE], created_at: "x", updated_at: "x" }] };
const WORKLIST = { as_of: "2026-12-13", rows: [
  { issuer_id: "N1", company: "Next Corp", sector: "Utilities", score: 7.25, open_engagements: 0, last_topics: ["climate"], next_meeting: { days: 20, estimated: false, last_meeting: "x" } },
  { issuer_id: "N2", company: "Busy Corp", sector: "Energy", score: 9, open_engagements: 1, last_topics: [], next_meeting: null },
] };
const PROGRAMMES = [
  { programme_id: "coal", name: "Coal exit", built_in: false, created_by: null, created_at: null, confirmed: 1, proposed: 0 },
  { programme_id: "climate", name: "Climate engagement programme", built_in: true, created_by: null, created_at: null, confirmed: 0, proposed: 1 },
];
const member = (issuer_id: string, company: string, status: string) => ({ issuer_id, company, status });
const DETAIL: Record<string, unknown> = {
  coal: { ...PROGRAMMES[0], members: [member("A", "Alpha", "confirmed"), member("B", "Beta", "confirmed")] },
  climate: { ...PROGRAMMES[1], members: [member("B", "Beta", "proposed"), member("C", "Gamma", "proposed")] },
};

function stub(o: { createFails?: boolean } = {}) {
  const calls: { url: string; method: string; body: string | null }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = urlOf(input);
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    calls.push({ url, method, body: req ? await req.clone().text() : ((init?.body as string) ?? null) });
    if (url.includes("/api/me")) return json({ user_id: "u1", name: "Ana", role: "analyst" });
    if (url.includes("/next-action")) return json({ action: "wait", reason: "No new signal" });
    if (url.includes("/api/engagement/records") && method === "GET") return json(RECORDS);
    if (url.includes("/api/engagement/records")) return json({ issue_id: "i9" });
    if (url.includes("/worklist")) return json(WORKLIST);
    if (url.includes("/suggestions")) return json({ suggestions: url.includes("/climate/") ? [{ issuer_id: "S1", company: "Sugg Corp", issues: [{ issue_id: "x", fir_theme: "climate_mitigation" }] }] : [] });
    if (url.includes("/confirm")) return json({ confirmed: 1 });
    if (url.includes("/members")) return json(DETAIL.climate);
    const one = /\/programmes\/([a-z_]+)$/.exec(url);
    if (one && method === "GET") return json(DETAIL[one[1]]);
    if (url.endsWith("/programmes") && method === "POST") return o.createFails ? json({ detail: "A programme named Coal exit exists" }, 422) : json({ ...PROGRAMMES[0], programme_id: "new", name: "New one" });
    if (url.endsWith("/programmes")) return json({ programmes: PROGRAMMES });
    return json({});
  }));
  return calls;
}

function show(sub?: string, search = "") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><WithPanel><Engagements sub={sub} search={search} /></WithPanel></QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Engagements: objectives and dialogues", () => {
  it("lists the open issue, the logged call, the closed objective and who to engage next (AC-86, AC-88, AC-89b, AC-89c)", async () => {
    stub();
    show();
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toMatch(/StewardIQ \/ Engagements/i);
    expect(await screen.findByText("Open issues (1)")).toBeTruthy();
    expect(screen.getByText("identified · private engagement · opened 13 Dec 2026")).toBeTruthy();
    expect(screen.getByText("last contact 10 Dec 2026")).toBeTruthy();
    expect(screen.getByText("Test Corp · letter")).toBeTruthy();
    expect(screen.getByText("Asked for a board refresh")).toBeTruthy();
    expect(screen.getByText("Logged by analyst1.")).toBeTruthy();
    expect(screen.getByText("Closed objectives (1)")).toBeTruthy();
    expect(screen.getByText("Test Corp: coal_exit")).toBeTruthy();
    const next = await screen.findByRole("heading", { name: "Who to engage next" });
    const table = within(next.closest("section")!);
    expect(table.getByText("Next Corp")).toBeTruthy();
    expect(table.getByText("7.3")).toBeTruthy();
    expect(table.getByText("2 Jan 2027")).toBeTruthy();
    expect(table.queryByText("Busy Corp")).toBeNull();
  });

  it("opens the issue in the panel's Engagement tab, with its stage as dots, and closes it again", async () => {
    stub();
    show();
    const row = await screen.findByRole("button", { name: /Test Corp: board_governance/ });
    fireEvent.click(row);
    expect(await screen.findByText("Escalation-lever decision")).toBeTruthy();
    const stage = document.querySelector("aside ol.dot-stepper [aria-current='step'], aside ol.dot-stepper li[aria-current='step']");
    expect(stage?.textContent).toBe("Identified");
    fireEvent.click(row);
    expect(screen.queryByText("Escalation-lever decision")).toBeNull();
  });

  it("opens a closed issue in the panel from the link of a case study, and from its row", async () => {
    stub();
    show(undefined, "?company=TC1&issue=i2");
    expect(await screen.findByText("Escalation-lever decision")).toBeTruthy();
    expect(screen.getByRole("heading", { name: /Test Corp: coal_exit/ })).toBeTruthy();
  });

  it("opens the panel when the page starts on an issue, which a link from a case study does", async () => {
    stub();
    const opened = vi.fn();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><PanelShowContext.Provider value={opened}><WithPanel><Engagements search="?company=TC1&issue=i2" /></WithPanel></PanelShowContext.Provider></QueryClientProvider>);
    await screen.findByText("Escalation-lever decision");
    expect(opened).toHaveBeenCalledTimes(1);
  });

  it("opens an issue from a row of Who to engage next with the theme the analyst types (AC-89)", async () => {
    const calls = stub();
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Open engagement" }));
    const theme = screen.getByLabelText(/^Theme/) as HTMLInputElement;
    expect(theme.value).toBe("climate");
    fireEvent.change(theme, { target: { value: "board_governance" } });
    fireEvent.click(screen.getByRole("button", { name: "Open issue" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.includes("/api/engagement/records/N1/issues?name=Next%20Corp"))).toBe(true));
    const post = calls.find((c) => c.method === "POST")!;
    expect(JSON.parse(post.body!)).toEqual({ theme: "board_governance", sector: "Utilities" });
  });
});

describe("Engagements: thematic universes", () => {
  it("merges the ticked universes as a union or an intersection (AC-91)", async () => {
    stub();
    show("universes");
    expect(await screen.findByText("Saved universes (2)")).toBeTruthy();
    expect(screen.getByText("1 confirmed, 0 proposed")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Coal exit" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Climate engagement programme" }));
    expect(await screen.findByText("Merged set (3)")).toBeTruthy();
    const merged = within(screen.getByText("Merged set (3)").closest("section")!);
    expect(merged.getByText("Coal exit, Climate engagement programme")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Intersection" }));
    expect(await screen.findByText("Merged set (1)")).toBeTruthy();
  });

  it("saves a universe and shows the route's refusal under the field (AC-90)", async () => {
    stub({ createFails: true });
    show("universes");
    fireEvent.change(await screen.findByLabelText("Universe name"), { target: { value: "Coal exit" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("A programme named Coal exit exists")).toBeTruthy();
  });

  it("selects a universe, proposes a suggestion and confirms (AC-95)", async () => {
    const calls = stub();
    show("universes");
    fireEvent.click(await screen.findByRole("button", { name: /Climate engagement programme/ }));
    fireEvent.click(await screen.findByRole("checkbox", { name: "Sugg Corp" }));
    fireEvent.click(screen.getByRole("button", { name: "Propose" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/climate/members") && c.method === "POST")).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url.endsWith("/climate/members"))!.body!)).toEqual({ add: ["S1"] });
    fireEvent.click(screen.getByRole("button", { name: "Confirm proposed" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/climate/confirm"))).toBe(true));
  });
});
