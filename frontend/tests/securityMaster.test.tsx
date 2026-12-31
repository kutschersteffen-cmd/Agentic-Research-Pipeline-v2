// @vitest-environment jsdom
// The Security Master page (spec data-hub, slice 3): what each tab shows and what each button sends.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { HashRouter } from "react-router-dom";

const typed = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn() }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: typed,
  unwrap: (r: { data?: unknown; error?: { detail: string; status: number } }) => { if (r.error) throw new Error(`${r.error.status}: ${r.error.detail}`); return r.data; },
}));

import { SecurityMasterPage } from "../src/features/data_hub/master/SecurityMasterPage";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";
import { never, pressUnanswered } from "./noAnswer";

const M = "/api/data-hub/master";
const RIGHT = { security_id: "right", isin: "KR7000660001", name: "Right, Alpha", asset_class: "right", held_in: [{ portfolio: "World Fund", value_eur: 714.4 }],
  suggestion: { company_id: "alpha", name: "Alpha", reasons: ["Same name in the holdings file", "Same country, KR"] } };
const fund = (id: string) => ({ security_id: id, isin: null, name: `Fund ${id}`, asset_class: "fund", held_in: [{ portfolio: "A", value_eur: 1000 }, { portfolio: "B", value_eur: 2500 }], suggestion: null });
const isin = (identifier_id: number, value: string, valid_to: string | null = null) => ({ identifier_id, scheme: "ISIN", value, valid_from: "2026-01-01", valid_to });
const entry = (company_id: string, name: string, country: string | null, value: string) =>
  ({ company_id, name, name_apart: country ? `${name} (${country})` : name, country, sector: null, identifiers: [isin(1, value)], held_in: [{ portfolio: "World Fund", value_eur: 10 }], votes: 2, engagements: 0 });
const GAMMA = { name: "Gamma", advice: "Merge", entries: [entry("g1", "Gamma", null, "DE0007236101"), entry("g2", "Gamma", null, "US5949181045")] };
const BETA = { name: "Beta", advice: "Keep apart", entries: [entry("b1", "Beta", "Sweden", "DE0007164600"), entry("b2", "Beta", "United States", "US0378331005")] };
const change = (change_id: string, title: string, more = {}) => ({ change_id, kind: "match", title, by_name: "Ana", at: "2026-12-23T10:00:00Z", undone_at: null, undone_by_name: null, can_undo: true, detail: "", ...more });
const ROW = { company_id: "alpha", name: "Alpha", country: "South Korea", sector: "Health Care", identifiers: [isin(7, "KR7005930003"), isin(8, "KR7000660001", "2026-05-01")] };

let answers: Record<string, unknown>;
let refused: Record<string, unknown>;
beforeAll(() => { HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.open = true; }; HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.open = false; }; });
beforeEach(() => {
  refused = {};
  answers = {
    [`${M}/unmatched`]: { rows: [RIGHT, fund("f1"), fund("f2")], cash: { lines: 65, currencies: ["EUR", "USD"] }, set_aside: [fund("f3")] },
    [`${M}/twice`]: { groups: [GAMMA, BETA] },
    [`${M}/companies`]: { total: 1, rows: [ROW], countries: ["South Korea"], sectors: ["Health Care"] },
    [`${M}/companies/{company_id}`]: { ...ROW, restricted: false, held_in: [{ portfolio: "World Fund", security: "KR7005930003", value_eur: 1000 }] },
    [`${M}/companies/{company_id}/changes`]: { changes: [change("c1", "Created Alpha")] },
    "/api/data-hub/companies/merge-preview": { moves: [{ what: "Holdings", rows: 3 }] },
    "/api/data-hub/changes": [change("c1", "Matched Right, Alpha to Alpha"), change("c2", "Released", { kind: "release", can_undo: false, detail: "Security Master: 3 new, 2 changed, 1 gone" }),
      change("c3", "Kept Beta apart", { undone_at: "2026-12-23T11:00:00Z", undone_by_name: "Ben", can_undo: false })],
  };
  const answer = async (path: string, key = path) => (refused[path] ? { error: refused[path] } : { data: answers[key] ?? change("new", "Done it") });
  typed.GET.mockImplementation((path: string) => answer(path));
  typed.POST.mockImplementation((path: string) => answer(path, `POST ${path}`));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); window.location.hash = ""; });

