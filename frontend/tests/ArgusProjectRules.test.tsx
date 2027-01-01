// Argus projects, slice 4 (spec argus-projects): the checks and review rules, AC-57..61, on the Setup page (spec argus-project-screens).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { rulesChange } from "../src/lib/argusProjects";
import { ArgusProject } from "../src/pages/ArgusProject";
import type { ArgusProfileOverrides, DataPointSchema, FieldDefinition, Project } from "../src/types";
import { answerWrites, never, pressUnanswered } from "./noAnswer";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const NONE = { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null } as ArgusProfileOverrides;

const field = (id: string, name: string, over: Partial<FieldDefinition> = {}): FieldDefinition => ({
  field_id: id, name, description: "", data_type: "number", unit: "t", extraction_instructions: "", required: false, source_doc_types: [], seed_keywords: [], status: "released", version: 1,
  check_config: { min_value: null, max_value: 100, non_negative: false, part_of: null, sum_of: [], sum_tolerance: 0.01, le_of: [], sum_target: null, sum_target_field: null, prior_change_max: 0.5, cross_source_tolerance: 0.01 },
  auto_accept_min: 0.9, rules: [], ...over,
});
const schema = (version: number, fields: FieldDefinition[]): DataPointSchema => ({ schema_id: "esg__s", name: "ESG: Climate", description: "", fields, created_at: "2026-12-21T10:00:00Z", version, release_flag: true });
const project = (over: Partial<Project> = {}): Project => ({ project_id: "esg", name: "ESG", universe: [], document_kinds: [], settings: NONE, setup: SETUP, schema_ref: { schema_id: "esg__s", version: 1 }, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1, ...over });

interface World { project: Project; schemas: Record<number, DataPointSchema>; calls: { method: string; path: string; body?: any }[]; fail?: string; role?: string }
function stub(w: World) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(req ? req.url : String(input), "http://x");
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    const raw = req && method !== "GET" ? await req.clone().text() : init?.body;
    const body = raw ? JSON.parse(String(raw)) : undefined;
    const path = url.pathname;
    w.calls.push({ method, path, body });
    if (path === "/api/me") return json({ user_id: "u1", role: w.role ?? "analyst", name: "Alice" });
    if (path === "/api/argus/projects") return json({ projects: [] });
    if (path === "/api/extraction/schemas") return json([
      { schema_id: "src", version: 3, name: "Climate", release_flag: true, saved_at: "2026-12-01T00:00:00Z", field_count: 2, setup: "own" },
      { schema_id: "src", version: 2, name: "Climate", release_flag: true, saved_at: "2026-11-01T00:00:00Z", field_count: 1, setup: "own" },
      { schema_id: "sch_transition", version: 1, name: "Transition", release_flag: true, saved_at: "2026-12-03T00:00:00Z", field_count: 67, setup: "standard" },
      { schema_id: "sch_ai", version: 1, name: "AI", release_flag: true, saved_at: "2026-12-03T00:00:00Z", field_count: 14, setup: "standard" },
      { schema_id: "sch_sector_kpis", version: 1, name: "Sector KPIs", release_flag: true, saved_at: "2026-12-03T00:00:00Z", field_count: 9, setup: null },
      { schema_id: "src", version: 4, name: "Climate", release_flag: false, saved_at: "2026-12-02T00:00:00Z", field_count: 2, setup: "own" },
      { schema_id: "green-bonds__src", version: 1, name: "Green Bonds: Climate", release_flag: true, saved_at: "2026-12-02T00:00:00Z", field_count: 2, setup: null },
    ]);
    if (path === "/api/extraction/schemas/esg__s") return json(w.schemas[Number(url.searchParams.get("version"))]);
    if (path === "/api/argus/projects/esg/schema" && method === "POST") { w.project = project({ schema_ref: { schema_id: "esg__s", version: 1 }, source_schema_ref: body.from, rev: 2 }); return json(w.project); }
    if (path === "/api/argus/projects/esg/schema/rules" && method === "PUT") {
      if (w.fail) return json({ detail: w.fail }, 422);
      const v = w.project.schema_ref!.version + 1;
      const base = w.schemas[v - 1];
      w.schemas[v] = { ...base, version: v, fields: base.fields.map((f) => ({ ...f, ...(body.fields[f.field_id]?.rules ? { rules: body.fields[f.field_id].rules } : {}), check_config: { ...f.check_config, ...body.fields[f.field_id]?.check_config } })) } as DataPointSchema;
      w.project = { ...w.project, schema_ref: { schema_id: "esg__s", version: v }, rev: w.project.rev + 1 };
      return json(w.project);
    }
    if (path === "/api/argus/projects/esg/review-rules" && method === "PUT") { w.project = { ...w.project, review: body, rev: w.project.rev + 1 }; return json(w.project); }
    if (path === "/api/argus/projects/esg") return json(w.project);
    if (path === "/api/argus/profiles") return json({ profiles: [] });
    return json({});
  }));
}
const world = (over: Partial<World> = {}): World => ({ project: project(), schemas: { 1: schema(1, [field("esg__f1", "Scope 1"), field("esg__f2", "Scope 2")]) }, calls: [], ...over });
const mount = (w: World) => {
  stub(w);
  return render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusProject params={["esg", "setup"]} search="" /></PanelHost></QueryClientProvider>);
};
/** The version the Schema part of Setup names. */
const version = async (n: number) => waitFor(() => expect(screen.getByRole("cell", { name: `Version ${n}` })).toBeTruthy());
const puts = (w: World, suffix: string) => w.calls.filter((c) => c.method === "PUT" && c.path.endsWith(suffix));

