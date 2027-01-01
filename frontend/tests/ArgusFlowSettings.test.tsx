// The Settings part of the Extraction Profile step: the settings template, every setting of the run, and keeping them as a template (argus-target-state slice 8, AC-66).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { typedApi } from "../src/api/typedClient";
import { api } from "../src/api/client";
import { FlowSetup } from "../src/components/argus/FlowSetup";
import type { ArgusFlow, ArgusProfile, ArgusProfileSettings } from "../src/types";

HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); }; // jsdom has none

const base: ArgusProfileSettings = { mode: "normal", passages_per_field: 12, batch_size: 0, send_below_score: 0.6, model: null, ocr: "auto", cost_limit_usd: 25,
  parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null, reading: null, pages_per_field: null,
  read_together: null, fields_per_call: null, ask_again: null, second_model: null, critical_review: null, quote_match: null, tagged_first: null, vision_model: null };
const PROFILES: ArgusProfile[] = [
  { name: "Standard", default: true, settings: base },
  { name: "Quick", default: false, settings: { ...base, mode: "cheap", passages_per_field: 3 } },
  { name: "Thorough", default: false, settings: { ...base, mode: "max", passages_per_field: 20 } },
];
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

describe("Settings of an extraction", () => {
  const flow = (settings: Record<string, unknown> = {}, overrides: Record<string, unknown> = {}) => ({
    flow_id: "f1", step: 3, companies: [], files: [], repeat: {}, repeat_rows: [], schema_choice: null,
    settings: { mode: "normal", batch: false, evidence_passages: null, profile: null, overrides: { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null, ...overrides }, ...settings },
  }) as unknown as ArgusFlow;
  const FAST = { name: "Fast (CPU)", settings: { ...base, parser: "hybrid" as const } };
  const APP = { parser: "docling", search: "words_and_meaning", reranker: "off", rerank_candidates: 30, reading: "passages", pages_per_field: 6, read_together: "groups", fields_per_call: 30, ask_again: true, second_model: null, critical_review: false, quote_match: 0.92, tagged_first: true, vision_model: "gemini-helium" };
  function setup(f: ArgusFlow, profiles = PROFILES, role = "analyst") {
    vi.spyOn(api, "listArgusProfiles").mockResolvedValue(profiles);
    vi.spyOn(api, "listArgusProfileTemplates").mockResolvedValue([FAST]);
    vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "a", name: "a", role } as never);
    vi.spyOn(typedApi, "GET").mockResolvedValue({ data: { cheap: APP, normal: APP }, response: new Response() } as never);
    pipeline();
    const act = vi.fn();
    render(<FlowSetup flow={f} busy={false} act={act} />);
    return act;
  }

  it("shows the default profile and its settings (AC-66)", async () => {
    setup(flow());
    const select = (await screen.findByLabelText("Settings template")) as HTMLSelectElement;
    expect(select.value).toBe("Standard");
    expect((screen.getByLabelText("Passages per field") as HTMLSelectElement).value).toBe("12");
    expect((screen.getByLabelText("Mode") as HTMLSelectElement).value).toBe("normal");
  });

  it("changes the settings rows when another profile is chosen, and saves that choice on the flow (AC-66)", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow({ profile: "Quick" }));
    const act = setup(flow({ profile: "Quick" }));
    expect(((await screen.findByLabelText("Settings template")) as HTMLSelectElement).value).toBe("Quick");
    expect((screen.getByLabelText("Passages per field") as HTMLSelectElement).value).toBe("3");
    expect((screen.getByLabelText("Mode") as HTMLSelectElement).value).toBe("cheap");
    fireEvent.change(screen.getByLabelText("Settings template"), { target: { value: "Thorough" } });
    expect(act).toHaveBeenCalledTimes(1);
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Thorough" }) });
  });

  it.each([[true, /also read, on the graphics card/], [false, /cannot be read here/]])("the reader for tables in pictures says whether it can run (graphics card: %s)", async (available, note) => {
    setup(flow({}, { parser: "docling_pictures" }));
    vi.mocked(typedApi.GET).mockImplementation(async (path: string) => ({ data: path.endsWith("picture-tables") ? { available } : { normal: APP }, response: new Response() }) as never);
    expect(await screen.findByText(note)).toBeTruthy();
    expect((screen.getByLabelText("PDF reader") as HTMLSelectElement).value).toBe("docling_pictures");
  });

  it("a change in a row is an override for this run only", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow({ profile: "Quick" }));
    await screen.findByLabelText("Settings template");
    fireEvent.change(screen.getByLabelText("Passages per field"), { target: { value: "5" } });
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Quick", overrides: expect.objectContaining({ passages_per_field: 5, mode: null }) }) });
  });

  it("what the model reads: passages are the app's default, whole pages and their number are overrides", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow({ profile: "Quick" }));
    await screen.findByLabelText("Settings template");
    const options = (label: string) => [...(screen.getByLabelText(label) as HTMLSelectElement).options].map((o) => o.text);
    await waitFor(() => expect(options("What the model reads")).toEqual(["Best passages (default)", "Whole pages", "Checked numbers and sentences"]));
    expect(options("Pages per field").slice(0, 3)).toEqual(["6 (default)", "1", "3"]);
    fireEvent.change(screen.getByLabelText("What the model reads"), { target: { value: "pages" } });
    fireEvent.change(screen.getByLabelText("Pages per field"), { target: { value: "8" } });
    await act.mock.calls[0][0]();
    await act.mock.calls[1][0]();
    expect(patch).toHaveBeenNthCalledWith(1, "f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ reading: "pages" }) }) });
    expect(patch).toHaveBeenNthCalledWith(2, "f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ pages_per_field: 8 }) }) });
  });

  it("when the model reads what code checked, a run says which fields share a call and how many at most", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow({}, { reading: "checked" }));
    const together = (await screen.findByLabelText("Fields read together")) as HTMLSelectElement;
    await waitFor(() => expect([...together.options].map((o) => o.text)).toEqual(["By schema group (default)", "As many as fit", "One field per call"]));
    expect(screen.queryByLabelText("Fields per call")).toBeNull();
    fireEvent.change(screen.getByLabelText("Fields per call, at most"), { target: { value: "20" } });
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ reading: "checked", fields_per_call: 20 }) }) });
  });

  it("when the model reads what code checked, a run can keep the first answer instead of asking again", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow({}, { reading: "checked" }));
    const again = (await screen.findByLabelText("Ask again when unsure")) as HTMLSelectElement;
    await waitFor(() => expect([...again.options].map((o) => o.text)).toEqual(["On (default)", "Off"]));
    fireEvent.change(again, { target: { value: "off" } });
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ reading: "checked", ask_again: false }) }) });
  });

  it("a second model is off once the model reads what code checked, and the verifier model then reads only the lists", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow({}, { reading: "checked" }));
    const second = (await screen.findByLabelText("Second model checks")) as HTMLSelectElement;
    await waitFor(() => expect([...second.options].map((o) => o.text)).toEqual(["Off (default)", "On", "Only values still open"]));
    expect(screen.getByText("Lists in a schema are read by the verifier model alone.")).toBeTruthy();
    expect(screen.getByLabelText("Verifier model")).toBeTruthy();
    expect(screen.queryByLabelText("Adjudicator model")).toBeNull();
    fireEvent.change(second, { target: { value: "on" } });
    fireEvent.change(screen.getByLabelText("Tagged SEC values first"), { target: { value: "off" } });
    for (const [save] of act.mock.calls) await save();
    expect(patch).toHaveBeenNthCalledWith(1, "f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ second_model: true }) }) });
    expect(patch).toHaveBeenNthCalledWith(2, "f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ tagged_first: false }) }) });
  });

  it("turns the critical review on, which needs the verifier model but no adjudicator", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow({}, { second_model: false }));
    const review = (await screen.findByLabelText("Critical review")) as HTMLSelectElement;
    await waitFor(() => expect(review.selectedOptions[0].text).toBe("Off (default)"));
    fireEvent.change(review, { target: { value: "on" } });
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ critical_review: true }) }) });
    cleanup();
    setup(flow({}, { second_model: false, critical_review: true }));
    expect(((await screen.findByLabelText("Critical review")) as HTMLSelectElement).selectedOptions[0].text).toBe("On");
    expect(screen.getByLabelText("Verifier model")).toBeTruthy();
    expect(screen.queryByLabelText("Adjudicator model")).toBeNull();
  });

  it("a second model that reads only what is open needs its own model and no adjudicator", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow({}, { reading: "checked", second_model: "open" }));
    const second = (await screen.findByLabelText("Second model checks")) as HTMLSelectElement;
    expect(second.selectedOptions[0].text).toBe("Only values still open");
    expect(screen.getByLabelText("Verifier model")).toBeTruthy();
    expect(screen.queryByLabelText("Adjudicator model")).toBeNull();
    fireEvent.change(second, { target: { value: "on" } });
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ second_model: true }) }) });
  });

  it("one field per call needs no number of fields", async () => {
    setup(flow({}, { reading: "checked", read_together: "single" }));
    await screen.findByLabelText("Fields read together");
    expect(screen.queryByLabelText("Fields per call, at most")).toBeNull();
  });

  it("choosing the quality Max alone takes Max's evidence count and review score", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow());
    await screen.findByLabelText("Settings template");
    await waitFor(() => expect(vi.mocked(api.getExtractionPipeline)).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 0));
    fireEvent.change(screen.getByLabelText("Mode"), { target: { value: "max" } });
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Standard", overrides: expect.objectContaining({ mode: "max", passages_per_field: 20, send_below_score: 0.8 }) }) });
  });

  it("lists the rows of the profile keys and saves a PDF reader choice as this run's override only (AC-31, AC-32, AC-39, AC-40)", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const update = vi.spyOn(api, "updateArgusProfile");
    const act = setup(flow());
    await screen.findByLabelText("Settings template");
    for (const label of ["PDF reader", "Search", "Reranker", "Passages the reranker sees"]) expect(screen.getByLabelText(label)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("PDF reader"), { target: { value: "text" } });
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ parser: "text" }) }) });
    expect(update).not.toHaveBeenCalled();
  });

  it("offers the default only for a key the profile leaves unset", async () => {
    setup(flow(), [{ name: "Standard", default: true, settings: { ...base, parser: "hybrid" } }]);
    await screen.findByLabelText("Settings template");
    expect([...(screen.getByLabelText("PDF reader") as HTMLSelectElement).options].map((o) => o.value)).toEqual(["docling", "hybrid", "text", "docling_pictures"]);
    // the default is named by its own value once the app's settings are read, and is not listed a second time
    await waitFor(() => expect([...(screen.getByLabelText("Search") as HTMLSelectElement).options].map((o) => [o.value, o.text])).toEqual([["", "Words and meaning (default)"], ["words", "Words"]]));
  });

  const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;

  it("lists every setting of a template in four groups", async () => {
    setup(flow());
    await screen.findByLabelText("Settings template");
    expect(screen.getAllByRole("heading").map((h) => h.textContent)).toEqual(["Scope", "Documents", "Extraction", "Verification"]);
    for (const label of ["Read scanned pages (OCR)", "Extractor model", "Fields per call", "Verifier model", "Adjudicator model", "Send to review below score"]) expect(screen.getByLabelText(label)).toBeTruthy();
  });

  it("saves a model name without the spaces around it once the field is left, and an unchanged one not at all", async () => {
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow());
    const model = await screen.findByLabelText("Verifier model");
    fireEvent.blur(model);
    expect(act).not.toHaveBeenCalled();
    fireEvent.change(model, { target: { value: " m-v " } });
    fireEvent.blur(model);
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ overrides: expect.objectContaining({ verifier_model: "m-v" }) }) });
  });

  it("keeps a model name typed in the moment the field appears", async () => {
    const act = setup(flow());
    await new Promise<void>((done) => {
      new MutationObserver((_, seen) => { // runs before the effects of the render that adds the field
        const model = screen.queryByLabelText("Verifier model");
        if (!model) return;
        seen.disconnect();
        fireEvent.change(model, { target: { value: "m-v" } });
        fireEvent.blur(model);
        done();
      }).observe(document.body, { childList: true, subtree: true });
    });
    expect(act).toHaveBeenCalledTimes(1);
  });

  it("keeps the settings as they stand as a template and uses it", async () => {
    const create = vi.spyOn(api, "createArgusProfile").mockResolvedValue(PROFILES[0]);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow({}, { passages_per_field: 5 }));
    await waitFor(() => expect(button("Save as template").disabled).toBe(false));
    fireEvent.click(button("Save as template"));
    fireEvent.change(screen.getByLabelText("Name of the template"), { target: { value: " Five " } });
    fireEvent.click(button("Save"));
    await waitFor(() => expect(create).toHaveBeenCalledWith("Five", { ...base, passages_per_field: 5 }));
    await waitFor(() => expect(act).toHaveBeenCalledTimes(1));
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Five", overrides: expect.objectContaining({ passages_per_field: null }) }) });
  });

  it("says Replace for a name that is taken and writes over that template", async () => {
    const update = vi.spyOn(api, "updateArgusProfile").mockResolvedValue(PROFILES[1]);
    setup(flow());
    await waitFor(() => expect(button("Save as template").disabled).toBe(false));
    fireEvent.click(button("Save as template"));
    fireEvent.change(screen.getByLabelText("Name of the template"), { target: { value: "Quick" } });
    fireEvent.click(button("Replace"));
    await waitFor(() => expect(update).toHaveBeenCalledWith("Quick", base));
  });

  it("shows why a template could not be saved and keeps the name", async () => {
    vi.spyOn(api, "createArgusProfile").mockRejectedValue(new Error("422: The reranker needs search by words and meaning."));
    setup(flow());
    await waitFor(() => expect(button("Save as template").disabled).toBe(false));
    fireEvent.click(button("Save as template"));
    fireEvent.change(screen.getByLabelText("Name of the template"), { target: { value: "X" } });
    fireEvent.click(button("Save"));
    expect((await screen.findByRole("alert")).textContent).toContain("The reranker needs search");
    expect((screen.getByLabelText("Name of the template") as HTMLInputElement).value).toBe("X");
    fireEvent.click(button("Cancel"));
    expect(button("Save as template")).toBeTruthy();
  });

  it("makes the chosen template the default without touching the extraction, and deletes it once confirmed", async () => {
    const make = vi.spyOn(api, "makeArgusProfileDefault").mockResolvedValue();
    const del = vi.spyOn(api, "deleteArgusProfile").mockResolvedValue();
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow({ profile: "Quick" }));
    await waitFor(() => expect(button("Make default").disabled).toBe(false));
    fireEvent.click(button("Make default"));
    await waitFor(() => expect(make).toHaveBeenCalledWith("Quick"));
    await waitFor(() => expect(button("Delete").disabled).toBe(false));
    expect(act).not.toHaveBeenCalled();
    fireEvent.click(button("Delete"));
    const asked = () => within(screen.getByRole("alertdialog", { name: "Delete the template Quick?" }));
    fireEvent.click(asked().getByRole("button", { name: "Cancel" }));
    expect(del).not.toHaveBeenCalled();
    fireEvent.click(button("Delete"));
    fireEvent.click(asked().getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(del).toHaveBeenCalledWith("Quick"));
    await waitFor(() => expect(act).toHaveBeenCalledTimes(1));
    await act.mock.calls[0][0]();
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Standard" }) });
  });

  it("does not offer to delete or promote the default template", async () => {
    setup(flow());
    await waitFor(() => expect(button("Save as template").disabled).toBe(false));
    expect([button("Make default").disabled, button("Delete").disabled]).toEqual([true, true]);
  });

  it("stores a ready-made template once it is chosen", async () => {
    const create = vi.spyOn(api, "createArgusProfile").mockResolvedValue({ ...FAST, default: false });
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue(flow());
    const act = setup(flow());
    await screen.findByRole("option", { name: "Fast (CPU)" });
    fireEvent.change(screen.getByLabelText("Settings template"), { target: { value: "Fast (CPU)" } });
    await act.mock.calls[0][0]();
    expect(create).toHaveBeenCalledWith("Fast (CPU)", FAST.settings);
    expect(patch).toHaveBeenCalledWith("f1", { settings: expect.objectContaining({ profile: "Fast (CPU)" }) });
  });

  it("a viewer cannot change the templates", async () => {
    setup(flow({ profile: "Quick" }), PROFILES, "viewer");
    await screen.findByLabelText("Settings template");
    await waitFor(() => expect(vi.mocked(api.getMe)).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 0));
    expect(["Save as template", "Make default", "Delete"].map((n) => button(n).disabled)).toEqual([true, true, true]);
  });
});
