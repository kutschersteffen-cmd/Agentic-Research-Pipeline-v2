// New extraction (spec app-layout-linear, slice 5): AC-54 to AC-60.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { ArgusFlow } from "../src/pages/ArgusFlow";
import { setupTarget } from "../src/lib/argusFlow";

const base = { mode: "normal", passages_per_field: 12, batch_size: 0, send_below_score: 0.6, model: null, ocr: "auto", cost_limit_usd: 25, run_review: true };
const PROFILES = [{ name: "Standard", default: true, settings: base }];
const ROLES = [
  { role: "extractor", stage: "extract", setting: "llm_extractor_model", default: "gemini-x", inputs: "The field's ranked passages.", independent_of: [], note: "Drafts each answer." },
  { role: "verifier", stage: "check", setting: "llm_verifier_model", default: "gemini-y", inputs: "The passages and the draft.", independent_of: ["extractor"], note: "A different model." },
];
const NO = { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, run_review: null };
const flow = (o: Record<string, unknown> = {}) => ({
  flow_id: "F", step: 1, companies: [{ company_id: "c1", name: "Acme" }, { company_id: "c2", name: "Beta" }], files: [], rows: [], repeat: {}, repeat_rows: [], schema_choice: null, run_id: null, starting: false,
  updated_at: "2026-12-06T10:00:00Z", settings: { mode: "normal", batch: false, evidence_passages: null, profile: null, overrides: NO }, ...o,
});

function stubSettings() {
  vi.spyOn(api, "listArgusProfiles").mockResolvedValue(PROFILES as never);
  vi.spyOn(api, "getExtractionPipeline").mockResolvedValue({ modes: { max: { evidence_max_chunks: 20, extraction_group_size: 0, confidence_review_threshold: 0.8 } } } as never);
  vi.spyOn(api, "listModelRoles").mockResolvedValue(ROLES);
}
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("setupTarget", () => {
  const f = { flow_id: "F", run_id: "R" };
  it("AC-55: no step goes to /settings; /settings shows Settings; the steps 1 to 3 show themselves", () => {
    expect(setupTarget(undefined, f)).toEqual({ to: "#/argus/F/settings" });
    expect(setupTarget("settings", f)).toEqual({ step: "settings" });
    expect(["1", "2", "3"].map((p) => setupTarget(p, f))).toEqual([{ step: 1 }, { step: 2 }, { step: 3 }]);
  });
  it("AC-56 and AC-57: /4 goes to the Monitor, /5, /5/<item> and /review to Review; without a run back to /3", () => {
    expect(setupTarget("4", f)).toEqual({ to: "#/argus/monitor/R" });
    expect(setupTarget("5", f)).toEqual({ to: "#/argus/review/R" });
    expect(setupTarget("review", f)).toEqual({ to: "#/argus/review/R" });
    expect(setupTarget("5", f, "K")).toEqual({ to: "#/argus/review/R/K" });
    expect(setupTarget("4", { flow_id: "F", run_id: null })).toEqual({ to: "#/argus/F/3" });
    expect(setupTarget("zzz", { ...f, step: 2 })).toEqual({ to: "#/argus/F/2" });
    expect(setupTarget("7", { ...f, step: 5 })).toEqual({ to: "#/argus/F/3" });
  });
});

