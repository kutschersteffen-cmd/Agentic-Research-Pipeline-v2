// The project Themes (spec argus-project-screens, slice 5): a theme from Theme Lab waits, is taken or left, and what Results shows per company.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ArgusProject } from "../src/pages/ArgusProject";
import { runSchemas } from "../src/lib/argusProjects";
import type { ArgusProfileOverrides, Project, ProjectTheme } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const P = "/api/argus/projects/themes";
const monthsAgo = (n: number) => { const d = new Date(); d.setMonth(d.getMonth() - n); return d.toISOString(); };
const company = (id: string, rating: string, over: object = {}) => ({ company_id: id, name: `Company ${id}`, rating, rated_at: monthsAgo(1), source: null, has_report: true, open: 0, ...over });
const theme = (version: number, over: Partial<ProjectTheme> = {}): ProjectTheme => ({ id: `grid:${version}`, name: "Grid equipment", version, taken: true, sent_at: "2026-12-22T10:00:00Z", addon_id: null,
  schema_fields: ["Revenue share"], revenue_share: null, last_run_at: null, companies: [company("A", "High"), company("B", "Low")], ...over });
const project: Project = { project_id: "themes", name: "Themes", universe: ["A", "B"], document_kinds: [], settings: {} as ArgusProfileOverrides, setup: SETUP,
  schema_ref: { schema_id: "themes__s", version: 1 }, source_schema_ref: { schema_id: "s", version: 1 }, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1 };
const SHARE = { field_id: "f_share", name: "Revenue share", unit: "%", addon_id: null };
const cell = (company_id: string, year: number, value: number, over: object = {}) => ({ company_id, field_id: "f_share", year, value, unit: "%", status: "approved", run_id: "r1", item_key: `${company_id}:${year}`, schema_version: 1, ...over });
const matrix = (cells: object[]) => ({ years: [2025, 2024, 2023], default_year: 2025, companies: [], fields: [{ field_id: "f_share", source_field_id: "share", name: "Revenue share", unit: "%", data_type: "percentage" }], cells });

function open(address: string, themes: ProjectTheme[], { cells = [], role = "analyst", covered = 0, held = project }: { cells?: object[]; role?: string; covered?: number; held?: Project } = {}) {
  const posts: string[] = [];
  const saved: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const path = decodeURIComponent(new URL(req ? req.url : String(input), "http://x").pathname);
    if ((req?.method ?? init?.method ?? "GET").toUpperCase() === "POST") posts.push(path);
    if (path === `${P}/setup`) saved.push(JSON.parse(await (req ? req.text() : new Response(init?.body as string).text())));
    if (path === "/api/me") return json({ user_id: "u1", role, name: "Alice" });
    if (path === "/api/argus/projects") return json({ projects: [{ project_id: "themes", name: "Themes", runs: 0, open_review: 0, companies: 2, covered, rev: 1 }] });
    if (path === `${P}/themes`) return json({ themes });
    if (path === `${P}/matrix`) return json(matrix(cells));
    if (path === P || path === `${P}/setup` || path.startsWith(`${P}/themes/`)) return json(held);
    if (path === "/api/runs") return json({ runs: [] });
    if (path === "/api/argus/flows") return json({ flows: [] });
    if (path === "/api/extraction/schemas/themes__s") return json({ schema_id: "themes__s", name: "Grid", description: "", version: 1, release_flag: true, created_at: "",
      fields: [{ field_id: "f_share", name: "Revenue share", data_type: "percentage" }, { field_id: "f_text", name: "Activity", data_type: "string" }] });
    if (["/api/argus/company-lists", "/api/argus/held-companies", "/api/extraction/schemas"].includes(path)) return json([]);
    return json({});
  }));
  const [page, search = ""] = address.split("?");
  render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusProject params={["themes", ...page.split("/").filter(Boolean)]} search={search && `?${search}`} /></PanelHost></QueryClientProvider>);
  return { posts, saved };
}
/** The text of each cell in the row that names `name`. */
const row = async (name: string) => within((await screen.findByRole("rowheader", { name })).closest("tr")!).getAllByRole("cell").map((c) => c.textContent);

if (!HTMLDialogElement.prototype.showModal) HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); }; // jsdom has none

afterEach(() => { setMe(null); cleanup(); vi.unstubAllGlobals(); window.location.hash = ""; });

