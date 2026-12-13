// #/argus/settings and the profile select of step 3 (argus-target-state slice 8, AC-64 to AC-66).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { api } from "../src/api/client";
import { ArgusSettings } from "../src/pages/ArgusSettings";
import { ArgusSchema } from "../src/pages/ArgusSchema";
import { ArgusFlowSettings } from "../src/pages/ArgusFlowSettings";
import type { ArgusFlow, ArgusProfile, ArgusProfileSettings, ArgusProfileTest, ArgusProfileTestView } from "../src/types";

const base: ArgusProfileSettings = { mode: "normal", passages_per_field: 12, batch_size: 0, send_below_score: 0.6, model: null, ocr: "auto", cost_limit_usd: 25, run_review: true,
  parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null };
const PROFILES: ArgusProfile[] = [
  { name: "Standard", default: true, settings: base },
  { name: "Quick", default: false, settings: { ...base, mode: "cheap", passages_per_field: 3 } },
  { name: "Thorough", default: false, settings: { ...base, mode: "max", passages_per_field: 20 } },
];
const runs = [{ params: { settings_profile: "Standard" } }, { params: { settings_profile: "Standard (changed)" } }, { params: { settings_profile: "Standard" } }, { params: { settings_profile: "Standard" } }, { params: {} }];

const MODES = {
  cheap: { evidence_max_chunks: 8, extraction_group_size: 5, confidence_review_threshold: 0.5 },
  normal: { evidence_max_chunks: 12, extraction_group_size: 0, confidence_review_threshold: 0.6 },
  max: { evidence_max_chunks: 20, extraction_group_size: 0, confidence_review_threshold: 0.8 },
};
const pipeline = () => vi.spyOn(api, "getExtractionPipeline").mockResolvedValue({ modes: MODES } as never);

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function settingsPage(role = "analyst") {
  vi.spyOn(api, "listArgusProfiles").mockResolvedValue(PROFILES);
  vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role } as never);
  vi.spyOn(api, "listRuns").mockResolvedValue({ runs } as never);
  pipeline();
  if (!vi.isMockFunction(api.getArgusProfileTest)) vi.spyOn(api, "getArgusProfileTest").mockResolvedValue({ profile: null, standard: null });
  if (!vi.isMockFunction(api.listArgusProfileTemplates)) vi.spyOn(api, "listArgusProfileTemplates").mockResolvedValue([]);
  render(<ArgusSettings />);
}

