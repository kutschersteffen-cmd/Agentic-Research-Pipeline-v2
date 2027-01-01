// The Extraction Profile step of an Argus flow: choose a schema and read what it extracts. Schemas are made and changed in the Schema Workbench.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { flowRulesApi } from "../src/lib/argusFlowRules";
import { savedApi } from "../src/lib/argusSaved";
import { typedApi } from "../src/api/typedClient";
import { renderWithQuery } from "./withQuery";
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

function profileStep(f: ArgusFlow = flow(), schema: DataPointSchema | null = V1, saved: unknown[] = SAVED, profiles: unknown[] = []) {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(f);
  vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
  vi.spyOn(api, "listSchemas").mockResolvedValue(saved as never);
  vi.spyOn(api, "listArgusProfiles").mockResolvedValue([{ name: "Standard", default: true, settings }] as never);
  vi.spyOn(api, "getExtractionPipeline").mockResolvedValue({ modes: {} } as never);
  const get = vi.spyOn(api, "getSchema");
  if (schema) get.mockResolvedValue(schema);
  else get.mockRejectedValue(new Error("404: Schema not found"));
  vi.spyOn(typedApi, "GET").mockImplementation((async (path: string) => ({ data: path.endsWith("extraction-profiles") ? profiles : { normal: { parser: "docling", search: "words_and_meaning", reranker: "off", rerank_candidates: 30 } }, response: new Response() })) as never);
  renderWithQuery(<ArgusSchema flow={f} busy={false} act={((fn: () => Promise<unknown>) => void fn()) as never} />);
  return { patch };
}

