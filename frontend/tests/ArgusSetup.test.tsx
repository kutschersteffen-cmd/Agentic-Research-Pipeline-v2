// New extraction (spec app-layout-linear, slice 5: AC-54 to AC-60; reshaped by spec research-workbench, slice 5, and again on 2026-12-15: companies in a bar at the top, the settings on the Profile step, Start on the Check step, no right panel).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { ArgusFlow } from "../src/pages/ArgusFlow";
import { PanelHost } from "./PanelHost";
import { setupTarget } from "../src/lib/argusFlow";
import { SECTIONS, SETTING_LABELS } from "../src/lib/argusProfiles";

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
/** What the Profile step loads besides the settings. */
function stubProfileStep() {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
  vi.spyOn(api, "listSchemas").mockResolvedValue([]);
  vi.spyOn(api, "listPresets").mockResolvedValue([]);
  vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role: "analyst" } as never);
  vi.spyOn(api, "getTransitionPlanIndicators").mockResolvedValue([] as never);
  vi.spyOn(api, "getSchema").mockResolvedValue({ schema_id: "s1", name: "Capex", version: 1, release_flag: true, fields: [] } as never);
}
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("setupTarget", () => {
  const f = { flow_id: "F", run_id: "R" };
  it("AC-55: no step, Settings and Documents go to step 1; steps 1 and 3 show themselves; the retired Check goes to the Profile", () => {
    expect(setupTarget(undefined, f)).toEqual({ to: "#/argus/F/1" });
    expect(setupTarget("settings", f)).toEqual({ to: "#/argus/F/1" });
    expect(setupTarget("2", f)).toEqual({ to: "#/argus/F/1" });
    expect(["1", "3"].map((p) => setupTarget(p, f))).toEqual([{ step: 1 }, { step: 3 }]);
    expect(setupTarget("check", f)).toEqual({ to: "#/argus/F/3" });
  });
  it("AC-56 and AC-57: /4 goes to the run page, /5, /5/<item> and /review to Review; without a run back to Check", () => {
    expect(setupTarget("4", f)).toEqual({ to: "#/argus/run/R" });
    expect(setupTarget("5", f)).toEqual({ to: "#/argus/review/R" });
    expect(setupTarget("review", f)).toEqual({ to: "#/argus/review/R" });
    expect(setupTarget("5", f, "K")).toEqual({ to: "#/argus/review/R/K" });
    expect(setupTarget("4", { flow_id: "F", run_id: null })).toEqual({ to: "#/argus/F/3" });
    expect(setupTarget("zzz", { ...f, step: 2 })).toEqual({ to: "#/argus/F/1" });
    expect(setupTarget("7", { ...f, step: 5 })).toEqual({ to: "#/argus/F/3" });
  });
});

describe("ArgusFlow source page", () => {
  const withRun = flow({ run_id: "R", step: 5 });
  it("AC-27b: /5/<item>/source shows the source page of the item, not Review", async () => {
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(withRun as never);
    vi.spyOn(api, "getExtractionResults").mockReturnValue(new Promise(() => {}) as never);
    vi.spyOn(api, "listReviewItems").mockReturnValue(new Promise(() => {}) as never);
    window.location.hash = "#/argus/F/5/K/source";
    render(<ArgusFlow flowId="F" param="5" itemKey="K" view="source" />);
    expect(await screen.findByRole("status")).toBeTruthy();
    expect(window.location.hash).toBe("#/argus/F/5/K/source");
  });
  it("AC-27b: any other step-5 hash still goes to Review", async () => {
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(withRun as never);
    window.location.hash = "#/argus/F/5/K/detail";
    render(<ArgusFlow flowId="F" param="5" itemKey="K" view="detail" />);
    await waitFor(() => expect(window.location.hash).toBe("#/argus/review/R/K"));
  });
});

