import { useEffect, useState } from "react";
// Argus projects extras, slice 8 (spec argus-projects-extras): add-on schemas on Rules, the schema switch and Export CSV on Results, the start menu.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import type { Addon, Project, ProjectResults } from "../src/lib/argusProjects";
import { ArgusProject } from "../src/pages/ArgusProject";
import type { ArgusProfileOverrides, DataPointSchema, FieldDefinition } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const NONE = { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, run_review: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null } as ArgusProfileOverrides;

const field = (id: string, name: string, max = 100): FieldDefinition => ({
  field_id: id, name, description: "", data_type: "number", unit: "t", extraction_instructions: "", required: false, source_doc_types: [], seed_keywords: [], status: "released", version: 1,
  check_config: { min_value: null, max_value: max, non_negative: false, part_of: null, sum_of: [], sum_tolerance: 0.01, le_of: [], sum_target: null, sum_target_field: null, prior_change_max: 0.5, cross_source_tolerance: 0.01 },
  auto_accept_min: 0.9, rules: [],
});
const schema = (id: string, name: string, version: number, fields: FieldDefinition[]): DataPointSchema => ({ schema_id: id, name, description: "", fields, created_at: "2026-12-22T10:00:00Z", version, release_flag: true });
const addon = (id: string, label: string, version = 1): Addon => ({ addon_id: id, label, schema_ref: { schema_id: `esg__${id}__src`, version }, source_schema_ref: { schema_id: "src", version: 3 } });
const project = (over: Partial<Project> = {}): Project => ({ project_id: "esg", name: "ESG", universe: ["c1"], document_kinds: [], settings: NONE, schema_ref: { schema_id: "esg__s", version: 1 }, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1, ...over });
const results = (field_id: string, name: string, value: number): ProjectResults => ({
  year: 2025, fields: [{ field_id, name, unit: "t" }],
  rows: [{ company_id: "c1", name: "Acme", values: { [field_id]: { value, unit: "t", status: "approved", needs_review: false, schema_version: 1 } } }],
});

