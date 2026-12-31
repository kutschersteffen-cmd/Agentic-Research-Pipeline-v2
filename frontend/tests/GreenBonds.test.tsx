// The Green Bonds project (spec argus-project-screens, slice 6): bonds to follow, use of proceeds, portfolios, a bond's page, a missing report.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { byPortfolio, money, reportsOf, tonnes, type Cell, type Followed } from "../src/features/argus/projects/green-bonds/figures";
import { createQueryClient } from "../src/lib/queryClient";
import { ArgusProject } from "../src/pages/ArgusProject";
import type { ArgusProfileOverrides, Bond, Project } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const P = "/api/argus/projects/green-bonds";
const PRESET = "sch_green_bond_report";
const project = (over: Partial<Project> = {}): Project => ({ project_id: "green-bonds", name: "Green Bonds", universe: ["c1"], document_kinds: [], settings: {} as ArgusProfileOverrides, setup: { ...SETUP, bonds: ["b1"] },
  schema_ref: { schema_id: "gb__s", version: 1 }, source_schema_ref: { schema_id: PRESET, version: 1 }, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1, ...over });
const bond = (over: Partial<Bond> = {}): Bond => ({ security_id: "b1", name: "Wind 2031", isin: "XS1", currency: "EUR", company_id: "c1", issuer: "Wind AG", held_eur: 25_000_000,
  portfolios: [{ id: "P1", name: "Euro Credit", held_eur: 10_000_000 }, { id: "P2", name: "Green Income", held_eur: 15_000_000 }],
  last_report: { title: "report-2025.pdf", published_at: "2026-03-31" }, fiscal_year: 2025, report_due: "2026-09-30", report_in: true, report_overdue: false, ...over });
const OVERDUE = bond({ report_in: false, report_overdue: true, last_report: null });
const cell = (field: string, value: Cell["value"], unit: string | null = "EUR million", over: Partial<Cell> = {}): Cell =>
  ({ company_id: "c1", field_id: `own_${field}`, year: 2025, value, unit, status: "approved", run_id: "r1", item_key: `c1:${field}`, schema_version: 1, ...over });
const FIELDS = [["gb_issue_size", "Issue size"], ["gb_allocated_amount", "Allocated amount"], ["gb_use_renewable_energy", "Used for renewable energy"], ["gb_use_green_buildings", "Used for green buildings"], ["gb_avoided_co2", "Avoided CO₂ per year"]]
  .map(([id, name]) => ({ field_id: `own_${id}`, source_field_id: id, name, unit: null, data_type: "currency" }));
const matrix = (cells: Cell[], fields = FIELDS) => ({ years: [2025], default_year: 2025, companies: [{ company_id: "c1", name: "Wind AG", sector: null }], fields, cells });
const SPLIT = [cell("gb_allocated_amount", 100), cell("gb_use_renewable_energy", 60), cell("gb_use_green_buildings", 40)];

interface World { current: Project; bonds: Bond[]; matrix: object; covered: number; overview: object[]; role: string; calls: { method: string; path: string; body: any }[] }

