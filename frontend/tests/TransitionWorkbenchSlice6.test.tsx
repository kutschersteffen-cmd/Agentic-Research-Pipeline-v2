// Transition Intel workbench, slice 6: Extraction Schemas against a stubbed API, plus the schema helpers in
// lib/transitionScorecard.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { schemaErrors, type StudioSchema } from "../src/lib/transitionScorecard";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const INDICATORS = [
  { id: "tp_a_ambition_4", identifier: "A_ambition_4", category: "target", classification: "walk", data_type: "boolean", status: "bundled", has_bundled: true },
  { id: "tp_g_1", identifier: "G_1", category: "governance", classification: "talk", data_type: "boolean", status: "bundled", has_bundled: true },
];

let role = "analyst";
const bodies: Record<string, unknown> = {};
const calls: string[] = [];

function renderAt(path: string) {
  setToken(`t_${role}_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <AppEntry />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  role = "analyst";
  calls.length = 0;
  for (const k of Object.keys(bodies)) delete bodies[k];
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.open = true; };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.open = false; };
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input);
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    const text = input instanceof Request ? await input.clone().text() : init?.body ? String(init.body) : "";
    const body = text ? JSON.parse(text) : null;
    calls.push(`${method} ${u.replace(/^https?:\/\/[^/]+/, "")}`);
    if (u.includes("/api/me")) return json({ user_id: role + "1", name: role, role });
    if (u.includes("/api/waiting")) return json({ total: 0, by_type: {} });
    if (u.includes("/api/runs")) return json({ runs: [] });
    if (u.endsWith("/indicators")) return json(INDICATORS);
    if (u.endsWith("/analysis")) return json({ tiles: {}, sectors: [], companies: [{ issuer_ref: "iss_g", company: "Gamma" }, { issuer_ref: "iss_a", company: "Alpha SA" }] });
    if (u.endsWith("/detail")) return json({ issuer_ref: u.includes("iss_g") ? "iss_g" : "iss_a", walk_talk_indicators: [{ id: "tp_a_ambition_4", answer: true }, { id: "tp_g_1", answer: null }] });
    if (u.endsWith("/schemas/compose")) {
      return json({ schema_id: "sch_ti_climate_transition", name: "Transition Intel: Climate", description: "", version: 1, release_flag: false, fields: [
        { field_id: "tp_a_ambition_4", name: "A_ambition_4", description: "Net zero?", data_type: "boolean", required: false, extraction_instructions: "", seed_keywords: [], source_doc_types: [], xbrl_tags: [], auto_accept_min: 0.9, high_risk: true, rules: [] },
        { field_id: "tc_capex", name: "Capex", description: "Low-carbon capex", data_type: "percentage", required: false, extraction_instructions: "", seed_keywords: [], source_doc_types: [], xbrl_tags: [], auto_accept_min: 0.9, high_risk: false, rules: [] },
      ] });
    }
    if (u.endsWith("/api/extraction/schemas") && method === "POST") { bodies.registry = body; return json({ ...body, version: 2 }); }
    if (u.endsWith("/schemas/publish-preset")) { bodies.publish = body; return json({ preset_id: body.schema_id, registry_version: 3, schema: body }, 201); }
    if (u.endsWith("/api/argus/flows") && method === "POST") return json({ flow_id: "flw_9" }, 201);
    if (u.endsWith("/api/argus/flows/flw_9") && method === "PATCH") { bodies.flow = body; return json({ flow_id: "flw_9" }); }
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("Extraction Schemas", () => {
  it("flags derived_rule on a number field inline and disables publishing", async () => {
    renderAt("/transition/schemas");
    fireEvent.click(await screen.findByRole("button", { name: "tc_capex" }));
    fireEvent.change(screen.getByLabelText("data_type"), { target: { value: "number" } });
    fireEvent.change(screen.getByLabelText("derived_rule"), { target: { value: "all_of" } });
    fireEvent.change(screen.getByLabelText("derived from (boolean field_ids)"), { target: { value: "tp_a_ambition_4" } });
    fireEvent.blur(screen.getByLabelText("derived from (boolean field_ids)"));
    expect(await screen.findAllByText("derived_rule needs a boolean field")).toHaveLength(2); // atop the field and under the derived_rule select
    for (const name of ["Publish as Argus Preset", "Save & Launch Argus Extraction Flow", "Save to Schema Registry"]) {
      expect(screen.getByRole("button", { name })).toHaveProperty("disabled", true);
    }
  });

  it("publishes and opens a new Argus flow on that schema", async () => {
    renderAt("/transition/schemas");
    const id = await screen.findByLabelText("schema_id");
    fireEvent.change(id, { target: { value: "sch_ti_custom_1" } });
    fireEvent.click(screen.getByRole("button", { name: "Save & Launch Argus Extraction Flow" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/flw_9/1"));
    expect((bodies.publish as StudioSchema).schema_id).toBe("sch_ti_custom_1");
    expect(bodies.flow).toEqual({ schema_choice: { kind: "schema", schema_id: "sch_ti_custom_1", version: 3, profile: null } });
  });
  it("keeps the edited field open while its field_id is renamed onto another id's prefix", async () => {
    renderAt("/transition/schemas");
    fireEvent.click(await screen.findByRole("button", { name: "tc_capex" }));
    const id = screen.getByLabelText("field_id");
    fireEvent.change(id, { target: { value: "tp_a_ambition_4" } });
    expect(screen.getByLabelText("name")).toHaveProperty("value", "Capex");
    expect(screen.getAllByText("tp_a_ambition_4: field_id repeats").length).toBeGreaterThan(0);
  });
});

describe("helpers", () => {
  it("validates a schema as DataPointSchema does", () => {
    const f = (over: Record<string, unknown>) => ({ field_id: "a", name: "A", description: "", data_type: "boolean", required: false, extraction_instructions: "", seed_keywords: [], source_doc_types: [], xbrl_tags: [], auto_accept_min: 0.9, high_risk: false, ...over });
    const s = (fields: unknown[], schema_id = "sch_x") => ({ schema_id, name: "S", description: "", version: 1, release_flag: false, fields }) as StudioSchema;
    expect(schemaErrors(s([f({})]))).toEqual({});
    expect(schemaErrors(s([f({})], "sch_green_lowcarbon"))[""]).toEqual(["preset id sch_green_lowcarbon is bundled"]);
    expect(schemaErrors(s([f({}), f({ field_id: "b", derived_rule: { all_of: ["a", "c"], any_of: [], min_true: 3 } })])).b).toEqual([
      "min_true must be between 1 and 2", "derived_rule names unknown or self field_id c"]);
    expect(schemaErrors(s([f({ derived_rule: { all_of: [], any_of: [], min_true: null } })])).a).toEqual(["derived_rule: list the boolean field_ids it is derived from"]);
    expect(schemaErrors(s([f({ data_type: "number" }), f({ field_id: "b", derived_rule: { all_of: ["a"], any_of: [], min_true: null } })])).b).toEqual(["derived_rule input a is not a boolean field"]);
    expect(schemaErrors(s([f({ data_type: "enum" }), f({})])).a).toEqual(["a: field_id repeats", "an enum field needs allowed_values"]);
  });
});

describe("editing every part", () => {
  it("edits a schema field's whole specification and saves it to the registry", async () => {
    renderAt("/transition/schemas");
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "My schema" } });
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "For the demo" } });
    fireEvent.change(screen.getByLabelText("Version"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("Find a field"), { target: { value: "capex" } });
    expect(screen.queryByRole("button", { name: "tp_a_ambition_4" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Find a field"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "tc_capex" }));
    const text = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
    const list = (label: string | RegExp, value: string) => { const el = screen.getByLabelText(label); fireEvent.focus(el); fireEvent.change(el, { target: { value } }); fireEvent.blur(el); };
    text("name", "Capex share");
    text("unit", "%");
    fireEvent.click(screen.getByLabelText("required"));
    text("description", "Low-carbon capex share");
    text("extraction_instructions", "Use the capex table");
    list("seed_keywords", "capex, green");
    fireEvent.click(screen.getByLabelText("10-K"));
    list("document_routing.sections", "Capital expenditure");
    fireEvent.click(screen.getByLabelText("document_routing.fallback"));
    list("xbrl_tags", "us-gaap:Capex");
    list("sector_codes (ISIC Rev.4 prefixes)", "35");
    list("countries (ISO-2)", "DE");
    list("regimes (CSRD, SEC, ISSB)", "CSRD");
    text("min_value", "0");
    text("max_value", "100");
    text("prior_change_max", "0.3");
    text("cross_source_tolerance", "0.02");
    fireEvent.click(screen.getByLabelText("non_negative"));
    text("part_of", "tc_total");
    list("sum_of", "a, b");
    list("ratio_of (numerator, denominator)", "a, b");
    text("auto_accept_min", "0.8");
    fireEvent.click(screen.getByLabelText("high_risk"));
    text("status", "released");
    text("effective_from", "2026-01-01");
    text("planned_field_id", "tc_capex_planned");
    text(/^rules/, "not json");
    expect(screen.getByText("Rules must be a JSON list; the last valid list is kept.")).toBeTruthy();
    text(/^rules/, "[]");
    text("data_type", "enum");
    list("allowed_values (comma-separated)", "low, high");
    fireEvent.click(screen.getByLabelText(/Register as Argus preset/));
    fireEvent.click(screen.getByRole("button", { name: "Save to Schema Registry" }));
    expect(await screen.findByText(/Saved sch_ti_climate_transition v2 to the schema registry/)).toBeTruthy();
    const saved = (bodies.registry as StudioSchema);
    expect([saved.name, saved.description, saved.version]).toEqual(["My schema", "For the demo", 2]);
    const f = saved.fields[1];
    expect(f).toMatchObject({
      name: "Capex share", unit: "%", required: true, data_type: "enum", allowed_values: ["low", "high"], seed_keywords: ["capex", "green"],
      source_doc_types: ["10-K"], document_routing: { sections: ["Capital expenditure"], fallback: false }, xbrl_tags: ["us-gaap:Capex"],
      applicability_rules: { sector_codes: ["35"], countries: ["DE"], regimes: ["CSRD"] }, auto_accept_min: 0.8, high_risk: true, status: "released",
      effective_from: "2026-01-01", planned_field_id: "tc_capex_planned", rules: [],
    });
    expect(f.check_config).toMatchObject({ min_value: 0, max_value: 100, prior_change_max: 0.3, cross_source_tolerance: 0.02, non_negative: true, part_of: "tc_total", sum_of: ["a", "b"], ratio_of: ["a", "b"] });
    fireEvent.click(screen.getByRole("button", { name: "Publish as Argus Preset" }));
    expect(await screen.findByText(/as an Argus preset/)).toBeTruthy();
  });

  it("adds, derives with min_true and removes fields", async () => {
    renderAt("/transition/schemas");
    fireEvent.click(await screen.findByRole("button", { name: "+ Add Custom Field" }));
    expect(screen.getByLabelText("field_id")).toHaveProperty("value", "ti_custom_3");
    fireEvent.change(screen.getByLabelText("name"), { target: { value: "Derived" } });
    fireEvent.change(screen.getByLabelText("derived_rule"), { target: { value: "min_true" } });
    const from = screen.getByLabelText("derived from (boolean field_ids)");
    fireEvent.focus(from); fireEvent.change(from, { target: { value: "tp_a_ambition_4" } }); fireEvent.blur(from);
    fireEvent.change(screen.getByLabelText("min_true"), { target: { value: "2" } });
    expect(screen.getAllByText("min_true must be between 1 and 1").length).toBeGreaterThan(0);
    fireEvent.change(screen.getByLabelText("derived_rule"), { target: { value: "any_of" } });
    expect(screen.queryAllByText("min_true must be between 1 and 1")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Remove field" }));
    expect(screen.getByLabelText("field_id")).toHaveProperty("value", "tc_capex");
  });
});