afterEach(() => {
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("the checks and review rules on Setup", () => {
  it("AC-57: without a schema, pick a released version and Copy schema; the page then shows version 1 and a row per field", async () => {
    const w = world({ project: project({ schema_ref: null }) });
    mount(w);
    await screen.findByText("Copy a schema first.");
    const copy = screen.getByRole("button", { name: "Copy schema" }) as HTMLButtonElement;
    expect(copy.disabled).toBe(true);
    const select = await screen.findByLabelText("Released schema version");
    await waitFor(() => expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(["Choose a schema", "Transition, version 1, 67 fields", "AI, version 1, 14 fields", "Climate, version 3, 2 fields"])); // not the draft version 4, the older version 2, another project's copy or a shipped schema outside the nine
    expect([...select.querySelectorAll("optgroup")].map((g) => [g.label, g.children.length])).toEqual([["Standard", 2], ["Own", 1]]);
    fireEvent.change(select, { target: { value: "src@3" } });
    fireEvent.click(copy);
    await version(1);
    expect(w.calls.find((c) => c.method === "POST" && c.path === "/api/argus/projects/esg/schema")?.body).toEqual({ from: { schema_id: "src", version: 3 } });
    const table = await screen.findByRole("region", { name: "Checks per field" });
    expect(within(table).getAllByRole("rowheader").map((h) => h.textContent)).toEqual(["Scope 1, t", "Scope 2, t"]);
  });

  it("AC-58: a changed maximum is saved as that key alone and shown again as version 2", async () => {
    const w = world();
    mount(w);
    const max = (await screen.findByLabelText("Maximum for Scope 1")) as HTMLInputElement;
    expect(max.value).toBe("100");
    const save = screen.getByRole("button", { name: "Save" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(max, { target: { value: "80" } });
    fireEvent.click(save);
    await version(2);
    expect(puts(w, "/schema/rules")[0].body).toEqual({ fields: { esg__f1: { check_config: { max_value: 80 } } } });
    await waitFor(() => expect((screen.getByLabelText("Maximum for Scope 1") as HTMLInputElement).value).toBe("80"));
  });

  it("AC-58: an emptied minimum or maximum clears the key", async () => {
    const w = world();
    mount(w);
    fireEvent.change(await screen.findByLabelText("Maximum for Scope 2"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(puts(w, "/schema/rules")).toHaveLength(1));
    expect(puts(w, "/schema/rules")[0].body).toEqual({ fields: { esg__f2: { check_config: { max_value: null } } } });
  });

  it("AC-59: a rule added with the rule editor is saved with its field and shown after the save as version 3", async () => {
    const w = world({ project: project({ schema_ref: { schema_id: "esg__s", version: 2 } }), schemas: { 2: schema(2, [field("esg__f1", "Scope 1"), field("esg__f2", "Scope 2")]) } });
    mount(w);
    await version(2);
    fireEvent.click(await screen.findByRole("button", { name: "+ Add a rule" }));
    fireEvent.change(screen.getByLabelText("Condition 1 field"), { target: { value: "esg__f2" } });
    fireEvent.change(screen.getByLabelText("Condition 1 value"), { target: { value: "5" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[1]); // the rule's own
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await version(3);
    const sent = puts(w, "/schema/rules")[0].body.fields;
    expect(Object.keys(sent)).toEqual(["esg__f1"]);
    expect(sent.esg__f1.rules).toHaveLength(1);
    expect(sent.esg__f1.rules[0]).toMatchObject({ kind: "threshold", conditions: [{ field: "esg__f2", op: ">=", value: 5 }] });
    expect(await screen.findByText(/Scope 2/, { selector: ".rules-sentence" })).toBeTruthy();
  });

  it("AC-60: the server's message shows and the rules version stays", async () => {
    const w = world({ fail: "esg__f1: part_of names esg__zz, which the schema does not have." });
    mount(w);
    fireEvent.change(await screen.findByLabelText("Minimum for Scope 1"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect((await screen.findByRole("alert")).textContent).toContain("part_of names esg__zz, which the schema does not have.");
    await version(1);
    expect((screen.getByLabelText("Minimum for Scope 1") as HTMLInputElement).value).toBe("2"); // the edit is still there to fix
  });

  it("a viewer sees the rules but cannot add, edit, drop or save", async () => {
    const w = world({ role: "viewer", schemas: { 1: schema(1, [field("esg__f1", "Scope 1", { rules: [{ rule_id: "r1", when: null, kind: "threshold", conditions: [{ field: "esg__f1", op: ">=", value: 0 }] }] })]) } });
    mount(w);
    await version(1);
    for (const name of ["+ Add a rule", "Edit", "Drop"]) await waitFor(() => expect(screen.queryByRole("button", { name })).toBeNull());
    expect((screen.getByLabelText("Maximum for Scope 1") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("AC-61: the sample percentage and the always-reviewed fields are saved as the review rules and shown again", async () => {
    const w = world();
    mount(w);
    const sample = (await screen.findByLabelText("Sample of automatically accepted values")) as HTMLInputElement;
    fireEvent.change(sample, { target: { value: "5" } });
    const group = screen.getByRole("group", { name: "Fields that are always reviewed" });
    fireEvent.click(within(group).getByRole("button", { name: "Scope 2" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(puts(w, "/review-rules")).toHaveLength(1));
    expect(puts(w, "/review-rules")[0].body).toEqual({ sample_pct: 5, always_review_fields: ["esg__f2"] });
    expect(puts(w, "/schema/rules")).toHaveLength(0); // no field changed
    await screen.findByText("Saved.");
    expect((screen.getByLabelText("Sample of automatically accepted values") as HTMLInputElement).value).toBe("5");
    expect(within(screen.getByRole("group", { name: "Fields that are always reviewed" })).getByRole("button", { name: "Scope 2" }).getAttribute("aria-pressed")).toBe("true");
    await version(1);
  });
});

describe("rulesChange", () => {
  it("lists only what differs, per field", () => {
    const a = schema(1, [field("f1", "A"), field("f2", "B")]);
    expect(rulesChange(a, a)).toEqual({});
    const b = { ...a, fields: [{ ...a.fields[0], auto_accept_min: 0.5, check_config: { ...a.fields[0].check_config!, non_negative: true } }, a.fields[1]] };
    expect(rulesChange(a, b)).toEqual({ f1: { check_config: { non_negative: true }, auto_accept_min: 0.5 } });
  });
});

it("says after 30 s that saving the checks got no answer, and keeps what was typed (spec recheck-findings, AC-13)", async () => {
  mount(world());
  const max = (await screen.findByLabelText("Maximum for Scope 1")) as HTMLInputElement;
  fireEvent.change(max, { target: { value: "80" } });
  answerWrites(/schema\/rules$/, never);
  await pressUnanswered(() => screen.getByRole("button", { name: "Save" }));
  expect(max.value).toBe("80");
});