function App() {
  const [panel, setPanel] = useState<PanelSelection | null>(null);
  return <PanelSelectionContext.Provider value={setPanel}><SecurityMasterPage /><aside aria-label="Panel">{panel?.panes?.[0].content}</aside></PanelSelectionContext.Provider>;
}
function open(address = "") {
  window.location.hash = `#/securityMaster${address}`;
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><HashRouter><App /></HashRouter></QueryClientProvider>);
}
const panel = () => within(screen.getByRole("complementary", { name: "Panel" }));
const press = async (name: string | RegExp) => fireEvent.click(await screen.findByRole("button", { name }));
const inPanel = async (name: string | RegExp) => fireEvent.click(await panel().findByRole("button", { name }));
const posts = () => typed.POST.mock.calls.map(([path, options]) => [path, options?.params?.path ?? null, options?.body ?? null]);
const type = (label: string | RegExp, value: string) => fireEvent.change(panel().getByLabelText(label), { target: { value } });

describe("To match", () => {
  it("shows the suggestion with its reasons, matches, and takes it back", async () => {
    open();
    await press("Right, Alpha");
    expect(await panel().findByText("Same country, KR")).toBeTruthy();
    await inPanel("Match to Alpha");
    await press("Undo");
    await waitFor(() => expect(posts()).toEqual([
      [`${M}/match`, null, { security_id: "right", company_id: "alpha" }],
      ["/api/data-hub/changes/{change_id}/undo", { change_id: "new" }, null],
    ]));
    await waitFor(() => expect(screen.queryByText("Done it.")).toBeNull());
  });

  it("adds up what several portfolios hold, and folds away what is set aside", async () => {
    open();
    const row = (await screen.findByRole("button", { name: "Fund f1" })).closest("tr")!;
    expect(row.textContent).toContain("2 portfolios");
    expect(row.textContent).toContain("EUR 3,500");
    expect(screen.getByText("Set aside: 65 cash lines, 1 security")).toBeTruthy();
    expect(screen.getByRole("tab", { name: "To match 3" })).toBeTruthy();
  });

  it("sets funds aside together", async () => {
    open();
    await press("Fund f1");
    expect(await panel().findByText("ARP found no company that clearly fits.")).toBeTruthy();
    await inPanel("No company needed");
    fireEvent.click(panel().getByRole("checkbox", { name: /Also the 1 other security of the kind fund/ }));
    await inPanel("Set aside");
    await waitFor(() => expect(posts()).toEqual([[`${M}/set-aside`, null, { security_ids: ["f1", "f2"] }]]));
  });

  it("matches to a company that a person looks up", async () => {
    open();
    await press("Fund f1");
    await inPanel("Choose a company");
    type("Name, ISIN, LEI, CIK or ticker", "alp");
    fireEvent.click(await panel().findByRole("radio", { name: /^Alpha/ }));
    await inPanel("Match to Alpha");
    await waitFor(() => expect(posts()).toEqual([[`${M}/match`, null, { security_id: "f1", company_id: "alpha" }]]));
  });

  it("creates a company for the security, a second one of the name only when asked", async () => {
    open();
    await press("Right, Alpha");
    await inPanel("Create a company");
    type("Name", "Alpha");
    refused[`${M}/companies`] = { status: 409, detail: "Alpha already exists." };
    await inPanel("Create and match");
    expect((await panel().findByRole("alert")).textContent).toBe("Alpha already exists.");
    refused = {};
    await inPanel("Create a second one");
    await waitFor(() => expect(posts().at(-1)).toEqual([`${M}/companies`, null,
      { name: "Alpha", country: null, sector: null, security_id: "right", even_so: true, identifiers: [{ scheme: "ISIN", value: "KR7000660001" }] }]));
  });

  it("says what a person without holdings access may not see, and offers to read again after a failure", async () => {
    refused[`${M}/unmatched`] = { status: 403, detail: "no" };
    open();
    expect(await screen.findByText("Needs holdings access.")).toBeTruthy();
    cleanup();
    refused[`${M}/unmatched`] = { status: 500, detail: "no" };
    open();
    refused = await screen.findByText("ARP could not read the securities. Nothing was changed.").then(() => ({}));
    await press("Try again");
    expect(await screen.findByRole("button", { name: "Right, Alpha" })).toBeTruthy();
  });
});