describe("New extraction setup", () => {
  const mount = (param: string) => render(<PanelHost><ArgusFlow flowId="F" param={param} /></PanelHost>);

  it("AC-54: step 1 names the companies and has the Documents under them", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    mount("1");
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toContain("Acme, Beta");
    expect(screen.getByRole("heading", { name: "Documents", level: 2 })).toBeTruthy();
    expect(screen.getByRole("table", { name: "Companies" })).toBeTruthy();
  });

  it("AC-59: Quality Max under Setup and calibration on the Profile step is saved as settings.overrides.mode", async () => {
    stubSettings();
    stubProfileStep();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow() as never);
    mount("3");
    await waitFor(() => expect(vi.mocked(api.getExtractionPipeline)).toHaveBeenCalled());
    const setup = await screen.findByRole("region", { name: "Setup and calibration" });
    expect(within(setup).getByLabelText("Settings preset")).toBeTruthy();
    const mode = (await within(setup).findByLabelText(/^Quality/)) as HTMLSelectElement;
    await new Promise((r) => setTimeout(r, 0));
    fireEvent.change(mode, { target: { value: "max" } });
    await waitFor(() => expect(patch).toHaveBeenCalled());
    expect(patch).toHaveBeenCalledWith("F", { settings: expect.objectContaining({ profile: "Standard", overrides: expect.objectContaining({ mode: "max", passages_per_field: 20 }) }) });
  });

  it("the Profile step has no Ask ARP box; the panel stays closed until Review and start", async () => {
    stubSettings();
    stubProfileStep();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ schema_choice: { kind: "schema", schema_id: "s1", version: 1 } }) as never);
    vi.spyOn(api, "getSchema").mockResolvedValue({ schema_id: "s1", name: "Capex", version: 1, release_flag: true, fields: [{ field_id: "f1", name: "Total capex", unit: "EUR m" }] } as never);
    const show = vi.fn();
    render(<PanelHost show={show}><ArgusFlow flowId="F" param="3" /></PanelHost>);
    await screen.findByRole("region", { name: "Setup and calibration" });
    expect(screen.queryByRole("region", { name: "Ask ARP" })).toBeNull();
    expect(show).not.toHaveBeenCalled();
    await waitFor(() => expect((screen.getByRole("button", { name: "Review and start" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Review and start" }));
    expect(show).toHaveBeenCalledWith("profile");
    const panel = await screen.findByRole("tabpanel", { name: "Profile" });
    expect(await within(panel).findByText(/Capex v1 · released · 1 field/)).toBeTruthy();
    expect(within(panel).getByText("Total capex")).toBeTruthy();
    expect(within(panel).getByText("Settings preset").nextElementSibling?.textContent).toBe("Standard");
    // every setting of the Settings page is listed, under the same labels
    for (const sec of SECTIONS) {
      expect(within(panel).getByText(sec.title)).toBeTruthy();
      for (const k of sec.keys) expect(within(panel).getByText(SETTING_LABELS[k])).toBeTruthy();
    }
  });

  it("AC-60: Start extraction in the Profile panel posts one start and opens the run's page", async () => {
    stubSettings();
    stubProfileStep();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ schema_choice: { kind: "schema", schema_id: "s1", version: 1 } }) as never);
    const start = vi.spyOn(api, "startArgusFlow").mockResolvedValue(flow({ run_id: "R9" }) as never);
    mount("3");
    const panel = await screen.findByRole("tabpanel", { name: "Profile" });
    fireEvent.click(await within(panel).findByRole("button", { name: "Start extraction" }));
    await waitFor(() => expect(start).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/run/R9"));
  });

  it("Start still works when the run list holds records with the fewest fields", async () => {
    stubSettings();
    stubProfileStep();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ schema_choice: { kind: "schema", schema_id: "s1", version: 1 } }) as never);
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [{ run_id: "rN", run_type: "extraction", status: "running" }] } as never);
    const start = vi.spyOn(api, "startArgusFlow").mockResolvedValue(flow({ run_id: "rN" }) as never);
    mount("3");
    const panel = await screen.findByRole("tabpanel", { name: "Profile" });
    fireEvent.click(await within(panel).findByRole("button", { name: "Start extraction" }));
    await waitFor(() => expect(start).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/run/rN"));
  });

  it("Start extraction waits until the flow has a chosen schema, and says what is missing", async () => {
    stubSettings();
    stubProfileStep();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    const start = vi.spyOn(api, "startArgusFlow").mockResolvedValue(flow({ run_id: "R9" }) as never);
    mount("3");
    const panel = await screen.findByRole("tabpanel", { name: "Profile" });
    const button = await within(panel).findByRole("button", { name: "Start extraction" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(within(panel).getByText(/Something is still missing: choose what to extract/)).toBeTruthy();
    fireEvent.click(button);
    expect(start).not.toHaveBeenCalled();
  });

  it("step 1 never opens the panel, and the retired Check address goes to the Profile", async () => {
    stubSettings();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow() as never);
    const show = vi.fn();
    render(<PanelHost show={show}><ArgusFlow flowId="F" param="1" /></PanelHost>);
    await screen.findByRole("region", { name: "Select companies" });
    expect(show).not.toHaveBeenCalled();
    cleanup();
    window.location.hash = "#/argus/F/check";
    render(<PanelHost><ArgusFlow flowId="F" param="check" /></PanelHost>);
    await waitFor(() => expect(window.location.hash).toBe("#/argus/F/3"));
  });

  it("a failed start shows the error and allows another try", async () => {
    stubSettings();
    stubProfileStep();
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ schema_choice: { kind: "schema", schema_id: "s1", version: 1 } }) as never);
    const start = vi.spyOn(api, "startArgusFlow").mockRejectedValue(new Error("No model key"));
    mount("3");
    const panel = await screen.findByRole("tabpanel", { name: "Profile" });
    fireEvent.click(await within(panel).findByRole("button", { name: "Start extraction" }));
    await waitFor(() => expect(screen.getAllByRole("alert").map((a) => a.textContent).join(" ")).toContain("No model key"));
    await waitFor(() => expect((within(panel).getByRole("button", { name: "Start extraction" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(within(panel).getByRole("button", { name: "Start extraction" }));
    await waitFor(() => expect(start).toHaveBeenCalledTimes(2));
  });

  it("5.3: Companies has its Continue in the head and the count in the bar at the top; the head button moves to the profile", async () => {
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ rows: [{ company_id: "c1", name: "Acme", problem: null, identifiers: {}, master_identifiers: {}, documents: 0, document_types: [], extracted_before: null }], files: [{ key: "a", company_id: "c1", company_name: "Acme", filename: "a.pdf", doc_type: "10-K", year: 2025, source: "upload", state: "kept", passes: true, check: "ok", content_key: "a" }] }) as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow({ step: 3 }) as never);
    mount("1");
    const bar = await screen.findByRole("region", { name: "Select companies" });
    expect(within(bar).getByLabelText("Selected companies").textContent).toBe("2 selected");
    expect(screen.queryByRole("complementary", { name: "Selected companies" })).toBeNull(); // no right column
    expect(bar.compareDocumentPosition(screen.getByRole("table", { name: "Companies" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy(); // above the table
    await waitFor(() => expect((screen.getByRole("button", { name: "Continue to profile" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Continue to profile" }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("F", { step: 3 }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/F/3"));
  });

  it("5.4: the Documents under the companies count their files in a strip, and Continue to profile waits for a kept file", async () => {
    const file = (key: string, state: string | null, passes: boolean) => ({ key, company_id: "c1", company_name: "Acme", filename: `${key}.pdf`, doc_type: "10-K", year: 2025, source: "upload", state, passes, check: "ok", content_key: key });
    const get = vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ step: 2, source: "upload", files: [file("a", null, false)] }) as never);
    mount("1");
    const strip = await screen.findByLabelText("Documents of this run");
    expect(strip.textContent).toMatch(/1 document.*0 kept.*1 needs a look.*1 company without a file.*Continue with 0 files for 0 companies/);
    expect((screen.getByRole("button", { name: "Continue to profile" }) as HTMLButtonElement).disabled).toBe(true);
    cleanup();
    get.mockResolvedValue(flow({ step: 2, source: "upload", files: [file("a", "kept", true)] }) as never);
    mount("1");
    await waitFor(() => expect((screen.getByRole("button", { name: "Continue to profile" }) as HTMLButtonElement).disabled).toBe(false));
  });

  it("5.3: the rows keep Edit and Remove, the bar keeps Resolve identities and the ways to add companies", async () => {
    const row = (id: string, name: string, problem: string | null) => ({ company_id: id, name, problem, identifiers: {}, master_identifiers: {}, documents: 0, document_types: [], extracted_before: null });
    const f = flow({ rows: [row("c1", "Acme", null), row("c2", "Beta", "No identifier")] });
    vi.spyOn(api, "listOutputs").mockResolvedValue({ outputs: [] } as never);
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(f as never);
    const update = vi.spyOn(api, "updateFlowCompany").mockResolvedValue(f as never);
    const remove = vi.spyOn(api, "removeFlowCompany").mockResolvedValue(f as never);
    const identity = vi.spyOn(api, "startIdentityRun").mockResolvedValue({ run_id: "I1" } as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(f as never);
    const add = vi.spyOn(api, "addFlowCompanies").mockResolvedValue(f as never);
    const upload = vi.spyOn(api, "uploadFlowCompanies").mockResolvedValue(f as never);
    mount("1");
    const bar = await screen.findByRole("region", { name: "Select companies" });
    fireEvent.click(await screen.findByRole("button", { name: "Edit Beta" }));
    fireEvent.change(within(await screen.findByRole("form", { name: "Edit Beta" })).getByLabelText("ISIN"), { target: { value: "XS0000000001" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(update).toHaveBeenCalledWith("F", "c2", expect.objectContaining({ name: "Beta", isin: "XS0000000001" })));
    fireEvent.click(await screen.findByRole("button", { name: "Edit Acme" })); // a row's own Edit, then Cancel
    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove Acme" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("F", "c1"));
    fireEvent.click(within(bar).getByRole("button", { name: "Resolve identities" }));
    await waitFor(() => expect(patch).toHaveBeenCalledWith("F", { identity_run_id: "I1" }));
    expect(identity).toHaveBeenCalled();
    fireEvent.change(within(bar).getByLabelText("Name"), { target: { value: "Gamma" } });
    fireEvent.click(within(bar).getByRole("button", { name: "Add" }));
    await waitFor(() => expect(add).toHaveBeenCalledWith("F", { company: expect.objectContaining({ name: "Gamma" }) }));
    fireEvent.change(within(bar).getByLabelText("Upload a list"), { target: { files: [new File(["name\nZed"], "z.csv")] } });
    await waitFor(() => expect(upload).toHaveBeenCalled());
  });
});