describe("New extraction setup", () => {
  it("AC-54: the chain reads Settings, Companies, Documents, Schema and marks the current step", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    render(<ArgusFlow flowId="F" param="settings" />);
    const chain = await screen.findByRole("navigation", { name: "Setup steps" });
    expect(within(chain).getAllByRole("link").map((a) => a.textContent)).toEqual(["Settings", "Companies", "Documents", "Schema"]);
    expect(within(chain).getByRole("link", { name: "Settings" }).getAttribute("aria-current")).toBe("step");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("Acme, Beta");
  });

  it("AC-58: one pipeline row per model role, and the extractor row opens its panel", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    render(<ArgusFlow flowId="F" param="settings" />);
    const pipeline = (await screen.findByRole("heading", { name: "Pipeline" })).closest("section")!;
    await waitFor(() => expect(within(pipeline).getAllByRole("button", { name: /extract|check/ })).toHaveLength(2));
    fireEvent.click(within(pipeline).getByRole("button", { name: /extract/ }));
    const panel = screen.getByRole("complementary", { name: /Model role: extractor/ });
    expect(within(panel).getByText("gemini-x")).toBeTruthy();
    expect(within(panel).getAllByText("extractor").length).toBeGreaterThan(0);
  });

  it("AC-59: Mode max is saved as settings.overrides.mode", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow() as never);
    render(<ArgusFlow flowId="F" param="settings" />);
    await waitFor(() => expect(vi.mocked(api.getExtractionPipeline)).toHaveBeenCalled());
    const mode = (await screen.findByLabelText("Mode")) as HTMLSelectElement;
    await new Promise((r) => setTimeout(r, 0));
    fireEvent.change(mode, { target: { value: "max" } });
    await waitFor(() => expect(patch).toHaveBeenCalled());
    expect(patch).toHaveBeenCalledWith("F", { settings: expect.objectContaining({ profile: "Standard", overrides: expect.objectContaining({ mode: "max", passages_per_field: 20 }) }) });
  });

  it("Settings offers Continue to companies", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    render(<ArgusFlow flowId="F" param="settings" />);
    expect((await screen.findByRole("link", { name: "Continue to companies" })).getAttribute("href")).toBe("#/argus/F/1");
  });

  it("AC-60: Review and start, then Start run posts one start and opens the Monitor", async () => {
    vi.spyOn(api, "listSchemas").mockResolvedValue([]);
    vi.spyOn(api, "listPresets").mockResolvedValue([]);
    vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role: "analyst" } as never);
    vi.spyOn(api, "getTransitionPlanIndicators").mockResolvedValue([] as never);
    vi.spyOn(api, "listArgusProfiles").mockResolvedValue(PROFILES as never);
    vi.spyOn(api, "getExtractionPipeline").mockResolvedValue({ modes: {} } as never);
    vi.spyOn(api, "getSchema").mockResolvedValue({ schema_id: "s1", name: "S", version: 1, fields: [], release_flag: true } as never);
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ schema_choice: { kind: "schema", schema_id: "s1", version: 1 } }) as never);
    const start = vi.spyOn(api, "startArgusFlow").mockResolvedValue(flow({ run_id: "R9" }) as never);
    render(<ArgusFlow flowId="F" param="3" />);
    fireEvent.click(await screen.findByRole("button", { name: "Review and start" }));
    fireEvent.click(screen.getByRole("button", { name: "Start run" }));
    await waitFor(() => expect(start).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/monitor/R9"));
  });

  it("Review and start: a failed start shows the error and allows another try; Cancel closes the panel", async () => {
    vi.spyOn(api, "listSchemas").mockResolvedValue([]);
    vi.spyOn(api, "listPresets").mockResolvedValue([]);
    vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role: "analyst" } as never);
    vi.spyOn(api, "getTransitionPlanIndicators").mockResolvedValue([] as never);
    vi.spyOn(api, "listArgusProfiles").mockResolvedValue(PROFILES as never);
    vi.spyOn(api, "getExtractionPipeline").mockResolvedValue({ modes: {} } as never);
    vi.spyOn(api, "getSchema").mockResolvedValue({ schema_id: "s1", name: "S", version: 1, fields: [], release_flag: true } as never);
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ schema_choice: { kind: "schema", schema_id: "s1", version: 1 } }) as never);
    const start = vi.spyOn(api, "startArgusFlow").mockRejectedValue(new Error("No model key"));
    render(<ArgusFlow flowId="F" param="3" />);
    fireEvent.click(await screen.findByRole("button", { name: "Review and start" }));
    fireEvent.click(screen.getByRole("button", { name: "Start run" }));
    expect((await screen.findByRole("alert")).textContent).toContain("No model key");
    await waitFor(() => expect((screen.getByRole("button", { name: "Start run" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Start run" }));
    await waitFor(() => expect(start).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog", { name: "Review and start" })).toBeNull();
  });
});
