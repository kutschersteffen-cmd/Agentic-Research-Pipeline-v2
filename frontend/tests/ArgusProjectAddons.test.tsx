import { useEffect, useState } from "react";
// Argus projects extras, slice 8 (spec argus-projects-extras): add-on schemas on Setup, the schema switch and Export CSV on Results, the start dialog.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import type { Addon, Project, ProjectResults } from "../src/lib/argusProjects";
import { ArgusProject } from "../src/pages/ArgusProject";
import type { ArgusProfileOverrides, DataPointSchema, FieldDefinition } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const NONE = { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null } as ArgusProfileOverrides;

const field = (id: string, name: string, max = 100): FieldDefinition => ({
  field_id: id, name, description: "", data_type: "number", unit: "t", extraction_instructions: "", required: false, source_doc_types: [], seed_keywords: [], status: "released", version: 1,
  check_config: { min_value: null, max_value: max, non_negative: false, part_of: null, sum_of: [], sum_tolerance: 0.01, le_of: [], sum_target: null, sum_target_field: null, prior_change_max: 0.5, cross_source_tolerance: 0.01 },
  auto_accept_min: 0.9, rules: [],
});
const schema = (id: string, name: string, version: number, fields: FieldDefinition[]): DataPointSchema => ({ schema_id: id, name, description: "", fields, created_at: "2026-12-22T10:00:00Z", version, release_flag: true });
const addon = (id: string, label: string, version = 1): Addon => ({ addon_id: id, label, schema_ref: { schema_id: `esg__${id}__src`, version }, source_schema_ref: { schema_id: "src", version: 3 } });
const project = (over: Partial<Project> = {}): Project => ({ project_id: "esg", name: "ESG", universe: ["c1"], document_kinds: [], settings: NONE, setup: SETUP, schema_ref: { schema_id: "esg__s", version: 1 }, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1, ...over });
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
    if (path === "/api/extraction/schemas") return json([{ schema_id: "src", version: 3, name: "Allocation", description: "Green bonds, in full.", release_flag: true, saved_at: "2026-12-01T00:00:00Z", field_count: 1, setup: "own" }]);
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
    if (path === "/api/argus/projects/esg/run-plan") return json(PLAN);
    if (path === "/api/argus/projects/esg/runs" && method === "POST") return json({ run_id: "run-9" }, 201);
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

if (!HTMLDialogElement.prototype.showModal) HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); }; // jsdom has none