function open(page: string, over: Partial<World> = {}): World {
  const w: World = { current: project(), bonds: [bond()], matrix: matrix(SPLIT), covered: 1, overview: [{ schema_id: PRESET, latest_released_version: 1 }], role: "analyst", calls: [], ...over };
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const path = new URL(req ? req.url : String(input), "http://x").pathname;
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    const text = method === "GET" ? "" : req ? await req.clone().text() : String(init?.body ?? "");
    w.calls.push({ method, path, body: text.startsWith("{") ? JSON.parse(text) : text });
    if (path === "/api/me") return json({ user_id: "u1", role: w.role, name: "Alice" });
    if (path === "/api/argus/projects") return json({ projects: [{ project_id: "green-bonds", name: "Green Bonds", runs: 0, open_review: 0, companies: 1, covered: w.covered, rev: 1 }] });
    if (path === P) return json(w.current);
    if (path === "/api/argus/green-bonds/portfolios") return json({ portfolios: [] });
    if (path === `${P}/setup` && method === "PUT") { w.current = { ...w.current, setup: { ...w.current.setup, ...w.calls.at(-1)!.body } }; return json(w.current); }
    if (path === `${P}/bonds`) return json({ bonds: w.bonds });
    if (path === `${P}/bonds/on-offer`) return json({ bonds: [bond(), bond({ security_id: "b2", name: "City 2029", company_id: null, issuer: null, portfolios: [{ id: "P1", name: "Euro Credit", held_eur: 1 }] })] });
    if (path === `${P}/bonds/b1/accepted`) { w.bonds = [bond({ report_in: false, last_report: null })]; w.current = project({ setup: { ...w.current.setup, reports_accepted: { b1: 2025 } } }); return json(w.current); }
    if (path === `${P}/documents`) { w.bonds = [bond({ last_report: { title: "new.pdf", published_at: null } })]; return json({ doc_id: "d", company_id: "c1", doc_type: "annual_report", title: "new.pdf" }, 201); }
    if (path === `${P}/matrix`) return json(w.matrix);
    if (path === `${P}/results`) return json({ year: 2025, sectors: [], fields: [{ field_id: "x", name: "Any field", unit: null }], rows: [{ company_id: "c1", name: "Wind AG", values: {} }] });
    if (path === "/api/runs") return json({ runs: [] });
    if (path === "/api/extraction/schemas/overview") return json(w.overview);
    if (path === `/api/extraction/presets/${PRESET}/install`) return json({ schema_id: PRESET, version: 1 });
    if (path === "/api/extraction/schemas/gb__s") return json({ schema_id: "gb__s", name: "Green", description: "", version: 1, release_flag: true, created_at: "", fields: [] });
    if (path === "/api/extraction/schemas") return json([]);
    if (path === "/api/argus/profiles") return json({ profiles: [] });
    if (path.startsWith("/api/review/runs/r1/items/")) return json({ detail: "gone" }, 404);
    return json({});
  }));
  const [address, search = ""] = page.split("?");
  render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusProject params={["green-bonds", ...address.split("/").filter(Boolean)]} search={search && `?${search}`} /></PanelHost></QueryClientProvider>);
  return w;
}
const sent = (w: World, method: string, path: string) => w.calls.filter((c) => c.method === method && c.path === path).map((c) => c.body);
const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;