describe("the Profile step", () => {
  it("shows the schema's fields and the settings, without an Ask box", async () => {
    profileStep();
    expect((await screen.findByRole("table", { name: "Fields to extract" })).textContent).toContain("Total capex");
    expect(screen.getAllByRole("group").filter((g) => g.tagName === "DETAILS").map((g) => [g.getAttribute("aria-label"), (g as HTMLDetailsElement).open])).toEqual([["Schema", true], ["Settings", false], ["Rules", false]]);
    expect(screen.queryByRole("region", { name: "Ask ARP" })).toBeNull();
  });

  it("a saved profile is chosen above the three parts and put on the extraction", async () => {
    profileStep(flow(), V1, SAVED, [{ name: "Strict" }]);
    const use = vi.spyOn(savedApi, "useProfile").mockResolvedValue(flow());
    fireEvent.change(await screen.findByLabelText("Saved profile"), { target: { value: "Strict" } });
    fireEvent.click(screen.getByRole("button", { name: "Use profile" }));
    expect(use).toHaveBeenCalledWith("f1", "Strict");
  });

  it("choosing a saved schema stores it on the flow", async () => {
    const { patch } = profileStep(flow({ schema_choice: null }));
    expect(screen.getByText("Choose a schema. Its fields are listed here.")).toBeTruthy();
    const select = (await screen.findByLabelText("Saved schema")) as HTMLSelectElement;
    const water = [...select.options].find((o) => o.textContent === "Water v3, 4 fields")!;
    fireEvent.change(select, { target: { value: water.value } });
    await waitFor(() => expect(patch).toHaveBeenCalledWith("f1", expect.objectContaining({ schema_choice: expect.objectContaining({ schema_id: "sch2", version: 3 }) })));
  });

  it("offers a saved schema only: no template, no description, no editing; the schema opens in a window", async () => {
    profileStep();
    await screen.findByRole("table", { name: "Fields to extract" });
    expect(screen.queryByLabelText("Template")).toBeNull();
    expect(screen.queryByLabelText("What should be extracted?")).toBeNull();
    for (const name of ["Add field", "Edit as v2", "Release", "Draft fields"]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.getByRole("link", { name: "New schema" }).getAttribute("href")).toBe("#/transition/workbench/new");
    fireEvent.click(screen.getByRole("button", { name: "Open this schema" }));
    expect(within(await screen.findByRole("dialog")).getByRole("link", { name: "Open in Schema Workbench" }).getAttribute("href")).toBe("#/transition/workbench/sch1");
  });

  it("shows each field as the Schema Workbench defines it: whose and which value, what counts, words, where to look, checks", async () => {
    const full = {
      ...field("Green capex"), description: "Capex for clean assets.", seed_keywords: ["capex", "taxonomy"], whose: "part", part: "The wind business", value_kind: "target",
      document_routing: { doc_types: ["annual_report"], sections: ["Investments"] }, applicability_rules: { sector_codes: ["35"], countries: ["DE"], regimes: [] },
      check_config: { non_negative: true, max_value: 100, part_of: "fld_Total capex" },
    };
    profileStep(flow(), { ...V1, fields: [...V1.fields, full] } as never);
    const row = (await screen.findByText("Green capex", { selector: ".xbrl-name" })).closest("tr")!;
    for (const text of ["Capex for clean assets.", "Find it.", "capex, taxonomy", "A part: The wind business", "Target", "Annual report", "Investments", "Electricity, gas and heat supply; DE", "Not negative.", "At most 100.", "Part of Total capex."])
      expect(row.textContent).toContain(text);
    const plain = screen.getByText("Total capex", { selector: ".xbrl-name" }).closest("tr")!;
    expect(plain.textContent).toContain("All companies");
  });

  it("keeps the version the study was set up with, and says a newer one exists", async () => {
    profileStep(flow({ schema_choice: { ...CHOSEN, schema_id: "sch2", version: 2 } as never }), { ...V1, schema_id: "sch2", name: "Water", version: 2 } as never);
    expect(await screen.findByRole("option", { name: "Water v2, not the newest version" })).toBeTruthy();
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

  it("names the app's real value where a setting is left open, never \"App setting\"", async () => {
    profileStep();
    const settingsPart = within(await screen.findByRole("group", { name: "Settings" }));
    const reader = (await settingsPart.findByLabelText("PDF reader")) as HTMLSelectElement;
    await waitFor(() => expect(reader.selectedOptions[0].textContent).toBe("Docling (default)"));
    expect((settingsPart.getByLabelText("Passages the reranker sees") as HTMLSelectElement).selectedOptions[0].textContent).toBe("30 (default)");
    expect(document.body.textContent).not.toContain("App setting");
  });

  it("changes the rules for this extraction only, on Save, and can go back to the schema's", async () => {
    profileStep(flow({ field_rules: { "fld_Total capex": { check_config: { min_value: 1 } } }, review_rules: null } as never));
    const save = vi.spyOn(flowRulesApi, "save").mockResolvedValue(flow());
    const rules = await screen.findByRole("group", { name: "Rules" });
    await within(rules).findByLabelText("Maximum for Total capex");
    expect(rules.querySelector("summary")!.textContent).toContain("1 field changed for this extraction");
    expect((within(rules).getByLabelText("Minimum for Total capex") as HTMLInputElement).value).toBe("1");
    const button = within(rules).getByText("Save rules") as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.change(within(rules).getByLabelText("Maximum for Total capex"), { target: { value: "80" } });
    expect(rules.querySelector("summary")!.textContent).toContain("not saved yet");
    fireEvent.click(button);
    await waitFor(() => expect(save).toHaveBeenCalledWith("f1", { "fld_Total capex": { check_config: { min_value: 1, max_value: 80 } } }, { sample_pct: 0, always_review_fields: [] }));
    fireEvent.click(within(rules).getByText("Back to the schema's rules"));
    await waitFor(() => expect(save).toHaveBeenLastCalledWith("f1", {}, { sample_pct: 0, always_review_fields: [] }));
  });

  it("saves typed rules when the page is left, as the settings save themselves", async () => {
    profileStep();
    const save = vi.spyOn(flowRulesApi, "save").mockResolvedValue(flow());
    const rules = await screen.findByRole("group", { name: "Rules" });
    fireEvent.change(await within(rules).findByLabelText("Maximum for Total capex"), { target: { value: "80" } });
    cleanup();
    expect(save).toHaveBeenCalledWith("f1", { "fld_Total capex": { check_config: { max_value: 80 } } }, { sample_pct: 0, always_review_fields: [] });
  });

  it("a started extraction shows the rules it uses, to read only", async () => {
    profileStep(flow({ run_id: "R" }));
    const rules = await screen.findByRole("group", { name: "Rules" });
    expect(((await within(rules).findByLabelText("Maximum for Total capex")) as HTMLInputElement).disabled).toBe(true);
    expect(within(rules).queryByText("Save rules")).toBeNull();
  });

  it("says when rules went with the earlier schema", async () => {
    profileStep(flow({ field_rules: { "fld_Total capex": { auto_accept_min: 0.5 } } } as never)).patch.mockResolvedValue(flow({ field_rules: {} } as never));
    const select = (await screen.findByLabelText("Saved schema")) as HTMLSelectElement;
    fireEvent.change(select, { target: { value: [...select.options].find((o) => o.textContent?.startsWith("Water"))!.value } });
    expect(await screen.findByText("The rules you changed for 1 field belong to the earlier schema and were removed.")).toBeTruthy();
  });

  it("shows a project's rules to read only, with the way to change them", async () => {
    profileStep(flow({ project_id: "esg", project_review: { sample_pct: 10, always_review_fields: [] } } as never));
    const rules = await screen.findByRole("group", { name: "Rules" });
    expect(((await within(rules).findByLabelText("Maximum for Total capex")) as HTMLInputElement).disabled).toBe(true);
    expect(within(rules).getByText("Change them in the project").getAttribute("href")).toBe("#/argus/projects/esg/setup");
    expect(within(rules).queryByText("Save rules")).toBeNull();
    expect(rules.querySelector("summary")!.textContent).toContain("As in the project\u200310% of accepted values reviewed");
  });
});
