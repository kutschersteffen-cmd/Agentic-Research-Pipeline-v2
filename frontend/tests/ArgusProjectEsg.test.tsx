// The ESG pages of an Argus project (spec argus-project-screens, slice 3): Overview, Results against the prior year and the sector, one company, Setup.
import { useEffect, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { changeOf, median, sectorGroups, valueText, yearsOf, type Cell } from "../src/features/argus/projects/compare";
import { ArgusProject } from "../src/pages/ArgusProject";
import type { ArgusProfileOverrides, Project, ProjectMatrix } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const cell = (company_id: string, field_id: string, year: number, value: Cell["value"], over: Partial<Cell> = {}): Cell =>
  ({ company_id, field_id, year, value, unit: "EUR", status: "approved", schema_version: 1, run_id: "r1", item_key: `${company_id}/${field_id}/${year}`, ...over }) as Cell;
const matrix = (over: Partial<ProjectMatrix> = {}): ProjectMatrix => ({
  years: [2025, 2024], default_year: 2025,
  companies: [{ company_id: "c1", name: "Acme", sector: "Energy" }, { company_id: "c2", name: "Beta", sector: null }],
  fields: [{ field_id: "f", name: "Capex", unit: "EUR" }, { field_id: "p", name: "Share", unit: "%" }, { field_id: "g", name: "Coal plant", unit: null }],
  units: { EUR: { base: "EUR", factor: 1 }, "EUR million": { base: "EUR", factor: 1e6 }, "€ million": { base: "EUR", factor: 1e6 }, "€ bn": { base: "EUR", factor: 1e9 }, USD: { base: "USD", factor: 1 }, "%": { base: "%", factor: 1 }, percent: { base: "%", factor: 1 } },
  cells: [cell("c1", "f", 2025, 110), cell("c1", "f", 2024, 100), cell("c1", "p", 2025, 12, { unit: "%" }), cell("c1", "p", 2024, 10, { unit: "%" }),
    cell("c2", "f", 2025, 90, { status: "needs_you" }), cell("c2", "g", 2025, null, { status: "not_disclosed" })],
  ...over,
}) as ProjectMatrix;
const project = (id: string): Project => ({ project_id: id, name: id === "esg" ? "ESG" : "Water", universe: ["c1", "c2"], document_kinds: [], settings: {} as ArgusProfileOverrides, setup: SETUP,
  schema_ref: { schema_id: "s", version: 1 }, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1 });

interface World { id: string; matrix: ProjectMatrix | null; openReview: number; fresh: number; datasets: unknown[]; role: string; put: unknown[]; addons: Project["addons"]; asked: string[] }

/** The page as the router shows it: the address decides, and a click that writes it re-renders the page. */
function Routed({ id }: { id: string }) {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const onChange = () => setHash(window.location.hash);
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  const [path, search = ""] = hash.split("?");
  return <ArgusProject params={[id, ...path.split("/").slice(4)]} search={search && `?${search}`} />;
}

function open(page = "", over: Partial<World> = {}): World {
  const w: World = { id: "esg", matrix: matrix(), openReview: 1, fresh: 0, datasets: [], role: "analyst", put: [], addons: [], asked: [], ...over };
  const P = `/api/argus/projects/${w.id}`;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const { pathname: path, searchParams } = new URL(req ? req.url : String(input), "http://x");
    if ((req?.method ?? init?.method) === "PUT") { w.put.push(JSON.parse(req ? await req.clone().text() : String(init!.body))); return json(project(w.id)); }
    if (path === "/api/me") return json({ user_id: "u1", role: w.role, name: "Alice" });
    if (path === "/api/argus/projects") return json({ projects: [{ project_id: w.id, name: "ESG", runs: 1, open_review: w.openReview, companies: 2, covered: 1, rev: 1 }] });
    if (path === P) return json({ ...project(w.id), addons: w.addons });
    if (path === `${P}/matrix`) w.asked.push(searchParams.get("addon") ? `?addon=${searchParams.get("addon")}` : "");
    if (path === `${P}/matrix`) return w.matrix ? json(w.matrix) : json({ detail: "Database is away" }, 500);
    if (path === `${P}/datasets`) return json({ datasets: w.datasets });
    if (path === `${P}/run-plan`) {
      const scope = (n: number) => ({ companies: Array.from({ length: n }, (_, i) => ({ company_id: `n${i}`, name: `n${i}` })), documents: n, expected_cost_usd: null });
      return json({ blocked: [], schema_ref: null, cost_limit_usd: 25, cost_per_company_usd: null, scopes: { new: scope(w.fresh), all: scope(2), failed: scope(0) } });
    }
    if (path === `${P}/results`) return json({ year: 2025, sectors: [], fields: matrix().fields, rows: [{ company_id: "c1", name: "Acme", values: { f: { value: 110, unit: "EUR", status: "approved", needs_review: false, schema_version: 1 }, g: { value: "eu_taxonomy", unit: "EUR", status: "approved", needs_review: false, schema_version: 1 } } }] });
    if (path === "/api/runs") return json({ runs: [] });
    if (path === "/api/argus/flows") return json({ flows: [] });
    if (path === "/api/argus/profiles") return json({ profiles: [] });
    if (path.endsWith("/context")) return json({ value: null, evidence: [{ doc_id: "d1", quote: "Capex was 110", page: 7, char_start: 0, title: "Annual report 2025", source_filename: null, company_id: null, doc_type: "annual_report" }] });
    if (path.startsWith("/api/extraction/schemas/")) return json({ schema_id: "s", name: "ESG", description: "", version: 1, release_flag: true, created_at: "", fields: [] });
    return json([]);
  }));
  window.location.hash = `#/argus/projects/${w.id}${page && `/${page}`}`;
  render(<QueryClientProvider client={createQueryClient()}><PanelHost><Routed id={w.id} /></PanelHost></QueryClientProvider>);
  return w;
}
const row = async (name: string) => (await screen.findByRole("rowheader", { name })).closest("tr")!;
const texts = (tr: HTMLElement) => within(tr).getAllByRole("cell").map((td) => td.textContent);
const panel = () => screen.findByRole("tabpanel", { name: "Value" });