interface World { project: Project; schemas: Record<string, DataPointSchema>; calls: { method: string; path: string; search: string; body?: any }[]; role?: string; csv?: Response; sectors?: { id: string; name: string }[] }
function stub(w: World) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(req ? req.url : String(input), "http://x");
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    const raw = req && method !== "GET" ? await req.clone().text() : init?.body;
    const body = raw ? JSON.parse(String(raw)) : undefined;
    const path = url.pathname;
    w.calls.push({ method, path, search: url.search, body });
    if (path === "/api/me") return json({ user_id: "u1", role: w.role ?? "analyst", name: "Alice" });
    if (path === "/api/argus/projects") return json({ projects: [] });
    if (path === "/api/extraction/schemas") return json([{ schema_id: "src", version: 3, name: "Allocation", release_flag: true, saved_at: "2026-12-01T00:00:00Z", field_count: 1 }]);
    const stored = path.match(/^\/api\/extraction\/schemas\/(.+)$/);
    if (stored) return json(w.schemas[`${stored[1]}@${url.searchParams.get("version")}`]);
    if (path === "/api/argus/projects/esg/addons" && method === "POST") {
      if (w.project.addons.length >= 5) return json({ detail: "A project can have at most 5 add-on schemas." }, 409);
      const a = addon(`a${w.project.addons.length + 1}`, body.label);
      w.schemas[`${a.schema_ref.schema_id}@1`] = schema(a.schema_ref.schema_id, "Allocation", 1, [field("esg__a1__g1", "Green share", 100)]);
      w.project = { ...w.project, addons: [...w.project.addons, a] };
      return json(w.project);
    }
    const rules = path.match(/^\/api\/argus\/projects\/esg\/addons\/(a\d)\/rules$/);
    if (rules && method === "PUT") {
      const a = w.project.addons.find((x) => x.addon_id === rules[1])!;
      const base = w.schemas[`${a.schema_ref.schema_id}@${a.schema_ref.version}`];
      const next = a.schema_ref.version + 1;
      w.schemas[`${a.schema_ref.schema_id}@${next}`] = { ...base, version: next, fields: base.fields.map((f) => ({ ...f, check_config: { ...f.check_config, ...body.fields[f.field_id]?.check_config } })) } as DataPointSchema;
      w.project = { ...w.project, addons: w.project.addons.map((x) => (x === a ? { ...x, schema_ref: { ...x.schema_ref, version: next } } : x)) };
      return json(w.project);
    }
    const remove = path.match(/^\/api\/argus\/projects\/esg\/addons\/(a\d)$/);
    if (remove && method === "DELETE") { w.project = { ...w.project, addons: w.project.addons.filter((x) => x.addon_id !== remove[1]) }; return json(w.project); }
    if (path === "/api/argus/projects/esg/results.csv") return w.csv ?? new Response("# project: ESG\r\n", { status: 200, headers: { "Content-Type": "text/csv; charset=utf-8" } });
    if (path === "/api/argus/projects/esg/results") return json({ ...(url.searchParams.get("addon") === "a1" ? results("esg__a1__g1", "Green share", 42) : results("esg__f1", "Scope 1", 1200)), sectors: w.sectors ?? [] });
    if (path === "/api/argus/projects/esg/flows") return json({ flow_id: "flow-9" }, 201);
    if (path === "/api/argus/projects/esg") return json(w.project);
    if (path === "/api/runs") return json({ runs: [] });
    if (path === "/api/argus/flows") return json({ flows: [] });
    return json({});
  }));
}
const world = (over: Partial<World> = {}): World => ({
  project: project(), calls: [],
  schemas: { "esg__s@1": schema("esg__s", "ESG: Climate", 1, [field("esg__f1", "Scope 1")]), "esg__a1__src@1": schema("esg__a1__src", "Allocation", 1, [field("esg__a1__g1", "Green share")]) },
  ...over,
});
/** The page as the router shows it: `search` follows the address, so a click that writes the address re-renders it. */
function Routed({ tab }: { tab: string }) {
  const read = () => window.location.hash.split("?")[1] ? `?${window.location.hash.split("?")[1]}` : "";
  const [search, setSearch] = useState(read);
  useEffect(() => {
    const onChange = () => setSearch(read());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return <ArgusProject params={["esg", ...(tab ? [tab] : [])]} search={search} />;
}
const mount = (w: World, tab = "", search = "") => {
  stub(w);
  window.location.hash = `#/argus/projects/esg${tab ? `/${tab}` : ""}${search}`;
  return render(<QueryClientProvider client={createQueryClient()}><PanelHost><Routed tab={tab} /></PanelHost></QueryClientProvider>);
};
const calls = (w: World, method: string, path: string) => w.calls.filter((c) => c.method === method && c.path === path);

afterEach(() => {
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("add-on schemas on the Rules page", () => {
  it("AC-14: Add schema, pick a version, a label and Confirm; the section then lists the add-on with Rules version 1", async () => {
    const w = world();
    mount(w, "rules");
    await screen.findByRole("heading", { name: "Add-on schemas" });
    expect(screen.getByText("No add-on schemas yet.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add schema" }));
    const confirm = screen.getByRole("button", { name: "Confirm" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    const select = await screen.findByLabelText("Released schema version");
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(2));
    fireEvent.change(select, { target: { value: "src@3" } });
    fireEvent.change(screen.getByLabelText("Label"), { target: { value: "Allocation" } });
    fireEvent.click(confirm);
    const section = (await screen.findByRole("heading", { name: "Allocation", level: 3 })).closest("section")!;
    expect(await within(section).findByText("Rules version 1")).toBeTruthy();
    expect(calls(w, "POST", "/api/argus/projects/esg/addons")[0].body).toEqual({ label: "Allocation", from: { schema_id: "src", version: 3 } });
  });

  it("AC-38: a changed maximum is saved on the add-on alone and shown as Rules version 2; Remove drops the add-on", async () => {
    const w = world({ project: project({ addons: [addon("a1", "Allocation")] }) });
    mount(w, "rules");
    const region = await screen.findByRole("region", { name: "Checks per field, Allocation" });
    fireEvent.change(within(region).getByLabelText("Maximum for Green share"), { target: { value: "80" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Allocation rules" }));
    expect(await screen.findByText("Rules version 2")).toBeTruthy();
    expect(calls(w, "PUT", "/api/argus/projects/esg/addons/a1/rules")[0].body).toEqual({ fields: { esg__a1__g1: { check_config: { max_value: 80 } } } });
    expect(calls(w, "PUT", "/api/argus/projects/esg/schema/rules")).toHaveLength(0); // the main schema is untouched
    await waitFor(() => expect((within(screen.getByRole("region", { name: "Checks per field, Allocation" })).getByLabelText("Maximum for Green share") as HTMLInputElement).value).toBe("80"));
    fireEvent.click(screen.getByRole("button", { name: "Remove Allocation" }));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Allocation", level: 3 })).toBeNull());
    expect(screen.getByText("No add-on schemas yet.")).toBeTruthy();
  });

  it("AC-3: with five add-ons Add schema is disabled and says so", async () => {
    const w = world({ project: project({ addons: ["One", "Two", "Three", "Four", "Five"].map((label, i) => addon(`a${i + 1}`, label)) }) });
    mount(w, "rules");
    await screen.findByText("The project has 5 add-on schemas.");
    expect((screen.getByRole("button", { name: "Add schema" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("a viewer sees the add-ons but cannot add, save or remove", async () => {
    mount(world({ role: "viewer", project: project({ addons: [addon("a1", "Allocation")] }) }), "rules");
    await screen.findByRole("heading", { name: "Allocation", level: 3 });
    for (const name of ["Add schema", "Save Allocation rules", "Remove Allocation"]) await waitFor(() => expect((screen.getByRole("button", { name }) as HTMLButtonElement).disabled).toBe(true));
  });
});

describe("results and start", () => {
  it("AC-15: a switch shows the add-on's fields and asks the API for that add-on", async () => {
    const w = world({ project: project({ addons: [addon("a1", "Allocation")] }) });
    mount(w, "results");
    const table = await screen.findByRole("region", { name: "Results" });
    expect(within(table).getByRole("columnheader", { name: /Scope 1/ })).toBeTruthy();
    const group = screen.getByRole("group", { name: "Schema" });
    expect(within(group).getByRole("button", { name: "Main schema" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(within(group).getByRole("button", { name: "Allocation" }));
    expect(await screen.findByRole("columnheader", { name: /Green share/ })).toBeTruthy();
    expect(w.calls.some((c) => c.path === "/api/argus/projects/esg/results" && c.search === "?addon=a1")).toBe(true);
    expect(within(screen.getByRole("group", { name: "Schema" })).getByRole("button", { name: "Allocation" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("without add-ons there is no switch", async () => {
    mount(world(), "results");
    await screen.findByRole("region", { name: "Results" });
    expect(screen.queryByRole("group", { name: "Schema" })).toBeNull();
  });

  it("AC-43: a schema with sector fields has a Sector select that follows the address", async () => {
    const w = world({ sectors: [{ id: "power", name: "Power utilities" }, { id: "cement", name: "Cement" }] });
    mount(w, "results", "?sector=cement");
    const select = (await screen.findByRole("combobox", { name: "Sector" })) as HTMLSelectElement;
    expect(select.value).toBe("cement");
    expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(["All sectors", "Power utilities", "Cement"]);
    expect(w.calls.some((c) => c.path === "/api/argus/projects/esg/results" && c.search === "?sector=cement")).toBe(true);
    fireEvent.change(select, { target: { value: "power" } });
    expect(window.location.hash).toBe("#/argus/projects/esg/results?sector=power");
    fireEvent.change(select, { target: { value: "" } });
    expect(window.location.hash).toBe("#/argus/projects/esg/results");
  });

  it("AC-43: the chosen add-on is in the address next to the sector, so a reload or a shared link keeps both", async () => {
    const w = world({ project: project({ addons: [addon("a1", "Sector KPIs")] }), sectors: [{ id: "power", name: "Power utilities" }, { id: "cement", name: "Cement" }] });
    mount(w, "results", "?addon=a1&sector=cement");
    const select = (await screen.findByRole("combobox", { name: "Sector" })) as HTMLSelectElement;
    expect(select.value).toBe("cement");
    expect(screen.getByRole("button", { name: "Sector KPIs" }).getAttribute("aria-pressed")).toBe("true");
    expect(w.calls.some((c) => c.path === "/api/argus/projects/esg/results" && c.search === "?addon=a1&sector=cement")).toBe(true);
    fireEvent.change(select, { target: { value: "power" } });
    expect(window.location.hash).toBe("#/argus/projects/esg/results?addon=a1&sector=power");
    fireEvent.click(screen.getByRole("button", { name: "Main schema" }));
    expect(window.location.hash).toBe("#/argus/projects/esg/results");
  });

  it("a link to a removed add-on drops its sector too, so the main schema is not asked for a sector it does not have", async () => {
    const w = world({ sectors: [{ id: "cement", name: "Cement" }] });
    mount(w, "results", "?addon=gone&sector=cement");
    await screen.findByRole("region", { name: "Results" });
    expect(w.calls.filter((c) => c.path === "/api/argus/projects/esg/results").map((c) => c.search)).toEqual([""]);
  });

  it("Export report carries the chosen add-on and sector", async () => {
    const w = world({ project: project({ addons: [addon("a1", "Sector KPIs")] }), sectors: [{ id: "cement", name: "Cement" }] });
    mount(w, "results", "?addon=a1&sector=cement");
    const link = await screen.findByRole("link", { name: "Export report" });
    expect(link.getAttribute("href")).toBe("#/reports?report=project-results&project=esg&addon=a1&sector=cement");
  });

  it("without sector fields there is no Sector select", async () => {
    mount(world(), "results");
    await screen.findByRole("region", { name: "Results" });
    expect(screen.queryByRole("combobox", { name: "Sector" })).toBeNull();
  });

  it("AC-17: Export CSV downloads the file the server names; with an add-on chosen it asks for that add-on", async () => {
    const saved: string[] = [];
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push(this.download); });
    const w = world({ project: project({ addons: [addon("a1", "Allocation")] }) });
    mount(w, "results");
    fireEvent.click(await screen.findByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saved).toEqual(["esg-results.csv"]));
    fireEvent.click(screen.getByRole("button", { name: "Allocation" }));
    await screen.findByRole("columnheader", { name: /Green share/ });
    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saved).toEqual(["esg-results.csv", "esg-a1-results.csv"]));
    expect(w.calls.filter((c) => c.path === "/api/argus/projects/esg/results.csv").map((c) => c.search)).toEqual(["", "?addon=a1"]);
    click.mockRestore();
  });

  it("AC-16: with an add-on Start extraction is a menu; the add-on starts a flow with its id and opens step 1", async () => {
    const w = world({ project: project({ addons: [addon("a1", "Allocation")] }) });
    mount(w);
    fireEvent.click(await screen.findByRole("button", { name: "Start extraction" }));
    const menu = screen.getByRole("menu", { name: "Start extraction with" });
    expect(within(menu).getAllByRole("menuitem").map((i) => i.textContent)).toEqual(["Main schema", "Allocation"]);
    expect(calls(w, "POST", "/api/argus/projects/esg/flows")).toHaveLength(0);
    fireEvent.click(within(menu).getByRole("menuitem", { name: "Allocation" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/flow-9/1"));
    expect(calls(w, "POST", "/api/argus/projects/esg/flows")[0].body).toEqual({ addon_id: "a1" });
  });

  it("the main schema entry of the menu starts a flow without a body", async () => {
    const w = world({ project: project({ addons: [addon("a1", "Allocation")] }) });
    mount(w);
    fireEvent.click(await screen.findByRole("button", { name: "Start extraction" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Main schema" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/flow-9/1"));
    expect(calls(w, "POST", "/api/argus/projects/esg/flows")[0].body).toBeUndefined();
  });

  it("the start menu moves focus to its first entry, follows the arrow keys and Escape returns to the button", async () => {
    const w = world({ project: project({ addons: [addon("a1", "Allocation")] }) });
    mount(w);
    const button = await screen.findByRole("button", { name: "Start extraction" });
    fireEvent.click(button);
    const [main, allocation] = screen.getAllByRole("menuitem");
    expect(document.activeElement).toBe(main);
    fireEvent.keyDown(document, { key: "ArrowDown" });
    expect(document.activeElement).toBe(allocation);
    fireEvent.keyDown(document, { key: "ArrowDown" });
    expect(document.activeElement).toBe(main);
    fireEvent.keyDown(document, { key: "ArrowUp" });
    expect(document.activeElement).toBe(allocation);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
    expect(document.activeElement).toBe(button);
  });
});
