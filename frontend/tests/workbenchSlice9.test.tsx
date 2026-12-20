// Design Studio and Data Hub in the workbench (spec research-workbench, slice 9): the list pane groups, the dense overview with no
// frames, and a schema field's details in the context panel (AC-66, AC-67).
import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppEntry } from "../src/App";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const field = { field_id: "capex", name: "Capex", description: "", data_type: "number", extraction_instructions: "Read the capex table", required: false, source_doc_types: [], seed_keywords: [], version: 1, status: "draft" };

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === "(min-width: 1101px)" || q === "(min-width: 1280px)", media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (url.pathname === "/api/waiting") return json({ total: 0, review: 0, decisions: 0, ballots: 0 });
    if (url.pathname === "/api/runs") return json({ runs: [] });
    if (url.pathname === "/api/review/items") return json({ items: [] });
    if (url.pathname === "/api/stewardship/drafts") return json({ drafts: [] });
    if (url.pathname === "/api/feeds") return json({ feeds: [] });
    if (url.pathname === "/api/extraction/schema-drafts") return json({ drafts: [] });
    if (url.pathname === "/api/design-studio/frameworks") return json({ frameworks: [{ framework_id: "fw1", name: "Climate transition", version: 2, status: "live", sectors: ["Utilities", "Steel"], standards: [], schema_id: null }] });
    if (url.pathname === "/api/design-studio/screen-rules") return json({ rules: [{ rule_id: "s1", name: "Coal above 5 %", metric_id: "coal", comparator: "gt", threshold: 5, status: "draft" }] });
    if (url.pathname === "/api/portfolio/monitoring/rules") return json([{ rule_id: "a1", name: "WACI breach", rule_type: "field_threshold", field_id: "waci", comparator: "gt", threshold_value: 100, enabled: true }]);
    if (url.pathname === "/api/semantic/metrics") return json([]);
    if (url.pathname === "/api/ratings") return json([{ id: "r1", name: "House climate rating", version: 4, status: "ratified", versions: [{}, {}] }]);
    if (url.pathname === "/api/taxonomies") return json({ taxonomies: [{ taxonomy_id: "t1", name: "Grid storage", version: 3, status: "ratified", theme: { activities: [{}, {}] } }] });
    if (url.pathname === "/api/security-master") return json({ issuers: 12400, identifiers: { ISIN: 48210, CUSIP: 0, SEDOL: 0, FIGI: 0, LEI: 900, CIK: 0, PERMID: 0 }, last_load: { status: "ok", detail: "", at: "2026-12-14", content_hash: "x" } });
    if (url.pathname === "/api/issues") return json({ issues: [{ source: "security_master", severity: "warn", title: "Duplicate ISIN for 2 issuers", detail: "", subject: "Security master", ref: "isin-1" }] });
    if (url.pathname === "/api/outputs") return json({ outputs: [{ kind: "universe", id: "u1", name: "Coverage universe", version: null, as_of: null, status: "saved", by: null, used_by: [] }] });
    if (url.pathname === "/api/extraction/schemas/overview") return json([{ schema_id: "sch_a", name: "Alpha", workspace: "Argus", latest_version: 1, latest_released_version: null, state: "draft", field_count: 1, read_only: false }]);
    if (url.pathname === "/api/extraction/schemas/sch_a") return json({ schema_id: "sch_a", name: "Alpha", description: "", created_at: "2026-12-01", version: 1, release_flag: false, fields: [field] });
    return json({});
  }));
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u1", name: "Alice", role: "analyst" });
  vi.spyOn(api, "listTurnThreads").mockResolvedValue([]);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const mount = (path: string) => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[path]}><AppEntry /></MemoryRouter></QueryClientProvider>);
const main = () => document.querySelector<HTMLElement>("main#main")!;
const panel = () => screen.getByRole("complementary", { name: "Context" });

describe("the workspace Left Panel navigation (AC-66)", () => {
  it.each([
    ["/transitionIntel", "Design Studio", ["Reference Library", "Frameworks", "Schemas & Indicators", "Plans & Barriers", "Rules & Scoring"]],
    ["/dataHub", "Data Hub", ["Library & Search", "Security Master", "Feeds & Issues"]],
  ])("%s holds its consolidated workbench links in the dedicated Left Panel with no redundant Overview link", async (path, name, links) => {
    mount(path);
    expect(await screen.findByRole("heading", { level: 1, name })).toBeTruthy();
    const pane = screen.getByRole("complementary", { name });
    expect(within(pane).getAllByRole("link").map((a) => a.textContent)).toEqual([name, ...links]);
    expect(within(pane).queryByRole("link", { name: "Overview" })).toBeNull();
    // Toggle Left Panel and collapse/expand Nav Rail, plus keyboard resize
    const leftToggle = screen.getByRole("button", { name: "Workspace pane" });
    fireEvent.click(leftToggle);
    expect(screen.queryByRole("complementary", { name })).toBeNull();
    fireEvent.click(leftToggle);
    expect(screen.getByRole("complementary", { name })).toBeTruthy();
    const navGrip = screen.getByRole("separator", { name: "Resize navigation rail" });
    fireEvent.keyDown(navGrip, { key: "ArrowRight" });
    fireEvent.keyDown(navGrip, { key: "ArrowLeft" });
    const listGrip = screen.getByRole("separator", { name: "Resize workspace pane" });
    fireEvent.keyDown(listGrip, { key: "ArrowRight" });
    const collapseBtn = screen.getByRole("button", { name: "Collapse sidebar" });
    fireEvent.click(collapseBtn);
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Expand sidebar" }));
  });
});