describe("Listed twice", () => {
  it("merges into the entry a person picks, after showing what moves", async () => {
    open("?tab=twice");
    await press("Gamma");
    await inPanel("Merge");
    expect(posts()).toEqual([]);
    fireEvent.click(panel().getByRole("radio", { name: /^Entry 2/ }));
    expect(await panel().findByText("Holdings")).toBeTruthy();
    await inPanel("Merge");
    await waitFor(() => expect(posts()).toEqual([["/api/data-hub/companies/merge", null, { keep: "g2", drop: "g1" }]]));
    expect(await screen.findByText("Gamma is one company now.")).toBeTruthy();
  });

  it("keeps two companies apart under names that say so", async () => {
    open("?tab=twice");
    await press("Beta");
    await inPanel("Keep apart");
    type("Name of entry 1", "Beta Bankers");
    await inPanel("Keep apart");
    await waitFor(() => expect(posts()).toEqual([[`${M}/keep-apart`, null, { company_ids: ["b1", "b2"], names: { b1: "Beta Bankers", b2: "Beta (United States)" } }]]));
  });

  it("follows ARP for all after naming both counts, and says what failed", async () => {
    answers[`POST ${M}/twice/follow`] = { merged: 0, kept_apart: 1, failed: [{ name: "Gamma", reason: "Not these two." }] };
    open("?tab=twice");
    await press("Follow ARP for all");
    expect(screen.getByText("ARP will merge 1 name and keep 1 name apart. Each can be undone on its own.")).toBeTruthy();
    await press("Follow ARP");
    expect(await screen.findByText("Gamma stays in the list: Not these two.")).toBeTruthy();
  });
});

