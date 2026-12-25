// Design Studio and the left panel of the Data Hub in the workbench (spec research-workbench, slice 9): the list pane groups, the dense overview with no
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
const LATER = { status: "later", text: "" };
const HUB = { in_use: null, new: null, waiting: null, points: [], accepted: [], feeds: [], coming_up: [], steps: { load: LATER, match: LATER, check: LATER, release: LATER } };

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
    if (url.pathname === "/api/taxonomies") return json({ taxonomies: [{ taxonomy_id: "t1", name: "Grid storage", version: 3, status: "ratified", theme: { activities: [{}, {}] } }] });
    if (url.pathname === "/api/data-hub/state") return json(HUB);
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
    ["/transition/workbench", "Design Studio", ["Design Studio", "Reference Library", "Schema Workbench", "Transition Barriers", "Plan Assessments", "Benchmarks"], "Schema Workbench"],
    ["/dataHub", "Data Hub", ["Overview", "Feeds", "Security Master", "Release", "Data Library"], "Overview"],
  ])("%s holds its consolidated workbench links in the dedicated Left Panel, the page itself once", async (path, name, links, heading) => {
    mount(path);
    expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeTruthy();
    const pane = screen.getByRole("complementary", { name });
    expect(within(pane).getAllByRole("link").map((a) => a.textContent)).toEqual(links);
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
  const rows = () => [...main().querySelectorAll(".swb-taxonomies tbody tr")].map((r) => [...r.querySelectorAll("td")].map((c) => c.textContent));

  // spec new-screens, slice 6: the start page of Design Studio is gone; its address opens the Schema Workbench, and its table of taxonomies is a list there.
  it("the old Design Studio address opens the Schema Workbench, whose second list holds the taxonomies", async () => {
    mount("/transitionIntel");
    await screen.findByRole("heading", { level: 1, name: "Schema Workbench" });
    expect(screen.getByRole("link", { name: "Taxonomies" }).getAttribute("href")).toBe("#/transition/workbench?list=taxonomies");
    cleanup();
    mount("/transition/workbench?list=taxonomies");
    await screen.findByRole("heading", { level: 1, name: "Schema Workbench" });
    await waitFor(() => expect(rows()).toEqual([["Grid storage", "2", "v3", "ratified"]]));
    expect(cell("Name")).toEqual([]);
  });

  it("the unified sidebar links directly to the workspace overview", async () => {
    mount("/dataHub");
    await screen.findByRole("heading", { level: 1, name: "Overview" });
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Data Hub" }).getAttribute("href")).toBe("#/dataHub");
  });
});
