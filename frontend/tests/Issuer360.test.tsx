// Issuer 360 page (spec stewardiq-stewardos, slice 6), against a stubbed API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Issuer360 } from "../src/features/stewardiq/Issuer360";

const U = "11111111-1111-4111-8111-111111111111";
const V = "22222222-2222-4222-8222-222222222222";
const ROOM = {
  company_uuid: U, issuer_name: "Test Corp", sector: "Utilities", country: "DE", identifiers: { ISIN: "DE0007037129" },
  programmes: [{ programme_id: "climate", label: "Climate", status: "enrolled", objective_count: 1 }],
  engagements: [{ engagement_id: "e1", theme: "Coal exit", status: "open", interaction_class: "Engagement", voice_eligible: true,
    collaboration_mode: "Individual", coalition_role: "N/A (Individual)", max_allowed_influence: 5, started_at: null }],
  objectives: [{ objective_id: "o1", engagement_id: "e1", description: "Publish a coal exit date", programme_id: "climate", objective_status: "on track", milestone_progress_pct: 50 }],
  watchdog: { commitments: [{ commitment_id: "c1", engagement_id: "e1", text: "Publish SBTi target", status: "open", watchdog_verdict: null,
    verified_doc_id: null, verified_xbrl_tag: null, target_date: "2026-12-31" }], counts: { total: 1, open: 1, fulfilled: 0, broken: 0 } },
  programme_assessments: [],
  voice_assessments: [],
  sector_barriers: { sector: "Utilities", barriers: [] },
  votes: [{ decision_id: "d1", meeting_date: "2025-05-14", item_number: "1", description: "Elect Director Anna Berg", vote: "for", against_management: false, linked_objective_ids: [] }],
};
const HISTORY = { items: [
  { id: "a", kind: "dialogue", occurred_at: "2026-01-01T00:00:00+00:00", summary: "Older call", actor: "bob" },
  { id: "b", kind: "dialogue", occurred_at: "2026-03-01T00:00:00+00:00", summary: "Newer call", actor: "bob" },
] };
const MEETING = { meeting_id: "M1", company_name: "Test Corp", company_uuid: U, meeting_date: "2025-05-14", items: 2, open_items: 2, against_items: 1 };
const DETAIL = { ...MEETING, facts: [], items: [
  { item_id: "M1-1", item_number: "1", description: "Elect Director Anna Berg", kind: "director_election", director_name: "Anna Berg", management_recommendation: "for",
    recommendation: { final_direction: "against", status: "evaluated" }, filed_votes: [] },
  { item_id: "M1-2", item_number: "2", description: "Report on Pay Gaps", kind: "other", director_name: null, management_recommendation: "against", recommendation: null, filed_votes: [] },
] };

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (r: RequestInfo | URL) => String(r instanceof Request ? r.url : r);

