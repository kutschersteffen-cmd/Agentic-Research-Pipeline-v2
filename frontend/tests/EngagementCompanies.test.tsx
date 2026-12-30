// Spec engagement-desk, slice 1: the Companies page of StewardIQ against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useParams } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { CompaniesPage } from "../src/features/stewardiq/desk/CompaniesPage";
import { PanelHost } from "./PanelHost";

const YEAR = new Date().getUTCFullYear();
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const company = (over: Record<string, unknown> = {}) => ({
  company_uuid: "c-a", name: "Alpha Steel", isin: "DE000A", lei: null, country: "Germany", sector: "Materials", region: "Europe ex UK", themes: ["transition"],
  individual_theme: null, lead: "A. Lead", why: "Largest emitter", state: "none", engaged_on: null, engaged_kind: null, contacts: {}, stage: null, result: null,
  not_engaged_reason: null, held_eur: 2_000_000, portfolios: 1, financed_t: 38_000, simulated: false, ...over,
});
const contact = (id: string, over: Record<string, unknown>) => ({
  contact_id: id, engagement_id: "e1", kind: "call", date: "2025-03-01", title: `Title ${id}`, summary: "Summary", notes: null, points: [], answered: false, sent_text: null, with_whom: "Chair",
  our_side: null, place: null, minutes: null, logged_by: "A. Lead", theme: "Transition", objective_id: null, step_before: null, step_after: null, file: null, simulated: false, ...over,
});
const RECORD = {
  programmes: [], contacts: [contact("new", { kind: "letter", date: "2025-06-02" }), contact("old", {})],
  engagements: [{
    company_id: "c-a", engagement_id: "e1", theme: "Climate mitigation", desk_theme: "Transition", lead: null, open: true, reason: null, started_at: "2025-01-01", step: "Contacted", steps: [], promises: [], simulated: false,
    next_step: { text: "Send the questions", due: "2026-01-14" }, objectives: [{ objective_id: "o1", description: "Publish a plan", measured_by: null, target_date: "2027-12-31" }],
  }],
};
const MEETING = {
  meeting_id: "m1", meeting_date: "2025-05-20", meeting_type: "Annual", source: "vds",
  items: [{ against_management: true, description: "Elect the chair", item_number: "1", management_recommendation: "for", proponent: null, rationale: "Not independent", vote: "against" }],
};

let list: Record<string, unknown>;
let check: unknown;
let sent: [method: string, path: string, body: Record<string, unknown>][];
let refuse: string | null;

