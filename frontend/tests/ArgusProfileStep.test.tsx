// The Profile step of an Argus flow: choose what to extract, change its fields, save and release them.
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
  sessionStorage.clear(); // an unsaved draft is kept per flow in the tab
});

function profileStep(f: ArgusFlow = flow()) {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(f);
  vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
  vi.spyOn(api, "listSchemas").mockResolvedValue(SAVED as never);
  vi.spyOn(api, "listPresets").mockResolvedValue([{ preset_id: "p1", name: "Green Bonds", field_count: 5 }] as never);
  vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role: "approver" } as never);
  vi.spyOn(api, "getTransitionPlanIndicators").mockResolvedValue([] as never);
  vi.spyOn(api, "listArgusProfiles").mockResolvedValue([{ name: "Standard", default: true, settings }] as never);
  vi.spyOn(api, "getExtractionPipeline").mockResolvedValue({ modes: {} } as never);
  vi.spyOn(api, "getSchema").mockResolvedValue(V1);
  vi.spyOn(api, "suggestRules").mockResolvedValue({ rules: [], helper_fields: [] } as never);
  const register = vi.spyOn(api, "registerSchema").mockImplementation(async (s) => ({ ...s, version: 2 }) as never);
  const onReleased = vi.fn();
  render(<ArgusSchema flow={f} busy={false} act={((fn: () => Promise<unknown>) => void fn()) as never} onReleased={onReleased} />);
  return { patch, register, onReleased };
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
    expect(screen.getByText(/Choose a saved schema or a template/)).toBeTruthy();
    const select = (await screen.findByLabelText("Saved schema")) as HTMLSelectElement;
    const water = [...select.options].find((o) => o.textContent === "Water v3 · 4 fields")!;
    fireEvent.change(select, { target: { value: water.value } });
    await waitFor(() => expect(patch).toHaveBeenCalledWith("f1", expect.objectContaining({ schema_choice: expect.objectContaining({ schema_id: "sch2", version: 3 }) })));
  });

  it("choosing a template installs it and stores the installed schema", async () => {
    const install = vi.spyOn(api, "installPreset").mockResolvedValue({ schema_id: "sch_p1", version: 1 } as never);
    const { patch } = profileStep(flow({ schema_choice: null }));
    await screen.findByRole("option", { name: /Green Bonds/ });
    fireEvent.change(screen.getByLabelText("Template"), { target: { value: "p:p1" } });
    await waitFor(() => expect(patch).toHaveBeenCalledWith("f1", expect.objectContaining({ schema_choice: expect.objectContaining({ schema_id: "sch_p1" }) })));
    expect(install).toHaveBeenCalledWith("p1");
  });

  it("Add field saves nothing until Save as v2, which keeps the named fields only", async () => {
    const { register } = profileStep();
    await screen.findByRole("table", { name: "Fields to extract" });
    fireEvent.click(screen.getByRole("button", { name: "Add field" }));
    fireEvent.change(await screen.findByLabelText("Field 2 name"), { target: { value: "Grid capex" } });
    fireEvent.click(screen.getByRole("button", { name: "Add field" })); // left blank
    expect(register).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Save as v2" }));
    await waitFor(() => expect(register).toHaveBeenCalledTimes(1));
    expect((register.mock.calls[0][0] as DataPointSchema).fields.map((f) => f.name)).toEqual(["Total capex", "Grid capex"]);
  });

  it("Cancel drops the unsaved fields", async () => {
    const { register } = profileStep();
    fireEvent.click(await screen.findByRole("button", { name: "Edit as v2" }));
    expect(screen.getByRole("heading", { name: /not saved/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(await screen.findByRole("table", { name: "Fields to extract" })).toBeTruthy();
    expect(register).not.toHaveBeenCalled();
  });

  it("Draft fields turns the description into an unsaved draft and asks for its rules", async () => {
    const drafted = { ...V1, schema_id: "sch_new", name: "Drafted", fields: [field("Green capex")] };
    const draft = vi.spyOn(api, "draftSchema").mockResolvedValue(drafted as never);
    const { register } = profileStep(flow({ schema_choice: null }));
    fireEvent.change(screen.getByLabelText("What should be extracted?"), { target: { value: "green capex" } });
    fireEvent.click(screen.getByRole("button", { name: "Draft fields" }));
    expect(((await screen.findByLabelText("Field 1 name")) as HTMLInputElement).value).toBe("Green capex");
    expect(draft).toHaveBeenCalledWith("green capex");
    await waitFor(() => expect(vi.mocked(api.suggestRules)).toHaveBeenCalledWith(drafted));
    expect(register).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Save as a draft schema" })).toBeTruthy();
  });

  it("Release asks first, then hands the released schema to the Check step", async () => {
    const release = vi.spyOn(api, "releaseSchema").mockResolvedValue({ ...V1, release_flag: true });
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    const { onReleased } = profileStep();
    fireEvent.click(await screen.findByRole("button", { name: "Release" }));
    expect(release).not.toHaveBeenCalled();
    expect(confirm.mock.calls[0][0]).toContain("Release Capex v1?");
    fireEvent.click(screen.getByRole("button", { name: "Release" }));
    await waitFor(() => expect(onReleased).toHaveBeenCalledWith(expect.objectContaining({ release_flag: true })));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Release" })).toBeNull());
  });
});
