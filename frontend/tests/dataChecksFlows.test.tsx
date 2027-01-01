// @vitest-environment jsdom
// What a person does on the Data Checks screen (spec data-checks, slice 2): save a number or a sector, accept a gap, take it back, start a check.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { useState, type ReactElement } from "react";

const typed = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn() }));
const signedIn = vi.hoisted(() => ({ me: {} as Record<string, unknown> }));
const download = vi.hoisted(() => vi.fn());
vi.mock("../src/api/typedClient", () => ({
  typedApi: typed,
  unwrap: (r: { data?: unknown; error?: string }) => { if (r.error) throw new Error(r.error); return r.data; },
}));
vi.mock("../src/api/client", () => ({ api: {}, API_BASE: "", downloadFile: download }));
vi.mock("../src/lib/reviewer", () => ({ useMe: () => signedIn.me }));

import { ChecksPage } from "../src/features/data_hub";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";

type Row = Record<string, unknown>;
const RULES = [
  ["company_has_official_id", "Companies have a number", "companies", "gap"],
  ["company_has_sector", "Companies have a sector", "companies", "gap"],
  ["fact_has_source", "Values name their source", "values", "error"],
  ["fact_unit_plain", "Units are plain", "values", "error"],
  ["field_has_definition", "Fields are defined", "fields", "error"],
  ["link_ends_exist", "Links lead somewhere", "links", "error"],
] as const;
const rule = (i: number, change: Row = {}) => ({ id: RULES[i][0], title: RULES[i][1], counted: RULES[i][2], level: RULES[i][3], why: "Because.", of: 10, count: 0, before: 0, ...change });
const state = (change: Row = {}) => ({ checking: null, failed: false, errors: 0, last: { at: "2026-12-30T02:00:00", took_s: 4 }, model: { kinds: 23, relations: 36, rules: 6 }, rules: RULES.map((_, i) => rule(i, i < 2 ? { count: 2 } : {})), ...change });
const company = (key: string, name: string, change: Row = {}) => ({ key, name, country: "Germany", number: null, held_in: ["Fund One"], known_from: null, ...change });
const SAP = company("c1", "SAP");
const BMW = company("c2", "BMW", { held_in: ["Fund Two"] });
const LONE = company("c3", "Lone Ltd", { held_in: [], known_from: { kind: "document", title: "Annual report 2025" } });

let checks: Row;
let views: Record<string, Row>;
const sent = (end: string) => typed.POST.mock.calls.filter(([path]) => path.endsWith(end)).map(([, options]) => options);