function stub(o: { issuers?: unknown[]; open?: unknown[]; all?: unknown[]; meetingsFail?: boolean } = {}) {
  const fetch = vi.fn(async (input: RequestInfo | URL) => {
    const u = urlOf(input);
    if (u.includes("/voting/meetings/M1")) return json(DETAIL);
    if (u.includes("/voting/meetings")) {
      if (o.meetingsFail) return json({ detail: "gone" }, 404);
      return json(u.includes("company_uuid=") ? (o.all ?? [MEETING]) : (o.open ?? []));
    }
    if (u.includes("/api/waiting")) return json({ review: 0, decisions: 0, ballots: 2, total: 2 });
    if (u.includes("/brief")) return new Response("# Gap briefing\n", { status: 200, headers: { "Content-Type": "text/markdown" } });
    if (u.includes("/history")) return json(HISTORY);
    if (u.includes("/warroom")) return json(ROOM);
    if (u.endsWith(`/api/companies/${U}`)) return json({ name: "Test Corporation" });
    return json({ issuers: o.issuers ?? [] });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

function show(params: string[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><Issuer360 params={params} /></QueryClientProvider>);
}
const issuer = (uuid: string, name: string, engagement_count: number) => ({ company_uuid: uuid, name, sector: "Utilities", country: "DE", engagement_count });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("Issuer 360", () => {
  it("shows None yet. and stays put with no companies (AC-78b)", async () => {
    stub();
    window.location.hash = "#/issuer360";
    show([]);
    expect(await screen.findByText("None yet.")).toBeTruthy();
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Issuer 360");
    expect(window.location.hash).toBe("#/issuer360");
  });

  it("opens the dossier of a company in the address even when the lists do not know it (AC-80, AC-82)", async () => {
    stub();
    show([U]);
    expect(await screen.findByRole("heading", { level: 2, name: "Test Corp" })).toBeTruthy();
    expect(screen.getByText("Companies (0)")).toBeTruthy();
  });

  it("links Proxy Desk's company view by the registry name, not the dossier row's", async () => {
    stub({ issuers: [issuer(U, "TEST CORP", 1)] });
    show([U]);
    const link = await screen.findByRole("link", { name: "Proxy Desk Company Analysis" });
    await vi.waitFor(() => expect(link.getAttribute("href")).toBe("#/proxybeacon/analytics?view=company&company=Test%20Corporation"));
  });

  it("opens the first company by name and counts the distinct companies (AC-78)", async () => {
    stub({ issuers: [issuer(V, "Zeta Ltd", 1)], open: [MEETING] });
    window.location.hash = "#/issuer360";
    show([]);
    expect(await screen.findByText("Companies (2)")).toBeTruthy();
    await vi.waitFor(() => expect(window.location.hash).toBe(`#/issuer360/${U}`));
  });

  it("lists a meeting-only company as Votes to decide and moves it to Engaged once it is engaged (AC-83)", async () => {
    stub({ open: [MEETING] });
    show([]);
    fireEvent.click(await screen.findByRole("tab", { name: "Not engaged" }));
    fireEvent.change(screen.getByLabelText("Search companies"), { target: { value: "test" } });
    const row = (await screen.findByRole("link", { name: /Test Corp/ }));
    expect(within(row).getByText("Votes to decide")).toBeTruthy();
    cleanup();
    stub({ issuers: [issuer(U, "Test Corp", 1)], open: [MEETING] });
    show([]);
    fireEvent.click(await screen.findByRole("tab", { name: "Engaged" }));
    const engaged = await screen.findByRole("link", { name: /Test Corp/ });
    expect(within(engaged).getByText("Engaged")).toBeTruthy();
  });

  it("shows the votes to decide from the waiting counts, amber when above 0", async () => {
    stub({ issuers: [issuer(U, "Test Corp", 1)] });
    show([U]);
    const value = (await screen.findByText("votes to decide")).previousElementSibling!;
    await vi.waitFor(() => expect(value.textContent).toBe("2"));
    expect(value.className).toContain("i360-amber");
  });

  it("shows the dossier sections, the item table and the link to Proxy Desk (AC-79, AC-83b)", async () => {
    stub({ issuers: [issuer(U, "Test Corp", 1)] });
    show([U]);
    expect(await screen.findByRole("heading", { level: 2, name: "Test Corp" })).toBeTruthy();
    const meetings = (await screen.findByRole("heading", { name: "Meetings and recommendations" })).closest("section")!;
    expect(await within(meetings).findByText("2 ballot items, 1 against")).toBeTruthy();
    expect(within(meetings).getByText("14 May 2025")).toBeTruthy();
    const rows = await within(meetings).findAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[1]).getByText("against")).toBeTruthy();
    expect(within(rows[2]).getByText("Not evaluated")).toBeTruthy();
    expect(within(meetings).getByRole("link", { name: "Open in Proxy Desk" }).getAttribute("href")).toBe("#/proxybeacon?meeting=M1");
    const commitments = screen.getByRole("heading", { name: "Commitments" }).closest("section")!;
    expect(within(commitments).getByText("1 open · 0 fulfilled · 0 broken")).toBeTruthy();
    expect(within(screen.getByRole("heading", { name: "Votes filed" }).closest("section")!).getAllByRole("row")).toHaveLength(2);
    expect(screen.getByText("Publish a coal exit date")).toBeTruthy();
    expect(screen.getByText("climate · 50 % of milestones")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open company ledger" }).getAttribute("href")).toBe(`#/companies/${U}`);
    const timeline = screen.getByRole("heading", { name: "Timeline" }).closest("section")!;
    const lines = (await within(timeline).findAllByRole("listitem")).map((li) => li.textContent);
    expect(lines).toEqual(["1 Mar 2026Newer call", "1 Jan 2026Older call"]);
  });

  it("shows only the meetings of this company, whatever the route returns", async () => {
    stub({ issuers: [issuer(U, "Test Corp", 1)], all: [{ ...MEETING, meeting_id: "M9", company_uuid: V, items: 9 }] });
    show([U]);
    const meetings = (await screen.findByRole("heading", { name: "Meetings and recommendations" })).closest("section")!;
    expect(await within(meetings).findByText("None yet.")).toBeTruthy();
    expect(within(meetings).queryByText(/9 ballot items/)).toBeNull();
  });

  it("keeps the dossier when the votes cannot be loaded, and says so in their section", async () => {
    stub({ issuers: [issuer(U, "Test Corp", 1)], meetingsFail: true });
    show([U]);
    expect(await screen.findByRole("heading", { level: 2, name: "Test Corp" })).toBeTruthy();
    expect(await screen.findByText(/The meetings could not be loaded/)).toBeTruthy();
    expect(screen.getByText("Publish SBTi target")).toBeTruthy();
  });

  it("downloads the briefing as <issuer name> briefing.md (AC-82)", async () => {
    stub({ issuers: [issuer(U, "Test Corp", 1)] });
    const names: string[] = [];
    vi.stubGlobal("URL", Object.assign(globalThis.URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { names.push(this.download); });
    show([U]);
    fireEvent.click(await screen.findByRole("button", { name: "Stage gap briefing" }));
    await vi.waitFor(() => expect(names).toEqual(["Test Corp briefing.md"]));
    click.mockRestore();
  });

  it("says why a briefing could not be made, without the status code", async () => {
    const answer = stub({ issuers: [issuer(U, "Test Corp", 1)] });
    vi.stubGlobal("fetch", async (input: RequestInfo | URL) => (urlOf(input).includes("/brief") ? json({ detail: "The store is down" }, 500) : answer(input)));
    show([U]);
    fireEvent.click(await screen.findByRole("button", { name: "Stage gap briefing" }));
    expect(await screen.findByText(/The store is down/)).toBeTruthy();
    expect(document.body.textContent).not.toContain("500:");
  });
});