beforeEach(() => {
  list = { year: YEAR, version: 3, holdings_as_of: `${YEAR}-11-12`, held_companies: 40, companies: [company()], history: [] };
  [sent, refuse] = [[], null];
  setMe({ user_id: "u", name: "u", role: "analyst", roles: ["holdings_reader"], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (request.method !== "GET") {
      sent.push([request.method, pathname.replace(/.*\/lists/, ""), pathname.endsWith("/check") ? {} : await request.json()]);
      if (pathname.endsWith("/check")) return json(check);
      return refuse ? json({ detail: refuse }, 409) : json(list, pathname.endsWith("/companies") ? 201 : 200);
    }
    if (pathname.endsWith("/lists")) return json({ years: [{ year: YEAR - 1, companies: 1, engaged: 0 }] });
    if (pathname.includes("/desk/lists/")) return json({ ...list, year: Number(pathname.split("/").pop()) });
    if (pathname.endsWith("/stewardship")) return json(RECORD);
    if (pathname.endsWith("/meetings")) return json({ meetings: [MEETING] });
    if (pathname === "/api/companies") return json([{ id: "c-b", name: "Beta Power", country: "France", sector: null, identifiers: [{ scheme: "ISIN", value: "FR000B" }] }]);
    return json({}, 404);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

const Page = () => <CompaniesPage view={useParams().view} />;
const open = (path = "") => render(
  <QueryClientProvider client={createQueryClient()}>
    <MemoryRouter initialEntries={[`/stewardiq/companies${path}`]}>
      <PanelHost><Routes><Route path="/stewardiq/companies/:view?" element={<Page />} /></Routes></PanelHost>
    </MemoryRouter>
  </QueryClientProvider>,
);
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("the engagement list", () => {
  it("Show all empties the filters and the search of the table", async () => {
    list.companies = Array.from({ length: 12 }, (_, i) => company({ company_uuid: `c-${i}`, name: `Company ${i}`, state: i ? "none" : "engaged" }));
    open();
    await screen.findByText("Company 11");
    type("Search companies", "Company 11");
    fireEvent.click(within(screen.getByRole("group", { name: "Engaged" })).getByText("Engaged", { exact: true, selector: "button, label" }));
    expect(screen.getByText("11 companies are hidden by filters.")).toBeTruthy();
    press("Show all");
    expect(screen.getAllByRole("row")).toHaveLength(13);
    expect(screen.queryByText(/hidden by filters/)).toBeNull();
  });
  it("shows the company, what it was engaged on, and no holdings to a user without the right", async () => {
    list = { ...list, holdings_as_of: null, held_companies: null, companies: [company({ held_eur: null, portfolios: null, financed_t: null })] };
    open();
    const row = within((await screen.findByRole("button", { name: "Alpha Steel" })).closest("tr")!);
    expect(row.getByText("Transition")).toBeTruthy();
    expect(row.getByText("Not yet")).toBeTruthy();
    expect(row.getByText("Not started")).toBeTruthy();
    expect(screen.getByText("You may not see holdings.")).toBeTruthy();
    expect(screen.queryByText("Held, €m")).toBeNull();
    expect(screen.queryByRole("button", { name: /^All \d/ })).toBeNull();
  });

  it("opens the profile: newest contact, earlier ones, votes, and no way to an engagement", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Alpha Steel" }));
    expect(await screen.findByRole("heading", { name: "Title new" })).toBeTruthy();
    const panel = within(screen.getByRole("complementary", { name: "Context" }));
    for (const text of ["Publish a plan", "Send the questions", "Title old", "1 against", "Not independent", "38 kt"]) expect(panel.getByText(text)).toBeTruthy();
    expect(panel.getByRole("link", { name: "Stewardship page" }).getAttribute("href")).toBe("#/companies/c-a/stewardship");
    expect(panel.queryByRole("button", { name: "Open engagement" })).toBeNull();
    expect(panel.queryByText("Climate mitigation")).toBeNull();
  });

  it("changes themes only with a reason, and takes it back", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Alpha Steel" }));
    press("Change themes");
    fireEvent.click(screen.getByLabelText("AI"));
    const save = screen.getByRole<HTMLButtonElement>("button", { name: "Save" });
    expect(save.disabled).toBe(true);
    type("Why the change", "New model");
    expect(save.disabled).toBe(false);
    fireEvent.click(save);
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await vi.waitFor(() => expect(sent).toEqual([
      ["PUT", `/${YEAR}/companies/c-a`, { themes: ["transition", "ai"], individual_theme: "", reason: "New model", version: 3 }],
      ["PUT", `/${YEAR}/companies/c-a`, { themes: ["transition"], individual_theme: null, reason: "Undone", version: 3 }],
    ]));
  });

  it("says why a change was refused", async () => {
    refuse = "Someone else changed this. Reload and try again.";
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Alpha Steel" }));
    press("Take off list");
    type("Why it comes off the list", "Sold");
    press("Take off");
    expect(await screen.findByText(refuse)).toBeTruthy();
  });

  it("puts a company back as it was after it was taken off", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Alpha Steel" }));
    press("Take off list");
    type("Why it comes off the list", "Sold");
    press("Take off");
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await vi.waitFor(() => expect(sent[1]).toEqual(["POST", `/${YEAR}/companies`,
      { company_uuid: "c-a", themes: ["transition"], individual_theme: null, lead: "A. Lead", why: "Largest emitter", reason: "Undone", version: 3 }]));
  });

  it("asks a past year for the reason, and offers nothing else but the file", async () => {
    open(`?year=${YEAR - 1}`);
    expect(await screen.findByText("Reason missing")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add company" })).toBeNull();
    type("Why Alpha Steel was not engaged", "No capacity");
    press("Save");
    await vi.waitFor(() => expect(sent).toEqual([["PUT", `/${YEAR - 1}/companies/c-a/not-engaged`, { reason: "No capacity", version: 3 }]]));
  });

  it("lets a person correct the reason of a past year", async () => {
    list = { ...list, companies: [company({ not_engaged_reason: "No capcity" })] };
    open(`?year=${YEAR - 1}`);
    expect(await screen.findByText("No capcity")).toBeTruthy();
    press("Change the reason for Alpha Steel");
    type("Why Alpha Steel was not engaged", "No capacity");
    press("Save");
    await vi.waitFor(() => expect(sent).toEqual([["PUT", `/${YEAR - 1}/companies/c-a/not-engaged`, { reason: "No capacity", version: 3 }]]));
  });
});

describe("filling the list", () => {
  it("adds a company of the registry with themes and a reason", async () => {
    list = { ...list, companies: [] };
    open();
    expect(await screen.findByText(`There is no engagement list for ${YEAR} yet.`)).toBeTruthy();
    press("Add company");
    type("Company", "beta");
    fireEvent.click(await screen.findByRole("button", { name: /Beta Power/ }));
    expect(await screen.findByText(/No portfolio holds this company/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Nature"));
    type("Why", "Two accidents");
    press("Add to list");
    expect(await screen.findByText("Beta Power added.")).toBeTruthy();
    expect(sent).toEqual([["POST", `/${YEAR}/companies`, { company_uuid: "c-b", themes: ["nature"], individual_theme: "", why: "Two accidents", lead: "", version: 3 }]]);
  });

  it("checks a file first and stores it with the choices", async () => {
    check = {
      version: 3, rows: 1, on_list: 0, new: 0, not_held: 1, taken_off: 1, entries: [],
      changes: [
        { row: 2, company_uuid: "c-b", name: "Beta Power", change: "Not held", detail: "Nature", file_themes: ["nature"], choices: ["Add", "Leave out"], default: "Leave out", entry: { company_uuid: "c-b", themes: ["nature"], individual_theme: null, lead: null } },
        { row: null, company_uuid: "c-a", name: "Alpha Steel", change: "Taken off", detail: "Transition", file_themes: [], choices: ["Take off", "Keep"], default: "Keep", entry: null },
      ],
    };
    open("/load");
    fireEvent.change(await screen.findByLabelText(`File for ${YEAR}`), { target: { files: [new File(["ISIN;Theme"], "list.csv")] } });
    const save = await screen.findByRole<HTMLButtonElement>("button", { name: "Save list" });
    expect(save.disabled).toBe(true); // the defaults change nothing
    press("Add");
    press("Take off");
    fireEvent.click(save);
    expect(await screen.findByText("The list is saved.")).toBeTruthy();
    expect(sent[1]).toEqual(["POST", `/${YEAR}/load`, { entries: [{ company_uuid: "c-b", themes: ["nature"], individual_theme: null, lead: null }], removed: ["c-a"], file_name: "list.csv", version: 3 }]);
  });
});