afterEach(() => {
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const PLAN = { blocked: [], schema_ref: { schema_id: "esg__s", version: 1 }, cost_limit_usd: 25, scopes: Object.fromEntries(["new", "all", "failed"].map((k) => [k, { companies: k === "failed" ? [] : [{ company_id: "c1", name: "Acme" }], documents: k === "failed" ? 0 : 1, expected_cost_usd: null }])) };

describe("add-on schemas on Setup", () => {
  const row = (label: string) => screen.findByRole("row", { name: new RegExp(`^${label}`) });

  it("executive-pay-schema AC-13: a picked version shows what the schema is about", async () => {
    mount(world(), "setup");
    fireEvent.click(await screen.findByRole("button", { name: "Add schema" }));
    await screen.findByRole("option", { name: /Allocation/ });
    expect(screen.queryByText("Green bonds, in full.")).toBeNull();
    fireEvent.change(screen.getByLabelText("Released schema version"), { target: { value: "src@3" } });
    expect(screen.getByText("Green bonds, in full.")).toBeTruthy();
  });

  it("argus-project-screens AC-88: Add schema, pick a version, a label and Confirm; the Schema part then lists the add-on with version 1", async () => {
    const w = world();
    mount(w, "setup");
    fireEvent.click(await screen.findByRole("button", { name: "Add schema" }));
    const confirm = screen.getByRole("button", { name: "Confirm" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    const select = await screen.findByLabelText("Released schema version");
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(2));
    fireEvent.change(select, { target: { value: "src@3" } });
    fireEvent.change(screen.getByLabelText("Label"), { target: { value: "Allocation" } });
    fireEvent.click(confirm);
    expect((await row("Allocation")).textContent).toContain("Version 1");
    expect(calls(w, "POST", "/api/argus/projects/esg/addons")[0].body).toEqual({ label: "Allocation", from: { schema_id: "src", version: 3 } });
  });

  it("AC-38: a changed maximum is saved on the add-on alone and shown as version 2; Remove drops the add-on", async () => {
    const w = world({ project: project({ addons: [addon("a1", "Allocation")] }) });
    mount(w, "setup");
    const region = await screen.findByRole("region", { name: "Checks per field, Allocation" });
    fireEvent.change(within(region).getByLabelText("Maximum for Green share"), { target: { value: "80" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(async () => expect((await row("Allocation")).textContent).toContain("Version 2"));
    expect(calls(w, "PUT", "/api/argus/projects/esg/addons/a1/rules")[0].body).toEqual({ fields: { esg__a1__g1: { check_config: { max_value: 80 } } } });
    expect(calls(w, "PUT", "/api/argus/projects/esg/schema/rules")).toHaveLength(0); // the main schema is untouched
    await waitFor(() => expect((within(screen.getByRole("region", { name: "Checks per field, Allocation" })).getByLabelText("Maximum for Green share") as HTMLInputElement).value).toBe("80"));
    fireEvent.click(screen.getByRole("button", { name: "Remove Allocation" }));
    const question = screen.getByRole("alertdialog", { name: "Remove Allocation?" });
    fireEvent.click(within(question).getByRole("button", { name: "Keep" }));
    expect(w.project.addons).toHaveLength(1); // nothing is removed before the answer
    fireEvent.click(screen.getByRole("button", { name: "Remove Allocation" }));
    fireEvent.click(within(screen.getByRole("alertdialog", { name: "Remove Allocation?" })).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(screen.queryByRole("row", { name: /^Allocation/ })).toBeNull());
  });

  it("AC-3: with five add-ons there is no Add schema, and the page says why", async () => {
    mount(world({ project: project({ addons: ["One", "Two", "Three", "Four", "Five"].map((label, i) => addon(`a${i + 1}`, label)) }) }), "setup");
    await screen.findByText("The project has 5 add-on schemas, the most it can hold.");
    expect(screen.queryByRole("button", { name: "Add schema" })).toBeNull();
  });

  it("a viewer sees the add-ons but cannot add, save or remove", async () => {
    mount(world({ role: "viewer", project: project({ addons: [addon("a1", "Allocation")] }) }), "setup");
    await row("Allocation");
    await screen.findByText("You can view this project.");
    for (const name of ["Add schema", "Save", "Remove Allocation"]) expect(screen.queryByRole("button", { name })).toBeNull();
  });
});

describe("results and start", () => {
  it("AC-15: a switch shows the add-on's fields and asks the API for that add-on", async () => {
    const w = world({ project: project({ addons: [addon("a1", "Allocation")] }) });
    mount(w, "results", "?view=all");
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
    mount(world(), "results", "?view=all");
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
    expect(window.location.hash).toBe("#/argus/projects/esg/results?view=all"); // not back to Prior year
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
    expect(window.location.hash).toBe("#/argus/projects/esg/results?view=all"); // not back to Prior year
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
    mount(world(), "results", "?view=all");
    await screen.findByRole("region", { name: "Results" });
    expect(screen.queryByRole("combobox", { name: "Sector" })).toBeNull();
  });

  it("AC-17: Export CSV downloads the file the server names; with an add-on chosen it asks for that add-on", async () => {
    const saved: string[] = [];
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push(this.download); });
    const w = world({ project: project({ addons: [addon("a1", "Allocation")] }) });
    mount(w, "results", "?view=all");
    fireEvent.click(await screen.findByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saved).toEqual(["esg-results.csv"]));
    fireEvent.click(screen.getByRole("button", { name: "Allocation" }));
    await screen.findByRole("columnheader", { name: /Green share/ });
    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saved).toEqual(["esg-results.csv", "esg-a1-results.csv"]));
    expect(w.calls.filter((c) => c.path === "/api/argus/projects/esg/results.csv").map((c) => c.search)).toEqual(["", "?addon=a1"]);
    click.mockRestore();
  });

  it("argus-project-screens AC-88: the dialog of Start a run offers the main schema and the add-ons, and starts the chosen one", async () => {
    const w = world({ project: project({ addons: [addon("a1", "Allocation")] }) });
    mount(w, "runs");
    fireEvent.click(await screen.findByRole("button", { name: "Start a run" }));
    const select = await screen.findByLabelText("Schema");
    expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(["Main schema", "Allocation"]);
    fireEvent.change(select, { target: { value: "a1" } });
    await waitFor(() => expect(w.calls.some((c) => c.path === "/api/argus/projects/esg/run-plan" && c.search === "?addon=a1")).toBe(true));
    await waitFor(() => expect((screen.getByRole("button", { name: "Start" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/projects/esg/runs?run=run-9"));
    expect(calls(w, "POST", "/api/argus/projects/esg/runs")[0].body).toEqual({ scope: "new", addon_id: "a1" });
  });
});