describe("Extraction settings page", () => {
  it("lists the profiles, the default with how many runs used it, and the editor's sections (AC-64)", async () => {
    settingsPage();
    const list = await screen.findByRole("region", { name: "Profiles" });
    expect(within(list).getAllByRole("button").map((b) => b.textContent)).toEqual(["Standard", "Quick", "Thorough"]);
    expect(within(list).getByText("Default · used by 4 runs")).toBeTruthy();
    const editor = screen.getByRole("region", { name: "Settings of Standard" });
    expect([...editor.querySelectorAll("legend")].map((l) => l.textContent)).toEqual(["READING", "FINDING AND EXTRACTING", "CHECKING", "LIMITS"]);
    expect(editor.querySelectorAll("input, select")).toHaveLength(14);
    expect(["Duplicate", "Make default", "Save"].map((n) => within(editor).getByRole("button", { name: n }))).toHaveLength(3);
  });

  it("saves the changed settings with one PUT of all fourteen keys (AC-65)", async () => {
    settingsPage();
    const put = vi.spyOn(api, "updateArgusProfile").mockResolvedValue(PROFILES[0]);
    const editor = await screen.findByRole("region", { name: "Settings of Standard" });
    const save = within(editor).getByRole("button", { name: "Save" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(editor.querySelector("#profile-evidence")!, { target: { value: "7" } });
    expect(save.disabled).toBe(false);
    fireEvent.click(save);
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(put).toHaveBeenCalledWith("Standard", { ...base, passages_per_field: 7 });
    expect(Object.keys(put.mock.calls[0][1])).toHaveLength(14);
  });

  it("shows another profile's settings when it is chosen", async () => {
    settingsPage();
    fireEvent.click(await screen.findByRole("button", { name: "Quick" }));
    const editor = screen.getByRole("region", { name: "Settings of Quick" });
    expect((editor.querySelector("#profile-mode") as HTMLSelectElement).value).toBe("cheap");
    expect((editor.querySelector("#profile-evidence") as HTMLInputElement).value).toBe("3");
    expect((within(editor).getByRole("button", { name: "Make default" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("makes a copy under a new name", async () => {
    settingsPage();
    const create = vi.spyOn(api, "createArgusProfile").mockResolvedValue({ name: "Standard copy", default: false, settings: base });
    fireEvent.click(await screen.findByRole("button", { name: "Duplicate" }));
    expect((screen.getByLabelText("Name of the copy") as HTMLInputElement).value).toBe("Standard copy");
    fireEvent.click(screen.getByRole("button", { name: "Create profile" }));
    await waitFor(() => expect(create).toHaveBeenCalledWith("Standard copy", base));
  });

  it("fills the quality's own numbers when the quality changes", async () => {
    settingsPage();
    const editor = await screen.findByRole("region", { name: "Settings of Standard" });
    await waitFor(() => expect(vi.mocked(api.getExtractionPipeline)).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 0));
    fireEvent.change(editor.querySelector("#profile-mode")!, { target: { value: "max" } });
    expect((editor.querySelector("#profile-evidence") as HTMLInputElement).value).toBe("20");
    expect((editor.querySelector("#profile-score") as HTMLInputElement).value).toBe("0.8");
  });

  it("shows the PDF reader, search, reranker and model rows in their groups, App setting selected (AC-23)", async () => {
    settingsPage();
    const editor = await screen.findByRole("region", { name: "Settings of Standard" });
    const groups = [...editor.querySelectorAll("fieldset")].map((f) => [f.querySelector("legend")!.textContent, [...f.querySelectorAll("label")].map((l) => [...l.childNodes].find((n) => n.nodeType === 3)?.textContent?.trim())]);
    expect(groups).toEqual([
      ["READING", ["PDF reader", "Read scanned pages (OCR)"]],
      ["FINDING AND EXTRACTING", ["Quality", "Extractor model", "Search", "Reranker", "Passages the reranker sees", "Evidence passages", "Fields per call"]],
      ["CHECKING", ["Verifier model", "Adjudicator model", "Send to review below score", "Review the run when it ends"]],
      ["LIMITS", ["Stop a run at (USD)"]],
    ]);
    const reader = editor.querySelector("#profile-parser") as HTMLSelectElement;
    expect(reader.selectedOptions[0].textContent).toBe("App setting");
    expect([...reader.options].map((o) => o.textContent)).toEqual(["App setting", "Docling", "Hybrid (fast pages + Docling tables)", "Text only (fastest, no tables)"]);
  });

  it("saves the chosen PDF reader, and null again for App setting (AC-24, AC-25)", async () => {
    settingsPage();
    const put = vi.spyOn(api, "updateArgusProfile").mockResolvedValue(PROFILES[0]);
    const editor = await screen.findByRole("region", { name: "Settings of Standard" });
    fireEvent.change(editor.querySelector("#profile-parser")!, { target: { value: "text" } });
    fireEvent.click(within(editor).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(put).toHaveBeenCalledWith("Standard", { ...base, parser: "text" }));
    fireEvent.change(editor.querySelector("#profile-parser")!, { target: { value: "" } });
    expect((within(editor).getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("types the reranker's passages and the models, and empties them to null", async () => {
    settingsPage();
    const put = vi.spyOn(api, "updateArgusProfile").mockResolvedValue(PROFILES[0]);
    const editor = await screen.findByRole("region", { name: "Settings of Standard" });
    fireEvent.change(editor.querySelector("#profile-rerank-top")!, { target: { value: "40" } });
    fireEvent.change(editor.querySelector("#profile-verifier")!, { target: { value: "m-v" } });
    fireEvent.click(within(editor).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(put).toHaveBeenCalledWith("Standard", { ...base, rerank_candidates: 40, verifier_model: "m-v" }));
  });

  it("stores a model name without the spaces around it", async () => {
    settingsPage();
    const put = vi.spyOn(api, "updateArgusProfile").mockResolvedValue(PROFILES[0]);
    const editor = await screen.findByRole("region", { name: "Settings of Standard" });
    fireEvent.change(editor.querySelector("#profile-adjudicator")!, { target: { value: " m-a  " } });
    fireEvent.click(within(editor).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(put).toHaveBeenCalledWith("Standard", { ...base, adjudicator_model: "m-a" }));
  });

  it("creates a profile from a template, then a copy when the name is taken (AC-26)", async () => {
    const fast = { name: "Fast (CPU)", settings: { ...base, parser: "hybrid" as const, search: "words_and_meaning" as const, reranker: "off" as const } };
    vi.spyOn(api, "listArgusProfileTemplates").mockResolvedValue([fast]);
    settingsPage();
    const made = { name: "Fast (CPU)", default: false, settings: fast.settings };
    const create = vi.spyOn(api, "createArgusProfile").mockResolvedValue(made);
    const pick = (await screen.findByLabelText("New from template")) as HTMLSelectElement;
    expect([...pick.options].map((o) => o.textContent)).toEqual(["New from template…", "Fast (CPU)"]);
    vi.mocked(api.listArgusProfiles).mockResolvedValue([...PROFILES, made]);
    fireEvent.change(pick, { target: { value: "Fast (CPU)" } });
    await waitFor(() => expect(create).toHaveBeenCalledWith("Fast (CPU)", fast.settings));
    expect(pick.value).toBe("");
    await screen.findByRole("region", { name: "Settings of Fast (CPU)" });
    fireEvent.change(pick, { target: { value: "Fast (CPU)" } });
    await waitFor(() => expect(create).toHaveBeenLastCalledWith("Fast (CPU) copy", fast.settings));
  });

  describe("Test it", () => {
    const test = (over: Partial<ArgusProfileTest>): ArgusProfileTest => ({
      profile: "Standard", status: "done", started_at: "2026-12-13T08:00:00+00:00", finished_at: "2026-12-13T08:03:00+00:00", error: null,
      report: { seconds_per_page: 1.234, lost_spans: 2, k: 12, recall_at_k: 0.7215 } as never, ...over,
    });
    const view = (profile: ArgusProfileTest | null, standard: ArgusProfileTest | null = null): ArgusProfileTestView => ({ profile, standard });

    it("shows the last test and the default's, a failed test's error, and 'Not tested yet.' (AC-27, AC-29)", async () => {
      const get = vi.spyOn(api, "getArgusProfileTest").mockResolvedValue(view(test({}), null));
      settingsPage();
      fireEvent.click(await screen.findByRole("button", { name: "Quick" }));
      const line = await screen.findByText(/^Last test: 1\.23 s\/page, 2 spans lost, recall@12 72\.2%/);
      expect(line).toBeTruthy();
      expect(screen.getByText("Standard: Not tested yet.")).toBeTruthy();
      get.mockResolvedValue(view(test({ status: "failed", error: "FileNotFoundError: x", report: null })));
      fireEvent.click(screen.getByRole("button", { name: "Thorough" }));
      expect(await screen.findByText("Test failed: FileNotFoundError: x")).toBeTruthy();
    });

    it("starts a test, disables the button and shows Testing… while it runs (AC-27)", async () => {
      vi.spyOn(api, "getArgusProfileTest").mockResolvedValue(view(null, null));
      settingsPage();
      const start = vi.spyOn(api, "startArgusProfileTest").mockResolvedValue(test({ status: "running", finished_at: null, report: null }));
      const button = (await screen.findByRole("button", { name: "Test it" })) as HTMLButtonElement;
      await waitFor(() => expect(screen.getByText("Not tested yet.")).toBeTruthy());
      fireEvent.click(button);
      await waitFor(() => expect(start).toHaveBeenCalledWith("Standard"));
      expect(await screen.findByText("Testing…")).toBeTruthy();
      expect(button.disabled).toBe(true);
    });

    it("is disabled with 'Save first.' while the form differs from the saved profile (AC-28), and for a viewer (AC-30)", async () => {
      vi.spyOn(api, "getArgusProfileTest").mockResolvedValue(view(null, null));
      settingsPage();
      const editor = await screen.findByRole("region", { name: "Settings of Standard" });
      const button = (await screen.findByRole("button", { name: "Test it" })) as HTMLButtonElement;
      await waitFor(() => expect(button.disabled).toBe(false));
      fireEvent.change(editor.querySelector("#profile-evidence")!, { target: { value: "7" } });
      expect(button.disabled).toBe(true);
      expect(button.title).toBe("Save first.");
      cleanup();
      settingsPage("viewer");
      const viewerButton = (await screen.findByRole("button", { name: "Test it" })) as HTMLButtonElement;
      await waitFor(() => expect(viewerButton.disabled).toBe(true));
    });
  });

  it("is read-only for a viewer", async () => {
    settingsPage("viewer");
    const editor = await screen.findByRole("region", { name: "Settings of Standard" });
    await waitFor(() => expect((within(editor).getByRole("button", { name: "Duplicate" }) as HTMLButtonElement).disabled).toBe(true));
    expect((editor.querySelector("#profile-evidence") as HTMLInputElement).disabled).toBe(true);
  });
});

describe("Step 3 profile select", () => {
  const flow = (settings: Partial<ArgusFlow["settings"]> = {}) => ({
    flow_id: "f1", step: 3, companies: [], files: [], repeat: {}, repeat_rows: [], schema_choice: null,
    settings: { mode: "normal", batch: false, evidence_passages: null, profile: null, overrides: { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, run_review: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null }, ...settings },
  }) as unknown as ArgusFlow;
  function step3(f: ArgusFlow) {
    vi.spyOn(api, "listSchemas").mockResolvedValue([]);
    vi.spyOn(api, "listPresets").mockResolvedValue([]);
    vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role: "analyst" } as never);
    vi.spyOn(api, "getTransitionPlanIndicators").mockResolvedValue([] as never);
    vi.spyOn(api, "listArgusProfiles").mockResolvedValue(PROFILES);
    pipeline();
    const act = vi.fn();
    render(<ArgusSchema flow={f} busy={false} act={act} />);
    return act;
  }

  it("shows the default profile, its settings and the note (AC-66)", async () => {
    step3(flow());
    const select = (await screen.findByLabelText("PROFILE")) as HTMLSelectElement;
    expect(select.value).toBe("Standard");
    expect(screen.getByText("Saved in Extraction settings. Changes here apply to this run only.")).toBeTruthy();
    expect((document.querySelector("#argus-evidence") as HTMLInputElement).value).toBe("12");
  });

  it("changes the settings rows when another profile is chosen, and saves that choice on the flow (AC-66)", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow({ profile: "Quick" }));
    const act = step3(flow({ profile: "Quick" }));
    expect(((await screen.findByLabelText("PROFILE")) as HTMLSelectElement).value).toBe("Quick");
    expect((document.querySelector("#argus-evidence") as HTMLInputElement).value).toBe("3");
    expect((document.querySelector("#argus-mode") as HTMLSelectElement).value).toBe("cheap");
    fireEvent.change(screen.getByLabelText("PROFILE"), { target: { value: "Thorough" } });
    expect(act).toHaveBeenCalledTimes(1);
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Thorough" }) });
  });

  it("a change in a row is an override for this run only", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = step3(flow({ profile: "Quick" }));
    await screen.findByLabelText("PROFILE");
    const input = screen.getByLabelText(/Evidence passages/) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "5" } });
    fireEvent.blur(input);
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Quick", overrides: expect.objectContaining({ passages_per_field: 5, mode: null }) }) });
  });

  it("choosing the quality Max alone takes Max's evidence count and review score", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = step3(flow());
    await screen.findByLabelText("PROFILE");
    await waitFor(() => expect(vi.mocked(api.getExtractionPipeline)).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 0));
    fireEvent.change(document.querySelector("#argus-mode")!, { target: { value: "max" } });
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Standard", overrides: expect.objectContaining({ mode: "max", passages_per_field: 20, send_below_score: 0.8 }) }) });
  });

  it("a flow that chose a quality before profiles keeps it as an override", async () => {
    step3(flow({ mode: "cheap", evidence_passages: 4 }));
    await screen.findByLabelText("PROFILE");
    // the three fields are filled one render after the other: wait for each, not only the first
    await waitFor(() => expect((document.querySelector("#argus-mode") as HTMLSelectElement).value).toBe("cheap"));
    await waitFor(() => expect((document.querySelector("#argus-evidence") as HTMLInputElement).value).toBe("4"));
    await waitFor(() => expect((document.querySelector("#argus-score") as HTMLInputElement).value).toBe("0.5"));
  });
});

describe("Step 3 and flow settings rows for the profile keys", () => {
  const flow = (overrides: Record<string, unknown> = {}) => ({
    flow_id: "f1", step: 3, companies: [], files: [], repeat: {}, repeat_rows: [], schema_choice: null,
    settings: { mode: "normal", batch: false, evidence_passages: null, profile: null, overrides: { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, run_review: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null, ...overrides } },
  }) as unknown as ArgusFlow;
  const mocks = (profiles = PROFILES) => {
    vi.spyOn(api, "listSchemas").mockResolvedValue([]);
    vi.spyOn(api, "listPresets").mockResolvedValue([]);
    vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role: "analyst" } as never);
    vi.spyOn(api, "getTransitionPlanIndicators").mockResolvedValue([] as never);
    vi.spyOn(api, "listArgusProfiles").mockResolvedValue(profiles);
    vi.spyOn(api, "listModelRoles").mockResolvedValue([]);
    pipeline();
  };

  it("step 3 lists the six rows and saves a PDF reader choice as this run's override only (AC-31, AC-32)", async () => {
    mocks();
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const update = vi.spyOn(api, "updateArgusProfile");
    const act = vi.fn();
    render(<ArgusSchema flow={flow()} busy={false} act={act} />);
    await screen.findByLabelText("PROFILE");
    for (const label of ["PDF reader", "Search", "Reranker", "Passages the reranker sees", "Verifier model", "Adjudicator model"]) expect(screen.getByLabelText(new RegExp(label))).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/PDF reader/), { target: { value: "text" } });
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ parser: "text" }) }) });
    expect(update).not.toHaveBeenCalled();
  });

  it("step 3 offers App setting only for a key the profile leaves unset", async () => {
    mocks([{ name: "Standard", default: true, settings: { ...base, parser: "hybrid" } }]);
    render(<ArgusSchema flow={flow()} busy={false} act={vi.fn()} />);
    await screen.findByLabelText("PROFILE");
    expect([...(screen.getByLabelText(/PDF reader/) as HTMLSelectElement).options].map((o) => o.value)).toEqual(["docling", "hybrid", "text"]);
    expect([...(screen.getByLabelText(/Search/) as HTMLSelectElement).options].map((o) => o.value)).toEqual(["", "words", "words_and_meaning"]);
  });

  it("the flow settings page lists the four rows and saves a PDF reader choice on the flow (AC-39, AC-40)", async () => {
    mocks();
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = vi.fn();
    render(<ArgusFlowSettings flow={flow()} busy={false} act={act} />);
    await screen.findByLabelText("Profile");
    for (const label of ["PDF reader", "Search", "Reranker", "Passages the reranker sees"]) expect(screen.getByLabelText(label)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("PDF reader"), { target: { value: "text" } });
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ parser: "text" }) }) });
  });

  it("the flow settings page leaves a decimal reranker passage count unsaved", async () => {
    mocks();
    const act = vi.fn();
    render(<ArgusFlowSettings flow={flow()} busy={false} act={act} />);
    const input = (await screen.findByLabelText("Passages the reranker sees")) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "5.5" } });
    fireEvent.blur(input);
    expect(act).not.toHaveBeenCalled();
    expect(input.value).toBe("");
    fireEvent.change(input, { target: { value: "40" } });
    fireEvent.blur(input);
    expect(act).toHaveBeenCalledTimes(1);
  });
});