describe("the overview", () => {
  const cell = (label: string) => [...main().querySelectorAll(`td[data-label="${label}"]`)].map((c) => c.textContent);

  it("Design Studio lists what it holds, one kind at a time, with name, scope and status", async () => {
    mount("/transitionIntel");
    await screen.findByRole("heading", { level: 1, name: "Design Studio" });
    expect([...main().querySelectorAll(".sub-nav button")].map((b) => b.textContent)).toEqual(["Schemas", "Frameworks", "Rules", "Rating models", "Taxonomies"]);
    await waitFor(() => expect(cell("Name")).toEqual(["Alpha"]));
    expect([cell("Scope"), cell("Status")]).toEqual([["1 field"], ["v1 · draft"]]);
    fireEvent.click(screen.getByText("1 field").closest("tr")!);
    expect(await within(panel()).findByRole("link", { name: "Open in editor" })).toBeTruthy();
    const search = screen.getByRole("searchbox", { name: "Filter Design Studio items" });
    fireEvent.change(search, { target: { value: "zzz-none" } });
    expect(screen.getByText("Nothing matches.")).toBeTruthy();
    fireEvent.change(search, { target: { value: "" } });
    expect(screen.getByRole("link", { name: "Alpha" }).getAttribute("href")).toBe("#/definitions/extraction/sch_a");
    fireEvent.click(screen.getByRole("button", { name: "Frameworks" }));
    await waitFor(() => expect([cell("Name"), cell("Scope"), cell("Status")]).toEqual([["Climate transition"], ["Utilities, Steel"], ["v2 · Live"]]));
    fireEvent.click(screen.getByRole("button", { name: "Rules" }));
    await waitFor(() => expect([cell("Name"), cell("Status")]).toEqual([["WACI breach", "Coal above 5 %"], ["Enabled", "Draft"]]));
    fireEvent.click(screen.getByRole("button", { name: "Rating models" }));
    await waitFor(() => expect([cell("Name"), cell("Scope"), cell("Status")]).toEqual([["House climate rating"], ["2 versions"], ["v4 · ratified"]]));
    fireEvent.click(screen.getByRole("button", { name: "Taxonomies" }));
    await waitFor(() => expect([cell("Name"), cell("Scope"), cell("Status")]).toEqual([["Grid storage"], ["2 activities"], ["v3 · ratified"]]));
  });

  it("Data Hub lists its reference data as item, detail and status", async () => {
    mount("/dataHub");
    await screen.findByRole("heading", { level: 1, name: "Data Hub" });
    expect([...main().querySelectorAll(".sub-nav button")].map((b) => b.textContent)).toEqual(["Security master", "Feeds", "Data issues", "Exports"]);
    await waitFor(() => expect(cell("Item")).toEqual(["Issuers", "Identifiers loaded"]));
    expect(cell("Detail")).toEqual(["12,400", "ISIN 48,210 · LEI 900"]);
    fireEvent.click(screen.getByRole("button", { name: "Data issues" }));
    await waitFor(() => expect([cell("Item"), cell("Status")]).toEqual([["Duplicate ISIN for 2 issuers"], ["Warning"]]));
    fireEvent.click(screen.getByRole("button", { name: "Exports" }));
    await waitFor(() => expect([cell("Item"), cell("Detail"), cell("Status")]).toEqual([["Coverage universe"], ["universe"], ["saved"]]));
  });

  it.each(["/transitionIntel", "/dataHub"])("%s has no frames, no bars and no process step cards", async (path) => {
    mount(path);
    await screen.findByRole("heading", { level: 1 });
    await waitFor(() => expect(main().querySelector("table")).not.toBeNull());
    expect(main().querySelector(".card, progress, .bar, [data-box], .wsp-step")).toBeNull();
  });

  it("the unified sidebar links directly to the workspace overview", async () => {
    mount("/dataHub");
    await screen.findByRole("heading", { level: 1, name: "Data Hub" });
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Data Hub" }).getAttribute("href")).toBe("#/dataHub");
  });
});

describe("a schema field in the panel (AC-67)", () => {
  it("shows the clicked field's instruction under Field, and a dash for what the schema does not hold yet", async () => {
    mount("/definitions/extraction/sch_a");
    fireEvent.click(await screen.findByRole("button", { name: /Capex/ }));
    const p = within(panel());
    expect(p.getByRole("tab", { name: "Field" }).getAttribute("aria-selected")).toBe("true");
    const dd = (term: string) => p.getByText(term).nextElementSibling!.textContent;
    expect([dd("Instruction"), dd("Where to look"), dd("Search terms")]).toEqual(["Read the capex table", "—", "—"]);
    expect(p.getByRole("heading", { level: 2 }).textContent).toBe("Capex");
  });

  it("opens the panel on the Field tab from a click below 1600 px, where it starts closed", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === "(min-width: 1280px)", media: q, addEventListener: () => {}, removeEventListener: () => {} }));
    mount("/definitions/extraction/sch_a");
    expect(screen.queryByRole("complementary", { name: "Context" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: /Capex/ }));
    expect(within(panel()).getByRole("tab", { name: "Field" }).getAttribute("aria-selected")).toBe("true");
  });

  it("is a Design Studio page without frames: the crumb says so and no `.card` is left", async () => {
    mount("/definitions/extraction/sch_a");
    await screen.findByRole("button", { name: /Capex/ });
    expect(document.querySelector(".defs-page.scr-flat")).not.toBeNull();
    expect(main().querySelector(".card")).toBeNull();
    expect(within(main().querySelector("nav[aria-label=Breadcrumb]")!).getByRole("link").textContent).toBe("Design Studio");
  });
});
