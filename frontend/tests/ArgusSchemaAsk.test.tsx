// Ask ARP on step 3 (spec argus-assist-review, slice 2): ask for a field, press + Add, ask why the profile fits.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import { ArgusSchema } from "../src/pages/ArgusSchema";
import type { ArgusFlow, ArgusProfile, DataPointSchema } from "../src/types";

const settings = { mode: "normal", passages_per_field: 8, batch_size: 0, send_below_score: 0.6, model: null, ocr: "auto", cost_limit_usd: 25, run_review: true } as const;
const PROFILES: ArgusProfile[] = [{ name: "Standard", default: true, settings }, { name: "Precise", default: false, settings: { ...settings, mode: "max" } }];
const field = (name: string) => ({ field_id: `fld_${name}`, name, description: "", data_type: "number", unit: "EUR m", extraction_instructions: "Find it.", required: true, source_doc_types: [], seed_keywords: [] });
const V1 = { schema_id: "sch1", name: "Capex", description: "", fields: [field("Total capex")], created_at: "2026-12-01", version: 1, release_flag: true } as unknown as DataPointSchema;
const flow = (over: Partial<ArgusFlow> = {}) => ({
  flow_id: "f1", step: 3, companies: [], files: [], repeat: {}, repeat_rows: [], schema_choice: { kind: "schema", schema_id: "sch1", version: 1, profile: null, pinned: false },
  settings: { mode: "normal", batch: false, evidence_passages: null, profile: null, overrides: {} }, ...over,
}) as unknown as ArgusFlow;
const addAction = (name: string) => ({ kind: "add_field", label: `+ Add ${name}`, company_id: null, field: field(name), rules: [{ rule_id: "r1", kind: "series", field: "fld_Total capex", years: 3 }], profile: null });
const answer = (message: string, actions: unknown[]) => ({ message, template: message, issues: actions.length, actions, quick_keys: [] });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  sessionStorage.clear(); // an unsaved draft is kept per flow in the tab
});