describe("the overview", () => {
  it("AC-66, AC-67: a sent theme stands on top and is taken there", async () => {
    const { posts } = open("", [theme(1, { taken: false })]);
    const news = await screen.findByRole("group", { name: "New from Theme Lab: Grid equipment" });
    expect(news.textContent).toContain("version 1, 2 companies");
    expect(await row("Grid equipment")).toEqual(["v1", "2", "1 / 0 / 1", "–", "New"]);
    expect(screen.getByRole("link", { name: "Look at Grid equipment" })).toBeTruthy(); // the first step is to take it
    fireEvent.click(within(news).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(posts).toEqual([`${P}/themes/grid:1/take`]));
  });

  it("AC-68, AC-98: a new version can be taken or left", async () => {
    const { posts } = open("", [theme(1), theme(2, { taken: false })]);
    expect(await screen.findByRole("button", { name: "Take version 2" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep version 1" }));
    await waitFor(() => expect(posts).toEqual([`${P}/themes/grid:2/drop`]));
  });

  it("shows a viewer what is new, without the buttons", async () => {
    open("", [theme(1), theme(2, { taken: false })], { role: "viewer" });
    await screen.findByText("You can view this project.");
    expect(await screen.findByRole("link", { name: "Look at it" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Take version 2" })).toBeNull();
  });
});

it("the page of a new version names what it changes", async () => {
  const second = theme(2, { taken: false, schema_fields: ["Revenue share", "Capacity"], companies: [company("A", "Medium"), company("C", "High", { has_report: false })] });
  open("?theme=grid%3A2", [theme(1), second]);
  expect(await row("Fields added")).toEqual(["–", "Capacity"]);
  expect(await row("Company C")).toEqual(["–", "High", "Report missing"]);
  expect(await row("Company A")).toEqual(["High", "Medium", "Yes"]);
  expect(await row("Company B")).toEqual(["Low", "Leaves", "Yes"]);
});

describe("Results", () => {
  it("AC-69: without a chosen field no share is shown", async () => {
    open("results", [theme(1)]);
    expect((await row("Company A"))[1]).toBe("No field chosen");
    expect((await row("Company B"))[1]).toBe("No field chosen");
  });

  it("AC-70: three years with their bars, and a company without a value", async () => {
    open("results", [theme(1, { revenue_share: SHARE })], { cells: [cell("A", 2025, 31), cell("A", 2024, 25), cell("A", 2023, 22)] });
    expect((await row("Company A")).slice(1, 4)).toEqual(["22 %", "25 %", "31 %"]);
    const trend = screen.getByRole("img", { name: "2023: 22 %, 2024: 25 %, 2025: 31 %" });
    expect(trend.children).toHaveLength(3);
    expect((await row("Company B")).slice(1, 5)).toEqual(["–", "–", "Not stated", "–"]);
  });

  it("one early report does not hide the year the others stand at", async () => {
    open("results", [theme(1, { revenue_share: SHARE })], { cells: [cell("A", 2026, 98), cell("A", 2025, 90), cell("B", 2025, 31)] });
    expect((await row("Company B"))[1]).toBe("31 %");
  });

  it("AC-71: evidence older than the project allows is marked in its row only", async () => {
    open("results", [theme(1, { companies: [company("A", "High", { rated_at: monthsAgo(14) }), company("B", "Low", { open: 2 })] })]);
    expect((await row("Company A")).at(-1)).toBe("Evidence too old");
    expect((await row("Company B")).at(-1)).toBe("2 values");
  });

  it("one company: its years, its values and why it has its rating", async () => {
    const a = company("A", "High", { source: { quote: "Transformers are our main business.", title: "Annual report 2025", page: 14 } });
    open("results/company?theme=grid%3A1&company=A", [theme(1, { revenue_share: SHARE, companies: [a] })], { cells: [cell("A", 2025, 31, { status: "needs_you" }), cell("A", 2024, 25)] });
    expect(await row("Revenue share")).toEqual(["31 %", "25 %", "Needs you"]);
    expect(screen.getByText("Transformers are our main business.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "31 %" }));
    expect(await screen.findByText("Revenue share 2025")).toBeTruthy();
  });
});

it("a run reads the newest version of a theme by default", () => {
  const source = (version: number) => ({ kind: "theme" as const, id: `grid:${version}`, label: `Grid v${version}`, company_ids: [], ratings: [], schema_ref: { schema_id: `sch_grid_v${version}`, version: 1 }, sent_at: null });
  const addon = { addon_id: "a1", label: "Grid v2", schema_ref: { schema_id: "themes__a1__sch_grid_v2", version: 1 }, source_schema_ref: { schema_id: "sch_grid_v2", version: 1 } };
  const taken = (version: number, addons: Project["addons"]) => runSchemas({ ...project, source_schema_ref: { schema_id: "sch_grid_v1", version: 1 }, addons, setup: { ...SETUP, sources: [source(version)], themes_taken: [`grid:${version}`] } });
  expect(taken(1, [])).toEqual([{ addonId: "", label: "Grid v1" }]);
  expect(taken(2, [addon])).toEqual([{ addonId: "a1", label: "Grid v2" }]);
  expect(runSchemas(project)).toEqual([{ addonId: "", label: "Main schema" }]);
});

it("Setup offers only numeric fields as revenue share", async () => {
  open("setup", [theme(1), theme(2, { taken: false })]);
  const field = await screen.findByLabelText("Revenue share of Grid equipment") as HTMLSelectElement;
  await waitFor(() => expect([...field.options].map((o) => o.text)).toEqual(["No field chosen", "Revenue share"]));
  expect((await screen.findByRole("link", { name: "Grid equipment: version 2 is available" })).getAttribute("href")).toBe("#/argus/projects/themes?theme=grid%3A2");
});

it("Setup keeps the revenue share of the other themes", async () => {
  const hydrogen = theme(1, { id: "hydrogen:1", name: "Hydrogen", addon_id: "a1" });
  const held = { ...project, setup: { ...SETUP, revenue_share_fields: { hydrogen: "f_h2" } } };
  const { saved } = open("setup", [theme(1), hydrogen], { held });
  fireEvent.change(await screen.findByLabelText("Revenue share of Grid equipment"), { target: { value: "f_share" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(saved).toContainEqual({ revenue_share_fields: { hydrogen: "f_h2", grid: "f_share" } }));
});

it("Setup offers no revenue share when the theme's schema left the project", async () => {
  const source = { kind: "theme" as const, id: "grid:1", label: "Grid v1", company_ids: [], ratings: [], schema_ref: { schema_id: "sch_grid_v1", version: 1 }, sent_at: null };
  open("setup", [theme(1)], { held: { ...project, setup: { ...SETUP, sources: [source], themes_taken: ["grid:1"] } } });
  expect(await screen.findByText("Grid equipment has no revenue share: its schema is not in this project.")).toBeTruthy();
  expect(screen.queryByLabelText("Revenue share of Grid equipment")).toBeNull();
});