beforeEach(() => {
  signedIn.me = { user_id: "u", name: "U", role: "analyst", roles: ["holdings_reader"] };
  checks = state();
  views = {
    company_has_official_id: { rule: rule(0, { count: 3, of: 3 }), total: 3, hits: [SAP, BMW, LONE], accepted: [] },
    company_has_sector: { rule: rule(1, { count: 2 }), total: 2, hits: [SAP, BMW], accepted: [company("c9", "Old Co", { reason: "Private", by: "A. Keller", at: "2026-12-01T10:00:00" })] },
    field_has_definition: { rule: rule(4, { count: 1 }), total: 1, hits: [{ key: "scope1" }], accepted: [] },
    link_ends_exist: { rule: rule(5, { count: 1 }), total: 1, hits: [{ key: "l1", relation: "ISSUED_BY", from: "Doc 1", to: "Nobody" }], accepted: [] },
  };
  typed.GET.mockImplementation(async (path: string, options?: { params?: { path?: { rule_id?: string } } }) => {
    if (path === "/api/data-hub/checks") return { data: checks };
    if (path === "/api/data-hub/checks/{rule_id}") return { data: views[options!.params!.path!.rule_id!] };
    throw new Error(`unexpected ${path}`);
  });
  typed.POST.mockImplementation(async () => ({ data: { change_id: "ch1" } }));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

function WithPanel({ page }: { page: ReactElement }) {
  const [panel, setPanel] = useState<PanelSelection | null>(null);
  return <PanelSelectionContext.Provider value={setPanel}>{page}<aside aria-label="Panel">{panel?.panes?.[0].content}</aside></PanelSelectionContext.Provider>;
}
const show = (params: string[]) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><WithPanel page={<ChecksPage params={params} />} /></MemoryRouter></QueryClientProvider>);
const panel = () => within(screen.getByRole("complementary", { name: "Panel" }));
const open = async (name: string) => fireEvent.click((await screen.findAllByRole("button", { name }))[0]);

describe("a company rule", () => {
  it("saves a number, opens the next company and takes the save back with Undo (AC-44)", async () => {
    show(["company_has_official_id"]);
    await screen.findByRole("heading", { level: 2, name: "3 of 3 companies miss it" });
    await open("SAP");
    fireEvent.change(await panel().findByLabelText("Kind"), { target: { value: "ISIN" } });
    fireEvent.change(panel().getByLabelText("Number"), { target: { value: "DE0007164600" } });
    fireEvent.click(panel().getByRole("button", { name: "Save" }));
    expect(await screen.findByText("SAP: ISIN DE0007164600 saved.")).toBeTruthy();
    expect(sent("/identifiers")[0]).toMatchObject({ body: { scheme: "ISIN", value: "DE0007164600" } });
    expect(await panel().findByText("Fund Two")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(sent("/undo")).toHaveLength(1));
  });

  it("keeps the form and says what the server refused", async () => {
    typed.POST.mockImplementation(async () => ({ error: "422: This ISIN belongs to SAP." }));
    show(["company_has_official_id"]);
    await open("BMW");
    fireEvent.change(await panel().findByLabelText("Number"), { target: { value: "DE0007164600" } });
    fireEvent.click(panel().getByRole("button", { name: "Save" }));
    expect((await panel().findByRole("alert")).textContent).toBe("This ISIN belongs to SAP.");
    expect((panel().getByLabelText("Number") as HTMLInputElement).value).toBe("DE0007164600");
  });

  it("sets a sector from the 11 sectors", async () => {
    show(["company_has_sector"]);
    await open("SAP");
    const menu = await panel().findByLabelText("Sector");
    expect(within(menu).getAllByRole("option")).toHaveLength(12);
    fireEvent.change(menu, { target: { value: "Information Technology" } });
    fireEvent.click(panel().getByRole("button", { name: "Save" }));
    expect(await screen.findByText("SAP: sector Information Technology saved.")).toBeTruthy();
    expect(sent("/sector")[0]).toMatchObject({ body: { sector: "Information Technology" } });
  });

  it("accepts a gap with a reason, and Undo takes the acceptance back", async () => {
    show(["company_has_official_id"]);
    await open("SAP");
    fireEvent.click(await panel().findByRole("button", { name: "Accept with a reason" }));
    fireEvent.change(panel().getByLabelText("Reason"), { target: { value: "Private company" } });
    fireEvent.click(panel().getByRole("button", { name: "Accept" }));
    expect(await screen.findByText("SAP is accepted.")).toBeTruthy();
    expect(sent("/accept")[0]).toMatchObject({ body: { key: "c1", reason: "Private company" } });
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(sent("/reopen")[0]).toMatchObject({ body: { key: "c1" } }));
  });

  it("can drop the form for the reason and back", async () => {
    show(["company_has_official_id"]);
    await open("SAP");
    fireEvent.click(await panel().findByRole("button", { name: "Accept with a reason" }));
    fireEvent.click(panel().getByRole("button", { name: "Cancel" }));
    expect(panel().getByRole("button", { name: "Save" })).toBeTruthy();
    expect(panel().getByRole("link", { name: "Open in Security Master" }).getAttribute("href")).toBe("#/securityMaster?company=c1");
  });

  it("shows the accepted ones with their reason and takes one back", async () => {
    show(["company_has_sector"]);
    fireEvent.click(await screen.findByRole("radio", { name: /Accepted/ }));
    expect(await screen.findByText("Private")).toBeTruthy();
    await open("Old Co");
    fireEvent.click(await panel().findByRole("button", { name: "Take back" }));
    expect(await screen.findByText("Old Co is back on the list.")).toBeTruthy();
    expect(sent("/reopen")[0]).toMatchObject({ body: { key: "c9" } });
  });

  it("narrows the list by portfolio and by words", async () => {
    show(["company_has_official_id"]);
    const held = await screen.findByLabelText("Held in");
    expect(within(held).getAllByRole("option").map((o) => o.textContent)).toEqual(["All 3", "Fund One 1", "Fund Two 1", "Not held 1"]);
    fireEvent.change(held, { target: { value: "Not held" } });
    expect(screen.queryByRole("button", { name: "SAP" })).toBeNull();
    expect(screen.getByText("Annual report 2025")).toBeTruthy();
    fireEvent.change(held, { target: { value: "all" } });
    fireEvent.change(screen.getByRole("searchbox", { name: "Search companies" }), { target: { value: "bmw" } });
    expect(screen.queryByRole("button", { name: "SAP" })).toBeNull();
    expect(screen.getByRole("button", { name: "BMW" })).toBeTruthy();
  });

  it("gives a reader the list and the link, and no form", async () => {
    signedIn.me = { user_id: "u", name: "U", role: "viewer", roles: ["holdings_reader"] };
    show(["company_has_official_id"]);
    await open("SAP");
    expect(await panel().findByRole("link", { name: "Open in Security Master" })).toBeTruthy();
    expect(panel().queryByRole("button", { name: "Save" })).toBeNull();
  });
});

