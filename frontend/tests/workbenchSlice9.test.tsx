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
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === "(min-width: 1600px)" || q === "(min-width: 1280px)", media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (url.pathname === "/api/waiting") return json({ total: 0, review: 0, decisions: 0, ballots: 0 });
    if (url.pathname === "/api/runs") return json({ runs: [] });
    if (url.pathname === "/api/review/items") return json({ items: [] });
    if (url.pathname === "/api/stewardship/drafts") return json({ drafts: [] });
    if (url.pathname === "/api/feeds") return json({ feeds: [] });
    if (url.pathname === "/api/extraction/schema-drafts") return json({ drafts: [] });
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
const list = () => document.querySelector<HTMLElement>("aside.wb-list")!;
const main = () => document.querySelector<HTMLElement>("main#main")!;
const panel = () => screen.getByRole("complementary", { name: "Context" });

describe("the list pane (AC-66)", () => {
  it.each([
    ["/transitionIntel", "Design Studio", ["Frameworks", "Portfolio", "Schemas", "Plans and barriers", "Rules and scoring"]],
    ["/dataHub", "Data Hub", ["Data", "Reference"]],
  ])("%s holds its groups as h3 titles and no link to itself", async (path, name, groups) => {
    mount(path);
    expect(await screen.findByRole("heading", { level: 1, name })).toBeTruthy();
    expect(within(list()).getByRole("heading", { level: 2 }).textContent).toBe(name);
    expect(within(list()).getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(groups);
    expect(within(list()).queryByRole("link", { name: "Overview" })).toBeNull();
  });
});

describe("the overview", () => {
  it.each(["/transitionIntel", "/dataHub"])("%s is one dense page: key figures, a table per process, no frames and no bars", async (path) => {
    mount(path);
    await screen.findByRole("heading", { level: 1 });
    await waitFor(() => expect(main().querySelector(".key-figures")).not.toBeNull());
    expect([...main().querySelectorAll(".key-figures dt")].map((d) => d.textContent)).toEqual(["Needs you", "Running", "Runs this month", "Last run"]);
    expect(main().querySelectorAll("table").length).toBeGreaterThan(0);
    expect([...main().querySelectorAll("th")].map((t) => t.textContent)).toContain("What it does");
    expect(main().querySelector(".card, progress, .bar, [data-box], .wsp-step")).toBeNull();
  });

  it("links each step of Design Studio's first process to its screen", async () => {
    mount("/transitionIntel");
    const table = (await screen.findByRole("heading", { level: 2, name: "Implement a theme" })).closest("section")!;
    expect(within(table).getByRole("link", { name: "Frameworks" }).getAttribute("href")).toBe("#/transition/frameworks");
    expect(within(table).getByRole("link", { name: "Extraction Schemas" }).getAttribute("href")).toBe("#/transition/schemas");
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

  it("keeps the Definitions page free of `.scr-page .card` frames", async () => {
    mount("/definitions/extraction/sch_a");
    await screen.findByRole("button", { name: /Capex/ });
    expect(document.querySelector(".defs-page.scr-flat")).not.toBeNull();
  });
});