afterEach(() => {
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("the ESG overview", () => {
  it("AC-48: fields decided of all, a bar per company, then a bar per indicator", async () => {
    open("", { matrix: matrix({ years: [2025], cells: [cell("c1", "f", 2025, 1), cell("c1", "p", 2025, 2), cell("c1", "g", 2025, null, { status: "not_disclosed" }), cell("c2", "f", 2025, 3, { status: "needs_you" })] }) });
    expect((await screen.findByLabelText("Key figures")).textContent).toContain("Companies read2 of 2Fields decided3 of 6Fields needing you1");
    await waitFor(() => expect(screen.getByLabelText("Key figures").textContent).toMatch(/None$/));
    const bars = () => screen.getAllByRole("img").map((b) => `${b.closest("li")!.querySelector("a")!.textContent}: ${b.getAttribute("aria-label")}`);
    expect(bars()).toEqual(["Beta: Approved 0, Not disclosed 0, Needs you 1, Not reviewed 0", "Acme: Approved 2, Not disclosed 1, Needs you 0, Not reviewed 0"]);
    fireEvent.click(screen.getByRole("button", { name: "By indicator" }));
    expect(bars().map((b) => b.split(":")[0])).toEqual(["Capex", "Share", "Coal plant"]);
    expect(screen.getByRole("link", { name: "Capex" }).getAttribute("href")).toBe("#/argus/projects/esg/results?field=f");
  });

  it("names the next steps: open values, new reports, the hand-over", async () => {
    open("", { openReview: 2, fresh: 1, datasets: [{ version: 3, created_at: "2026-12-20T10:00:00Z" }] });
    expect(await screen.findByText("Review 2 values")).toBeTruthy();
    expect(await screen.findByText("1 company has a new report")).toBeTruthy();
    expect(screen.getByText("Possible now for the 3 decided fields of 2025")).toBeTruthy();
    await waitFor(() => expect(screen.getByLabelText("Key figures").textContent).toContain("Version 3"));
    fireEvent.change(screen.getByLabelText("Year"), { target: { value: "2024" } });
    expect(screen.getByText("Possible now for the 2 decided fields of 2024")).toBeTruthy();
  });

  it("offers a viewer no hand-over, and says when there is nothing to do", async () => {
    open("", { role: "viewer", openReview: 0 });
    await screen.findByText("You can view this project.");
    expect(await screen.findByText("Nothing to do")).toBeTruthy();
    expect(screen.queryByText("Hand over the dataset")).toBeNull();
  });

  it("says when the values could not be loaded", async () => {
    open("", { matrix: null });
    expect((await screen.findByRole("alert", undefined, { timeout: 5000 })).textContent).toContain("The values could not be loaded");
  });
});

describe("Results, Prior year", () => {
  it("AC-49: both years and the change; an open value is amber and does not count", async () => {
    open("results");
    expect(texts(await row("Acme"))).toEqual(["110 EUR", "100 EUR", "+10.0 %", "", "Approved"]);
    const beta = await row("Beta");
    expect(texts(beta)).toEqual(["90 EUR", "–", "–", "", "Needs you"]);
    expect(within(beta).getByRole("button").closest("td")!.getAttribute("data-needs-review")).toBe("true");
    expect(screen.getByText("1 of 2 companies have approved values for 2025 and 2024")).toBeTruthy();
  });

  it("one company's early report or a target does not move everyone to its year; the year can be chosen", async () => {
    const m = matrix();
    open("results", { matrix: matrix({ years: [2030, 2026, 2025, 2024], cells: [...m.cells, cell("c2", "f", 2026, 95), cell("c2", "f", 2030, 50)] }) });
    expect(texts(await row("Acme"))[2]).toBe("+10.0 %");
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent).slice(1, 3)).toEqual(["2025", "2024"]);
    fireEvent.change(screen.getByLabelText("Year"), { target: { value: "2026" } });
    expect(await screen.findByText("0 of 2 companies have approved values for 2026 and 2025")).toBeTruthy();
    expect(texts(await row("Beta"))[0]).toBe("95 EUR");
  });

  it("another indicator empties the right panel", async () => {
    open("results");
    fireEvent.click(within(await row("Acme")).getAllByRole("button")[0]);
    await panel();
    fireEvent.change(screen.getByLabelText("Indicator"), { target: { value: "p" } });
    await waitFor(() => expect(screen.queryByRole("tabpanel", { name: "Value" })).toBeNull());
  });

  it("AC-92: a change of percentages is in points", async () => {
    open("results");
    fireEvent.change(await screen.findByLabelText("Indicator"), { target: { value: "p" } });
    await waitFor(async () => expect(texts(await row("Acme"))[2]).toBe("+2.0 points"));
    expect(window.location.hash).toBe("#/argus/projects/esg/results?field=p");
  });

  it("a click shows the value, its change and its source in the right panel, and where to decide an open one", async () => {
    open("results");
    fireEvent.click(within(await row("Acme")).getAllByRole("button")[0]);
    const shown = await panel();
    expect(shown.textContent).toContain("Change+10.0 %");
    expect(shown.textContent).toContain("Sector medianNeeds 3 companies with an approved value");
    expect(await within(shown).findByText(/Annual report 2025/)).toBeTruthy();
    expect(within(shown).queryByRole("link", { name: "Decide it in Review" })).toBeNull();
    fireEvent.click(within(await row("Beta")).getByRole("button"));
    expect(await screen.findByRole("link", { name: "Decide it in Review" })).toBeTruthy();
  });

  it("before the first value it says so; without companies it leads to Setup", async () => {
    open("results", { matrix: matrix({ years: [], default_year: null, cells: [] }) });
    expect(await screen.findByText("No values yet. They appear once a run has read them and a person has decided the open ones.")).toBeTruthy();
    cleanup();
    open("results", { matrix: matrix({ years: [], default_year: null, cells: [], companies: [] }) });
    expect(await screen.findByText(/This project has no companies yet\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open Setup" })).toBeTruthy();
  });

  it("says when the values could not be loaded", async () => {
    open("results", { matrix: null });
    expect((await screen.findByRole("alert", undefined, { timeout: 5000 })).textContent).toContain("The results could not be loaded");
  });
});

describe("Results, Sector", () => {
  const S = [["s1", 10], ["s2", 20], ["s3", 60], ["s4", 90], ["s5", 70]] as const;
  const sectors = matrix({
    companies: [...S.map(([id]) => ({ company_id: id, name: id, sector: "S" })), { company_id: "t1", name: "t1", sector: "T" }, { company_id: "t2", name: "t2", sector: "T" }, { company_id: "n1", name: "n1", sector: null }],
    cells: [...S.map(([id, v]) => cell(id, "f", 2025, v, id === "s4" ? { status: "needs_you" } : id === "s5" ? { unit: "USD" } : {})), cell("t1", "f", 2025, 1), cell("t2", "f", 2025, 2), cell("s1", "f", 2024, 5)],
  } as Partial<ProjectMatrix>);

  it("AC-51: the median of what counts; too few companies have none; companies without a sector come last", async () => {
    open("results?view=sector", { matrix: sectors });
    await screen.findByRole("rowheader", { name: /^S / });
    const heads = screen.getAllByRole("rowheader").map((h) => h.textContent).filter((t) => / /.test(t!));
    expect(heads).toEqual(["S median 20 EUR, 3 of 5 companies count", "T Needs 3 companies with an approved value", "No sector Needs 3 companies with an approved value"]);
    expect(texts(await row("s3")).slice(1, 3)).toEqual(["60 EUR", "+200.0 %"]);
    expect(texts(await row("s4")).slice(1, 3)).toEqual(["90 EUR", "–"]);
    expect(texts(await row("s5")).slice(1, 3)).toEqual(["70 USD", "–"]);
    fireEvent.click(within(await row("s3")).getByRole("button"));
    expect((await panel()).textContent).toContain("Sector median20 EUR");
  });

  it("another year and an indicator without a value", async () => {
    open("results?view=sector", { matrix: sectors });
    fireEvent.change(await screen.findByLabelText("Year"), { target: { value: "2024" } });
    await waitFor(async () => expect(texts(await row("s1"))[1]).toBe("5 EUR"));
    fireEvent.change(screen.getByLabelText("Indicator"), { target: { value: "g" } });
    expect(await screen.findByText("No company has a value for this indicator yet.")).toBeTruthy();
  });
});

describe("Results, All values and one company", () => {
  it("AC-52: the view is in the address, so a reload keeps it; a click shows the value and its source", async () => {
    open("results");
    fireEvent.click(await screen.findByRole("button", { name: "All values" }));
    const table = await screen.findByRole("region", { name: "Results" });
    expect(window.location.hash).toBe("#/argus/projects/esg/results?view=all");
    expect(within(table).getByRole("button", { name: "eu taxonomy" })).toBeTruthy(); // a choice has no unit
    fireEvent.click(within(table).getByRole("button", { name: "110" }));
    const shown = await panel();
    expect(shown.textContent).toContain("StatusApproved");
    expect(await within(shown).findByText(/Annual report 2025/)).toBeTruthy();
    cleanup();
    open("results?view=all");
    expect(await screen.findByRole("region", { name: "Results" })).toBeTruthy();
  });

  it("while the first value loads the panel says so; an error stands above the table, and the next click loads again", async () => {
    const w = open("results?view=all", { matrix: null });
    const table = await screen.findByRole("region", { name: "Results" });
    fireEvent.click(within(table).getByRole("button", { name: "110" }));
    expect(within(await panel()).getByRole("status").textContent).toBe("Loading…");
    expect((await screen.findByRole("alert", undefined, { timeout: 5000 })).textContent).toContain("The value could not be loaded");
    expect(screen.queryByRole("tabpanel", { name: "Value" })).toBeNull();
    w.matrix = matrix();
    fireEvent.click(within(table).getByRole("button", { name: "110" }));
    await waitFor(async () => expect((await panel()).textContent).toContain("StatusApproved"));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("AC-53: a company's page lists every field with its newest and prior year; All companies leads back", async () => {
    open("results");
    fireEvent.click(await screen.findByRole("link", { name: "Acme" }));
    window.location.hash = "#/argus/projects/esg/results/c1"; // jsdom does not follow the link by itself
    expect(texts(await row("Capex"))).toEqual(["2025", "110 EUR", "100 EUR", "+10.0 %", "–", "Approved"]);
    expect(texts(await row("Coal plant"))).toEqual(["–", "–", "–", "–", "–", "Not read"]);
    fireEvent.click(within(await row("Share")).getByRole("button"));
    expect((await panel()).textContent).toContain("Change+2.0 points");
    expect(screen.getByRole("link", { name: "← All companies" }).getAttribute("href")).toBe("#/argus/projects/esg/results");
  });

  it("a company's page shows a target only where nothing is reported", async () => {
    const m = matrix();
    open("results/c1", { matrix: matrix({ years: [2050, 2025, 2024], cells: [...m.cells, cell("c1", "f", 2050, 1), cell("c1", "g", 2050, 7, { unit: null })] }) });
    expect(texts(await row("Capex"))[0]).toBe("2025");
    expect(texts(await row("Coal plant"))[0]).toBe("2050");
  });

  it("from an add-on's table a company opens with the add-on's indicators", async () => {
    const w = open("results/c1?addon=a1", { addons: [{ addon_id: "a1", label: "Water", schema_ref: { schema_id: "w", version: 1 }, source_schema_ref: { schema_id: "w0", version: 1 } }] });
    await row("Capex");
    expect(w.asked).toEqual(["?addon=a1"]);
    expect(screen.getByRole("link", { name: "← All companies" }).getAttribute("href")).toBe("#/argus/projects/esg/results?addon=a1");
  });

  it("an unknown company leads back to all", async () => {
    open("results/gone");
    expect(await screen.findByText(/This company is not in the project/)).toBeTruthy();
  });

  it("a project a person added has all values and the company page, without a switch", async () => {
    open("results", { id: "water" });
    const table = await screen.findByRole("region", { name: "Results" });
    expect(within(table).getByRole("link", { name: "Acme" }).getAttribute("href")).toBe("#/argus/projects/water/results/c1");
    expect(screen.queryByRole("group", { name: "View" })).toBeNull();
  });
});

describe("Setup", () => {
  it("the number of prior years is chosen and saved", async () => {
    const w = open("setup");
    fireEvent.change(await screen.findByLabelText("Prior years"), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(w.put).toEqual([{ prior_years: 4 }]));
  });
});

describe("comparing", () => {
  const eur = (value: Cell["value"], over: Partial<Cell> = {}) => cell("c", "f", 2025, value, over);
  it("AC-50: no change with an open value, another unit, or a base that is not above 0", () => {
    expect(changeOf(matrix(), eur(110), eur(100, { status: "needs_you" }))).toBeNull();
    expect(changeOf(matrix(), eur(110), eur(100, { unit: "USD" }))).toBeNull();
    expect(changeOf(matrix(), eur(110), eur(0))).toBeNull();
    expect(changeOf(matrix(), eur(110), eur(-5))).toBeNull();
    expect(changeOf(matrix(), eur(110), undefined)).toBeNull();
    expect(changeOf(matrix(), eur("yes"), eur("no"))).toBeNull();
  });
  it("a calculated value counts; a fall has a minus, no change has no sign", () => {
    expect(changeOf(matrix(), eur(90, { status: "calculated" }), eur(100))?.text).toBe("−10.0 %");
    expect(changeOf(matrix(), eur(100), eur(100))?.text).toBe("0.0 %");
    expect(changeOf(matrix(), eur(30000), eur(1))?.text).toBe("+2,999,900.0 %");
  });
  it("units that mean the same compare; a unit nobody knows equals only itself", () => {
    expect(changeOf(matrix(), eur(1.1, { unit: "€ bn" }), eur(1000, { unit: "EUR million" }))?.text).toBe("+10.0 %");
    expect(changeOf(matrix(), eur(12, { unit: "%" }), eur(10, { unit: "percent" }))?.text).toBe("+2.0 points");
    expect(changeOf(matrix(), eur(12, { unit: "$ million" }), eur(10, { unit: "$ million" }))?.text).toBe("+20.0 %");
    expect(changeOf(matrix(), eur(12, { unit: "$ million" }), eur(10, { unit: "USD" }))).toBeNull();
  });
  it("a sector's median counts units that mean the same, in the one most values have", () => {
    const values = [["a", 900, "€ million"], ["b", 1.2, "€ bn"], ["c", 1000, "€ million"], ["d", 5, "USD"]] as const;
    const m = matrix({ companies: values.map(([id]) => ({ company_id: id, name: id, sector: "S" })), cells: values.map(([id, v, unit]) => cell(id, "f", 2025, v, { unit })) });
    const [group] = sectorGroups(m, m.fields[0], 2025);
    expect([group.unit, group.median, group.counted]).toEqual(["€ million", 1000, 3]);
    expect(group.rows.map((r) => r.number)).toEqual([900, 1200, 1000, null]);
    expect(group.rows.map((r) => r.against?.text)).toEqual(["−10.0 %", "+20.0 %", "0.0 %", undefined]);
  });
  it("a median is readable: in the unit of the middle value, not the most used one", () => {
    const values = [[3, "€ bn"], [4, "€ bn"], [5, "€ bn"], [3, "EUR million"], [3, "EUR million"], [2, "€ million"], [2, "€ million"], [1, "EUR"]] as const;
    const m = matrix({ companies: values.map((_, i) => ({ company_id: `x${i}`, name: `x${i}`, sector: "S" })), cells: values.map(([v, unit], i) => cell(`x${i}`, "f", 2025, v, { unit })) });
    const [group] = sectorGroups(m, m.fields[0], 2025);
    expect([group.median, group.unit]).toEqual([3, "EUR million"]);
  });
  it("a value whose unit leaves out the report's scale is not compared", () => {
    const values = [["a", 900, "€ million"], ["b", 1000, "€ million"], ["c", 1100, "€ million"], ["d", 1.2, "EUR"]] as const;
    const m = matrix({ companies: values.map(([id]) => ({ company_id: id, name: id, sector: "S" })), cells: values.map(([id, v, unit]) => cell(id, "f", 2025, v, { unit, hidden_scale: id === "d" })) });
    const [group] = sectorGroups(m, m.fields[0], 2025);
    expect([group.median, group.counted, group.rows[3].number, group.rows[3].against]).toEqual([1000, 3, null, null]);
    expect(changeOf(m, eur(5, { hidden_scale: true }), eur(4))).toBeNull();
    expect(changeOf(m, eur(5), eur(4, { hidden_scale: true }))).toBeNull();
  });
  it("median of an odd and an even count, by size and not by text", () => {
    expect(median([100, 9, 20])).toBe(20);
    expect(median([100, 9, 20, 30])).toBe(25);
  });
  it("words for what is not a number", () => {
    expect([undefined, eur(null, { status: "needs_you" }), eur(null), eur(true), eur(false), eur(5, { status: "not_disclosed" })].map(valueText)).toEqual(["–", "open", "open", "Yes", "No", "not disclosed"]);
  });
  it("only the years that hold the field, newest first", () => {
    expect(yearsOf(matrix(), "g")).toEqual([2025]);
    expect(yearsOf(matrix(), "f")).toEqual([2025, 2024]);
  });
});