function step3(f: ArgusFlow = flow()) {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.spyOn(api, "patchArgusFlow").mockResolvedValue(f);
  vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
  vi.spyOn(api, "listSchemas").mockResolvedValue([]);
  vi.spyOn(api, "listPresets").mockResolvedValue([]);
  vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role: "analyst" } as never);
  vi.spyOn(api, "getTransitionPlanIndicators").mockResolvedValue([] as never);
  vi.spyOn(api, "listArgusProfiles").mockResolvedValue(PROFILES);
  vi.spyOn(api, "getExtractionPipeline").mockResolvedValue({ modes: {} } as never);
  vi.spyOn(api, "getSchema").mockResolvedValue(V1);
  vi.spyOn(api, "suggestRules").mockResolvedValue({ rules: [], helper_fields: [] } as never);
  const register = vi.spyOn(api, "registerSchema").mockImplementation(async (s) => ({ ...s, version: 2 }) as never);
  const act = vi.fn((fn: () => Promise<unknown>) => void fn());
  render(<ArgusSchema flow={f} busy={false} act={act as never} />);
  return { act, register };
}
const ask = async (text: string) => {
  fireEvent.change(await screen.findByLabelText("Add a field, e.g. grid capex"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
};

describe("Step 3 Ask ARP", () => {
  it("sits above the schema columns and sends the typed text as a step 3 ask (AC-21, AC-22)", async () => {
    const assist = vi.spyOn(api, "flowAssist").mockResolvedValue(answer("I drafted 1 field: Grid capex.", [addAction("Grid capex")]) as never);
    step3();
    const card = await screen.findByRole("region", { name: "Ask ARP" });
    expect(card.textContent).toContain("Ask ARP · Fields and settings");
    expect(card.compareDocumentPosition(document.querySelector(".argus-schema-cols")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await ask("grid capex");
    expect(await screen.findByRole("button", { name: "+ Add Grid capex" })).toBeTruthy();
    expect(assist).toHaveBeenCalledWith("f1", 3, "grid capex");
    expect(screen.queryByRole("button", { name: "Add all" })).toBeNull();
  });

  it("adds the field and its rules to the unsaved draft, which saves as the next version (AC-23)", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue(answer("m", [addAction("Grid capex")]) as never);
    const { register } = step3();
    await ask("grid capex");
    fireEvent.click(await screen.findByRole("button", { name: "+ Add Grid capex" }));
    const added = (await screen.findByRole("button", { name: "Added Grid capex" })) as HTMLButtonElement;
    expect(added.disabled).toBe(true);
    const save = (await screen.findByRole("button", { name: "Save as v2" })) as HTMLButtonElement;
    expect(save.disabled).toBe(false); // the rules came as accepted ones, none waiting
    fireEvent.click(save);
    await waitFor(() => expect(register).toHaveBeenCalled());
    const saved = register.mock.calls[0][0] as DataPointSchema;
    expect(saved.fields.map((f) => f.name)).toEqual(["Total capex", "Grid capex"]);
    expect(saved.fields[1].rules).toHaveLength(1);
  });

  it("saves nothing until Save is pressed (AC-24)", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue(answer("m", [addAction("Grid capex")]) as never);
    const { register } = step3();
    await ask("grid capex");
    fireEvent.click(await screen.findByRole("button", { name: "+ Add Grid capex" }));
    expect(register).not.toHaveBeenCalled();
  });

  it("+ Field fills the box and focuses it without asking (AC-25)", async () => {
    const assist = vi.spyOn(api, "flowAssist");
    step3();
    fireEvent.click(await screen.findByRole("button", { name: "+ Field" }));
    const box = screen.getByLabelText("Add a field, e.g. grid capex") as HTMLInputElement;
    await waitFor(() => expect(box.value).toBe("Add a field for "));
    expect(document.activeElement).toBe(box);
    expect(assist).not.toHaveBeenCalled();
  });

  it("Why <profile>? asks with no text and Use <profile> picks that profile (AC-26, AC-27)", async () => {
    const assist = vi.spyOn(api, "flowAssist").mockResolvedValue(answer("Standard reads 8 passages.", [{ kind: "use_profile", label: "Use Precise", company_id: null, field: null, rules: [], profile: "Precise" }]) as never);
    const { act } = step3();
    const patch = vi.mocked(api.patchArgusFlow);
    fireEvent.click(await screen.findByRole("button", { name: "Why Standard?" }));
    fireEvent.click(await screen.findByRole("button", { name: "Use Precise" }));
    expect(assist).toHaveBeenCalledWith("f1", 3, undefined);
    expect(screen.getByText("Standard reads 8 passages.")).toBeTruthy();
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Precise" }) });
  });

  it("Add all adds every drafted field once and the draft saves with both (AC-30b)", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue(answer("m", [addAction("Grid capex"), addAction("Opex")]) as never);
    const { register } = step3();
    await ask("capex");
    fireEvent.click(await screen.findByRole("button", { name: "Add all" }));
    await screen.findByRole("button", { name: "Added Grid capex" });
    expect(screen.getByRole("button", { name: "Added Opex" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Add all" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(await screen.findByRole("button", { name: "Save as v2" }));
    await waitFor(() => expect(register).toHaveBeenCalled());
    expect((register.mock.calls[0][0] as DataPointSchema).fields.map((f) => f.name)).toEqual(["Total capex", "Grid capex", "Opex"]);
  });

  it("keeps a rule only when every field it reads is in the draft, so Save never meets an unknown field", async () => {
    const reads = (name: string, other: string) => ({ ...addAction(name), rules: [{ rule_id: `r_${name}`, kind: "series", field: `fld_${other}`, years: 3 }] });
    vi.spyOn(api, "flowAssist").mockResolvedValue(answer("m", [reads("Grid capex", "Opex"), addAction("Opex")]) as never);
    const { register } = step3();
    await ask("capex");
    fireEvent.click(await screen.findByRole("button", { name: "+ Add Grid capex" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save as v2" }));
    await waitFor(() => expect(register).toHaveBeenCalledTimes(1));
    expect((register.mock.calls[0][0] as DataPointSchema).fields[1].rules).toEqual([]); // Opex was not added
    cleanup();
    sessionStorage.clear();
    register.mockClear();
    const second = step3();
    await ask("capex");
    fireEvent.click(await screen.findByRole("button", { name: "Add all" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save as v2" }));
    await waitFor(() => expect(second.register).toHaveBeenCalled());
    expect((second.register.mock.calls[0][0] as DataPointSchema).fields[1].rules).toHaveLength(1); // both fields are in
  });

  it("shows Added for a name already in the draft, and offers it again after Cancel", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue(answer("m", [addAction("Grid capex")]) as never);
    step3();
    await ask("grid capex");
    fireEvent.click(await screen.findByRole("button", { name: "+ Add Grid capex" }));
    await screen.findByRole("button", { name: "Added Grid capex" });
    await ask("grid capex again"); // a second answer offering the same field
    expect(((await screen.findByRole("button", { name: "Added Grid capex" })) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(await screen.findByRole("button", { name: "+ Add Grid capex" })).toBeTruthy();
  });

  it("with no schema chosen the draft is a new schema named after the ask (AC-30c)", async () => {
    vi.spyOn(api, "flowAssist").mockResolvedValue(answer("m", [addAction("Grid capex")]) as never);
    const { register } = step3(flow({ schema_choice: null }));
    await ask("grid capex");
    fireEvent.click(await screen.findByRole("button", { name: "+ Add Grid capex" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save as a draft schema" }));
    await waitFor(() => expect(register).toHaveBeenCalled());
    const saved = register.mock.calls[0][0] as DataPointSchema;
    expect([saved.name, saved.fields.map((f) => f.name)]).toEqual(["grid capex", ["Grid capex"]]);
  });

  it("shows the server's detail when the ask fails (AC-28)", async () => {
    vi.spyOn(api, "flowAssist").mockRejectedValue(new Error("502: Drafting fields failed. Try again."));
    step3();
    await ask("grid capex");
    expect((await screen.findByRole("alert")).textContent).toContain("Drafting fields failed. Try again.");
  });
});