describe("All companies", () => {
  it("filters, says what was searched, and creates a company", async () => {
    open("?tab=companies");
    expect((await screen.findByRole("link", { name: "Alpha" })).getAttribute("href")).toBe("#/securityMaster?tab=companies&company=alpha");
    fireEvent.change(screen.getByLabelText("Country"), { target: { value: "South Korea" } });
    answers[`${M}/companies`] = { total: 0, rows: [], countries: [], sectors: [] };
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "XX0" } });
    expect(await screen.findByText("No company for “XX0”. ARP searched names, ISIN, LEI, CIK and ticker, also ended ones.")).toBeTruthy();
    expect(typed.GET.mock.calls.at(-1)![1].params.query).toMatchObject({ q: "XX0", country: "South Korea" });
    answers[`POST ${M}/companies`] = change("new", "Created Delta");
    await press("Create a company");
    type("Name", "Delta");
    type("LEI", "5299");
    await inPanel("Create");
    expect(await screen.findByText("Created Delta.")).toBeTruthy();
  });

  it("keeps the search in the address and takes it from there again (nine-medium-ux-findings AC-17)", async () => {
    open("?tab=companies");
    await screen.findByRole("link", { name: "Alpha" });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "alp" } });
    await waitFor(() => expect(window.location.hash).toBe("#/securityMaster?tab=companies&q=alp"), { timeout: 2000 });
    cleanup();
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><HashRouter><App /></HashRouter></QueryClientProvider>);
    expect((await screen.findByRole("searchbox") as HTMLInputElement).value).toBe("alp");
  });

  it("shows one company and corrects an identifier on a date", async () => {
    open("?tab=companies&company=alpha");
    expect(await screen.findByRole("heading", { level: 1, name: "Alpha" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Correct KR7000660001" })).toBeNull(); // ended
    await press("Correct KR7005930003");
    type("Value", "KR7000270009");
    fireEvent.click(panel().getByRole("radio", { name: /^Changed on a date/ }));
    type("New value valid from", "2026-11-15");
    await inPanel("Save");
    await waitFor(() => expect(posts()).toEqual([[`${M}/companies/{company_id}/identifiers/{identifier_id}/correct`, { company_id: "alpha", identifier_id: 7 }, { value: "KR7000270009", kind: "changed", on: "2026-11-15" }]]));
  });

  it("shows the company page as identifiers with Correct in the row, a link to the company page and the company and holdings as cards (new-screens slice 8)", async () => {
    open("?tab=companies&company=alpha");
    expect(await screen.findByRole("heading", { level: 1, name: "Alpha" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open company page" })).toBeTruthy();
    const table = within(screen.getAllByRole("table")[0]); // the identifiers; the changes follow
    expect(table.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Kind", "Value", "Valid from", "Valid to", "Correct"]);
    expect(table.getByRole("button", { name: "Correct KR7005930003" }).textContent).toBe("Correct");
    const about = within(screen.getByRole("complementary", { name: "About the company" }));
    expect(about.getByRole("heading", { name: "Company" })).toBeTruthy();
    expect(about.getByRole("heading", { name: "Held in" })).toBeTruthy();
    expect(about.getByText("On the restricted list")).toBeTruthy();
  });

  it("says what is not known, that nothing is held and that no changes exist (new-screens slice 8)", async () => {
    answers[`${M}/companies/{company_id}`] = { company_id: "alpha", name: "Alpha", country: null, sector: null, identifiers: [], restricted: true, held_in: [] };
    answers[`${M}/companies/{company_id}/changes`] = { changes: [] };
    open("?tab=companies&company=alpha");
    expect(await screen.findByText("Sector and country are not known")).toBeTruthy();
    expect(screen.getByText("None yet.")).toBeTruthy();
    expect(screen.getByText(/^No changes yet/)).toBeTruthy();
    const about = within(screen.getByRole("complementary", { name: "About the company" }));
    expect(about.getAllByText("Not known")).toHaveLength(2);
    expect(about.getByText("Yes")).toBeTruthy(); // on the restricted list
    expect(about.getByText("No portfolio holds it.")).toBeTruthy();
  });

  it("says that holdings need access when a person may not see them (new-screens slice 8)", async () => {
    answers[`${M}/companies/{company_id}`] = { ...ROW, restricted: false, held_in: null };
    open("?tab=companies&company=alpha");
    expect(await screen.findByText("Needs holdings access.")).toBeTruthy();
  });

  it("adds an identifier, and names the company that has it already", async () => {
    open("?tab=companies&company=alpha");
    await press("Add identifier");
    fireEvent.change(await panel().findByLabelText("Kind"), { target: { value: "LEI" } });
    type("Value", "X");
    refused[`${M}/companies/{company_id}/identifiers`] = { status: 409, detail: "This LEI belongs to Beta." };
    await inPanel("Save");
    expect((await panel().findByRole("alert")).textContent).toBe("This LEI belongs to Beta.");
  });
});

describe("Changes", () => {
  it("shows who did what, links a release and names what is in the way of an undo", async () => {
    open("?tab=changes");
    expect((await screen.findByRole("link", { name: "Released" })).getAttribute("href")).toBe("#/release");
    expect(screen.getByText("Security Master: 3 new, 2 changed, 1 gone")).toBeTruthy();
    expect(screen.getByText("Undone by Ben")).toBeTruthy();
    refused["/api/data-hub/changes/{change_id}/undo"] = { detail: { message: "1 later changes are in the way.", blocked_by: [{ title: "Merged Beta into Alpha" }] } };
    await press("Undo: Matched Right, Alpha to Alpha");
    expect((await screen.findByRole("alert")).textContent).toBe("Later changes are in the way. Undo them first: Merged Beta into Alpha.");
  });
});

it("says after 30 s that an undo got no answer (spec recheck-findings, AC-13)", async () => {
  open("?tab=changes");
  const undo = () => screen.getByRole("button", { name: "Undo: Matched Right, Alpha to Alpha" });
  await waitFor(undo);
  typed.POST.mockImplementation(never);
  await pressUnanswered(undo);
});