afterEach(() => {
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("figures", () => {
  it.each([[100, "EUR million", 1e8], [2, "€bn", 2e9], [5, "EURm", 5e6], [7, "EUR", 7], [1, "million EUR", 1e6], [3, "Mio. EUR", 3e6]])("%s %s is an amount", (value, unit, amount) => {
    expect(money(cell("x", value, unit))).toEqual({ currency: "EUR", amount });
  });
  it.each([[1, null], [1, "MW"], [1, "$ million"], [1, "EUR per share"], ["1", "EUR"]])("%s %s is none", (value, unit) => {
    expect(money(cell("x", value, unit))).toBeNull();
  });
  it.each([[5, "tCO2e", 5], [2, "kt CO₂e", 2000], [3, "Mt CO2", 3e6], [4, "metric tons of CO2 equivalent", 4], [6, "t CO2e per year", 6], [1, "thousand tonnes CO2e", 1000], [1, "MT CO2e", null], [1, "MWh", null], [1, null, null]])("%s %s in tonnes", (value, unit, expected) => {
    expect(tonnes(cell("x", value, unit))).toBe(expected);
  });

  const preset = new Map(FIELDS.map((f) => [f.field_id, f.source_field_id]));
  const read = (cells: Cell[]) => reportsOf(matrix(cells) as Parameters<typeof reportsOf>[0], preset);

  it("compares amounts of one currency in different scales, and never of two currencies", () => {
    const { uses } = read([cell("gb_allocated_amount", 0.5, "EUR billion"), cell("gb_use_renewable_energy", 100), cell("gb_use_green_buildings", 100, "USD million")]).byCompany.get("c1")!;
    expect(uses.map((u) => [u.label, u.share])).toEqual([["Renewable energy", 0.2]]);
  });

  it("takes the newest year with an approved value and counts what waits for a person", () => {
    const { byCompany, open: waiting } = read([...SPLIT, cell("gb_allocated_amount", 9, "EUR million", { year: 2026, status: "needs_you" }), cell("gb_allocated_amount", 9, "EUR million", { year: 2026, status: "unreviewed" })]);
    expect(byCompany.get("c1")!.year).toBe(2025);
    expect(waiting.get("c1")).toHaveLength(1);
  });

  it.each([["one approved value beside it", "approved"], ["a report still in review", "needs_you"]] as const)("a newer year with %s does not hide the last report", (_, status) => {
    const newer = [cell("gb_issue_size", 500, "EUR million", { year: 2026 }), cell("gb_allocated_amount", status === "approved" ? null : 300, "EUR million", { year: 2026, status })];
    const shown = read([...SPLIT, ...newer]).byCompany.get("c1")!;
    expect([shown.year, shown.mainUse?.label]).toEqual([2025, "Renewable energy"]);
    expect(read(newer).byCompany.get("c1")!.year).toBe(2026);
  });

  it("states avoided CO₂ per million only for an issue size in euros", () => {
    expect(read([cell("gb_issue_size", 500), cell("gb_avoided_co2", 206, "ktCO2e")]).byCompany.get("c1")!.avoidedPerMillion).toBe(412);
    expect(read([cell("gb_issue_size", 500, "USD million"), cell("gb_avoided_co2", 206, "ktCO2e")]).byCompany.get("c1")!.avoidedPerMillion).toBeNull();
  });

  it("weights a portfolio's mean with what it holds and leaves out bonds without the figure", () => {
    const row = (id: string, eur: number | null, perMillion: number | null): Followed => ({
      bond: bond({ security_id: id, portfolios: [{ id: "P1", name: "Euro Credit", held_eur: eur }] }), open: 0, accepted: false, readUpTo: 2025,
      report: perMillion === null ? null : { year: 2025, values: {}, uses: [], mainUse: null, allocated: null, avoidedPerMillion: perMillion },
    });
    expect(byPortfolio([row("a", 10, 100), row("b", 30, 200), row("c", 60, null)])).toEqual([{ id: "P1", name: "Euro Credit", bonds: 3, held: 100, withReport: 0.4, allocated: null, avoidedPerMillion: 175 }]);
    expect(byPortfolio([row("a", 10, 100), row("b", null, 200)])[0]).toMatchObject({ held: null, withReport: null, avoidedPerMillion: 100 });
  });
});

describe("Setup", () => {
  it("AC-73, AC-74: the bonds held are on offer; a picked one is stored and can be removed", async () => {
    const w = open("setup", { current: project({ setup: SETUP, universe: [] }), bonds: [] });
    expect(await screen.findByText("ARP has no green label for bonds yet. Pick the ones to follow.")).toBeTruthy();
    fireEvent.click(await screen.findByRole("checkbox", { name: "Wind 2031" }));
    expect(screen.getByText("Issuer not in the register")).toBeTruthy();
    fireEvent.click(button("Save"));
    await waitFor(() => expect(sent(w, "PUT", `${P}/setup`)).toEqual([{ bonds: ["b1"] }]));
    fireEvent.click(await screen.findByRole("button", { name: "Remove Wind 2031" }));
    fireEvent.click(button("Save"));
    await waitFor(() => expect(sent(w, "PUT", `${P}/setup`).at(-1)).toEqual({ bonds: [] }));
  });

  it("filters the offer by portfolio", async () => {
    open("setup");
    fireEvent.change(await screen.findByLabelText("Portfolio"), { target: { value: "P2" } });
    expect(screen.queryByRole("checkbox", { name: "City 2029" })).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Wind 2031" })).toBeTruthy();
  });

  it("stores when a report is due, and only a number of months from 1 to 24", async () => {
    const w = open("setup");
    const months = await screen.findByLabelText("Months after the issuer's year end") as HTMLInputElement;
    fireEvent.change(months, { target: { value: "" } });
    expect(months.value).toBe("");
    fireEvent.change(months, { target: { value: "99" } });
    expect(button("Save").disabled).toBe(true);
    fireEvent.change(months, { target: { value: "6" } });
    fireEvent.click(button("Save"));
    await waitFor(() => expect(sent(w, "PUT", `${P}/setup`)).toEqual([{ report_due_months: 6 }]));
  });

  it("a viewer sees the picked bonds and nothing to pick", async () => {
    open("setup", { role: "viewer" });
    expect(await screen.findByText("Wind 2031")).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: "Wind 2031" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Remove Wind 2031" })).toBeNull();
  });
});

describe("Overview", () => {
  it("AC-77: a bar per bond with the share of each use", async () => {
    open("");
    const list = await screen.findByRole("region", { name: "Bonds" });
    expect(list.textContent).toContain("Renewable energy 60 %");
    expect(list.textContent).toContain("Green buildings 40 %");
    expect([...list.querySelectorAll<HTMLElement>(".gbo-bar i")].map((i) => i.style.width)).toEqual(["60%", "40%"]);
  });

  it.each([0, 1])("AC-78: without the preset's fields it says what to copy and draws no bar (companies with values: %s)", async (covered) => {
    open("", { covered, matrix: matrix([], [{ ...FIELDS[0], source_field_id: "f1" }]) });
    expect(await screen.findByText(/Copy the schema Green bond report to see the use of proceeds\./)).toBeTruthy();
    expect(document.querySelector(".gbo-bar")).toBeNull();
    expect(screen.queryByText(/is not released yet/)).toBeNull();
  });

  it("AC-102: a preset that is not released opens in a window; one not saved yet is added as a draft first", async () => {
    const none = { covered: 0, matrix: matrix([], []) };
    open("", { ...none, overview: [{ schema_id: PRESET, latest_released_version: null }] });
    expect(await screen.findByText("The schema Green bond report is not released yet.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add it as a draft" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Open this schema" }));
    expect((await screen.findByRole("link", { name: "Open in Schema Workbench" })).getAttribute("href")).toBe(`#/transition/workbench/${PRESET}`);
    cleanup();
    const w = open("", { ...none, overview: [] });
    fireEvent.click(await screen.findByRole("button", { name: "Add it as a draft" }));
    expect((await screen.findByRole("link", { name: "Open in Schema Workbench" })).getAttribute("href")).toBe(`#/transition/workbench/${PRESET}`);
    expect(sent(w, "POST", `/api/extraction/presets/${PRESET}/install`)).toHaveLength(1);
  });

  it("names overdue reports, and those still to come", async () => {
    open("", { bonds: [OVERDUE, bond({ security_id: "b3", name: "Rail 2030", report_in: false, report_due: "2027-04-30" })] });
    expect((await screen.findByRole("group", { name: "Next steps" })).textContent).toContain("Wind 2031: report missingDue since 30 Sep 2026");
    expect(screen.getByRole("group", { name: "Reports expected next" }).textContent).toContain("Rail 203030 Apr 2027");
  });
});

describe("Results", () => {
  it("AC-77: allocated amount and main use of a bond", async () => {
    open("results", { matrix: matrix([...SPLIT, cell("gb_issue_size", 200)]) });
    const row = (await screen.findByRole("link", { name: "Wind 2031" })).closest("tr")!;
    expect(within(row).getAllByRole("cell").map((c) => c.textContent)).toEqual(["Wind 2031Wind AG", "EUR 25.00 million", "2025", "100 EUR million50 % of issue size", "Renewable energy", "–", "Approved"]);
  });

  it("reads the fields from an add-on too", async () => {
    const addon = { addon_id: "a1", label: "Allocation", schema_ref: { schema_id: "gb__a", version: 1 }, source_schema_ref: { schema_id: PRESET, version: 1 } };
    open("results", { current: project({ addons: [addon] }) });
    expect(await screen.findByText("Renewable energy")).toBeTruthy();
  });

  it.each([
    ["values nobody approved", {}, SPLIT.map((c) => ({ ...c, status: "unreviewed" as const })), "No approved value"],
    ["a new report no run has read", { fiscal_year: 2026 }, SPLIT, "New report not read yet"],
    ["a report no run has read", {}, [], "Report not read yet"],
  ])("says so for %s", async (_, over, cells, status) => {
    open("results", { bonds: [bond(over)], matrix: matrix(cells) });
    expect((await screen.findByRole("link", { name: "Wind 2031" })).closest("tr")!.textContent).toMatch(new RegExp(`${status}$`));
  });

  it("by portfolio, a mean of 0 t draws no bar", async () => {
    open("results?view=portfolio", { matrix: matrix([cell("gb_issue_size", 500), cell("gb_avoided_co2", 0, "tCO2e")]) });
    await screen.findByRole("rowheader", { name: "Green Income" });
    expect([...document.querySelectorAll<HTMLElement>(".aprj-bar i")].map((i) => i.style.width)).toEqual(["0%", "0%"]);
  });

  it("a value that waits for a person leads to Review", async () => {
    open("results", { matrix: matrix([cell("gb_allocated_amount", 100, "EUR million", { status: "needs_you" })]) });
    expect((await screen.findByRole("link", { name: "Needs you: 1" })).getAttribute("href")).toBe("#/argus/projects/green-bonds/review");
  });

  it("by portfolio, and every value of the project's schema", async () => {
    open("results?view=portfolio", { matrix: matrix([cell("gb_issue_size", 500), cell("gb_avoided_co2", 50_000, "tCO2e")]) });
    const row = (await screen.findByRole("rowheader", { name: "Green Income" })).closest("tr")!;
    expect(row.textContent).toContain("EUR 15.00 million");
    expect(row.textContent).toContain("100 t");
    fireEvent.click(button("All values"));
    expect(window.location.hash).toBe("#/argus/projects/green-bonds/results?view=all");
    cleanup();
    open("results?view=all");
    expect(await screen.findByRole("columnheader", { name: "Any field" })).toBeTruthy();
  });

  it("without a picked bond leads to Setup", async () => {
    open("results", { bonds: [] });
    expect(await screen.findByRole("link", { name: "Open Setup" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Hand over dataset" })).toBeNull();
  });
});

describe("a bond's page", () => {
  it("shows the uses, the values with their source, and that the report covers all bonds of the issuer", async () => {
    open("results?bond=b1", { bonds: [bond(), bond({ security_id: "b4", name: "Wind 2033" })] });
    expect(await screen.findByText("The report covers all bonds of Wind AG.")).toBeTruthy();
    expect(screen.getByText("report-2025.pdf, 31 Mar 2026")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Source of Allocated amount" }));
    expect((await screen.findByRole("complementary", { name: "Context" })).textContent).toContain("Allocated amountWind AG, 2025");
    expect(document.body.textContent).not.toMatch(/coupon|maturity|nominal/i);
  });

  it("AC-101: an uploaded report becomes the last one", async () => {
    const w = open("results?bond=b1", { bonds: [OVERDUE] });
    fireEvent.change(await screen.findByLabelText("Upload the report"), { target: { files: [new File(["%PDF"], "new.pdf")] } });
    expect(await screen.findByText("new.pdf")).toBeTruthy();
    expect(sent(w, "POST", `${P}/documents`)).toHaveLength(1);
    expect(screen.queryByText("Report missing")).toBeNull();
    expect(screen.getByText("The report is in ARP. A run reads it.")).toBeTruthy();
  });

  it.each([[["sustainability_report"], ["Sustainability report"]], [["10-K"], ["Annual report"]], [["DEF-14A"], []]] as const)("offers to upload only what the runs read: %s", async (kinds, offered) => {
    open("results?bond=b1", { bonds: [OVERDUE], current: project({ document_kinds: [...kinds] }) });
    await screen.findByText("Ask the issuer");
    expect(screen.queryAllByRole("option").map((o) => o.textContent)).toEqual(offered);
  });

  it("AC-101: a year accepted without a report is not missing any more", async () => {
    const w = open("results?bond=b1", { bonds: [OVERDUE] });
    fireEvent.click(await screen.findByRole("button", { name: "Accept for this year" }));
    expect(await screen.findByText("Accepted without a report for 2025")).toBeTruthy();
    expect(sent(w, "PUT", `${P}/bonds/b1/accepted`)).toEqual([{ fiscal_year: 2025 }]);
    expect(screen.queryByText("Report missing")).toBeNull();
  });

  it("a bond the project does not follow", async () => {
    open("results?bond=zz");
    expect(await screen.findByText("The project does not follow this bond.")).toBeTruthy();
  });
});