describe("the other rules and the page of rules", () => {
  it("lists fields and links without a form", async () => {
    show(["field_has_definition"]);
    await open("scope1");
    expect(await panel().findByText("A wrong row is corrected where it came from.")).toBeTruthy();
    cleanup();
    show(["link_ends_exist"]);
    await open("ISSUED_BY");
    expect((await panel().findAllByText("Nobody")).length).toBeGreaterThan(0);
  });

  it("says so when a rule is unknown", async () => {
    show(["no_such_rule"]);
    expect(await screen.findByText("There is no rule of this name.")).toBeTruthy();
  });

  it("starts a check with Check now, and while it runs the page says which rule it is at", async () => {
    show([]);
    fireEvent.click(await screen.findByRole("button", { name: "Check now" }));
    await waitFor(() => expect(sent("/checks")).toHaveLength(1));
    cleanup();
    checks = state({ checking: { rule: 2 } });
    show([]);
    await screen.findByRole("heading", { level: 2, name: "Checking the data" });
    expect(screen.getAllByText("Checking")).toHaveLength(1);
    expect(screen.getAllByText("Waiting")).toHaveLength(4);
    expect((screen.getByRole("button", { name: "Check now" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("offers the three model files for download", async () => {
    show([]);
    fireEvent.click(await screen.findByRole("button", { name: "Download model" }));
    const files = screen.getAllByRole("menuitem");
    expect(files).toHaveLength(3);
    fireEvent.click(files[0]);
    await waitFor(() => expect(download).toHaveBeenCalledWith("/api/data-hub/checks/model/ontology.ttl", "arp-ontology.ttl"));
  });

  it("gives a reader no Check now", async () => {
    signedIn.me = { user_id: "u", name: "U", role: "viewer", roles: ["holdings_reader"] };
    show([]);
    await screen.findByRole("heading", { level: 2, name: "No errors" });
    expect(screen.queryByRole("button", { name: "Check now" })).toBeNull();
  });

  it("opens a rule whose gaps were all accepted from the table", async () => {
    checks = state({ rules: RULES.map((_, i) => rule(i, i === 0 ? { count: 0 } : {})) });
    views.company_has_official_id = { rule: rule(0), total: 0, hits: [], accepted: [company("c9", "Old Co", { reason: "Private", by: "A", at: "2026-12-01T10:00:00" })] };
    show([]);
    expect(await screen.findByRole("button", { name: "Look: Companies have a number" })).toBeTruthy();
  });
});
