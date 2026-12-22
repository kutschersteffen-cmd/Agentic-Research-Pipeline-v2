// The Extraction Profile step of an Argus flow: choose a schema and read what it extracts. Schemas are made and changed in the Schema Workbench.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import { ArgusSchema } from "../src/pages/ArgusSchema";
import type { ArgusFlow, DataPointSchema } from "../src/types";

const settings = { mode: "normal", passages_per_field: 8, batch_size: 0, send_below_score: 0.6, model: null, ocr: "auto", cost_limit_usd: 25, run_review: true };
const field = (name: string) => ({ field_id: `fld_${name}`, name, description: "", data_type: "number", unit: "EUR m", extraction_instructions: "Find it.", required: true, source_doc_types: [], seed_keywords: [] });
const V1 = { schema_id: "sch1", name: "Capex", description: "", fields: [field("Total capex")], created_at: "2026-12-01", version: 1, release_flag: false } as unknown as DataPointSchema;
const CHOSEN = { kind: "schema", schema_id: "sch1", version: 1, profile: null, pinned: false };
const SAVED = [
  { schema_id: "sch1", name: "Capex", version: 1, release_flag: false, field_count: 1, created_at: "2026-12-01" },
  { schema_id: "sch2", name: "Water", version: 3, release_flag: true, field_count: 4, created_at: "2026-12-02" },
];
const flow = (over: Partial<ArgusFlow> = {}) => ({
  flow_id: "f1", step: 3, companies: [{ company_id: "c1", name: "Acme" }], files: [{ company_id: "c1", state: "kept", content_key: "k" }], repeat: {}, repeat_rows: [], schema_choice: CHOSEN,
  settings: { mode: "normal", batch: false, evidence_passages: null, profile: null, overrides: {} }, ...over,
}) as unknown as ArgusFlow;

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function profileStep(f: ArgusFlow = flow(), schema: DataPointSchema | null = V1, saved: unknown[] = SAVED) {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(f);
  vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
  vi.spyOn(api, "listSchemas").mockResolvedValue(saved as never);
  vi.spyOn(api, "listArgusProfiles").mockResolvedValue([{ name: "Standard", default: true, settings }] as never);
  vi.spyOn(api, "getExtractionPipeline").mockResolvedValue({ modes: {} } as never);
  const get = vi.spyOn(api, "getSchema");
  if (schema) get.mockResolvedValue(schema);
  else get.mockRejectedValue(new Error("404: Schema not found"));
  render(<ArgusSchema flow={f} busy={false} act={((fn: () => Promise<unknown>) => void fn()) as never} />);
  return { patch };
}

describe("the Profile step", () => {
  it("shows the schema's fields and the settings, without an Ask box", async () => {
    profileStep();
    expect((await screen.findByRole("table", { name: "Fields to extract" })).textContent).toContain("Total capex");
    expect(screen.getByRole("complementary", { name: "Settings" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Ask ARP" })).toBeNull();
  });

  it("choosing a saved schema stores it on the flow", async () => {
    const { patch } = profileStep(flow({ schema_choice: null }));
    expect(screen.getByText("Choose a schema. Its fields are listed here.")).toBeTruthy();
    const select = (await screen.findByLabelText("Saved schema")) as HTMLSelectElement;
    const water = [...select.options].find((o) => o.textContent === "Water v3 · 4 fields")!;
    fireEvent.change(select, { target: { value: water.value } });
    await waitFor(() => expect(patch).toHaveBeenCalledWith("f1", expect.objectContaining({ schema_choice: expect.objectContaining({ schema_id: "sch2", version: 3 }) })));
  });

  it("offers a saved schema only: no template, no description, no editing; the Schema Workbench is one link away", async () => {
    profileStep();
    await screen.findByRole("table", { name: "Fields to extract" });
    expect(screen.queryByLabelText("Template")).toBeNull();
    expect(screen.queryByLabelText("What should be extracted?")).toBeNull();
    for (const name of ["Add field", "Edit as v2", "Release", "Draft fields"]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.getByRole("link", { name: "Create a new schema" }).getAttribute("href")).toBe("#/definitions/extraction");
    expect(screen.getByRole("link", { name: "Open this schema in Schema Workbench" }).getAttribute("href")).toBe("#/definitions/extraction/sch1");
  });

  it("shows each field as the Schema Workbench defines it: instructions, keywords, queries, where to look, checks", async () => {
    const full = {
      ...field("Green capex"), description: "Capex for clean assets.", seed_keywords: ["capex", "taxonomy"], search_queries: ["green capex 2025"],
      document_routing: { doc_types: ["annual_report"], sections: ["Investments"] }, applicability_rules: { sector_codes: ["35"], countries: ["DE"], regimes: [] },
      check_config: { non_negative: true, max_value: 100, part_of: "fld_Total capex" },
    };
    profileStep(flow(), { ...V1, fields: [...V1.fields, full] } as never);
    const row = (await screen.findByText("Green capex")).closest("tr")!;
    for (const text of ["Capex for clean assets.", "Find it.", "capex, taxonomy", "green capex 2025", "Annual report", "Investments", "Electricity, gas, steam and air conditioning supply; DE", "Not negative.", "At most 100.", "Part of Total capex."])
      expect(row.textContent).toContain(text);
    const plain = screen.getByText("Total capex", { selector: ".xbrl-name" }).closest("tr")!;
    expect(plain.textContent).toContain("All companies");
  });

  it("keeps the version the study was set up with, and says a newer one exists", async () => {
    profileStep(flow({ schema_choice: { ...CHOSEN, schema_id: "sch2", version: 2 } as never }), { ...V1, schema_id: "sch2", name: "Water", version: 2 } as never);
    expect(await screen.findByRole("option", { name: "Water v2 · not the newest version" })).toBeTruthy();
  });

  it("says so when the chosen schema is gone", async () => {
    profileStep(flow(), null);
    expect(await screen.findByText("The schema chosen earlier no longer exists. Choose another.")).toBeTruthy();
  });

  it("sends you to the Schema Workbench when there is no schema yet", async () => {
    profileStep(flow({ schema_choice: null }), V1, []);
    expect(await screen.findByText("No schema yet. Create the first one in the Schema Workbench.")).toBeTruthy();
    expect(screen.queryByLabelText("Saved schema")).toBeNull();
  });
});
