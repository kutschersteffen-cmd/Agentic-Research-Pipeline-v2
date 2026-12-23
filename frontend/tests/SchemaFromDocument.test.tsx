// Schema from a document, slice 2 (spec schema-from-document): the `From a document` route, the Drafts section and a draft in the workbench.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render as plainRender, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { Definitions } from "../src/features/data_hub/definitions/Definitions";
import { NewSchemaDialog } from "../src/features/data_hub/definitions/NewSchemaDialog";
import { returnAddress, reportLine } from "../src/features/data_hub/definitions/schemaEdit";
import type { DataPointSchema, FieldDefinition, SchemaDraft, SchemaDraftRow, SchemaOverviewRow } from "../src/types";

let role = "analyst";
vi.mock("../src/lib/reviewer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/reviewer")>(),
  useMe: () => ({ user_id: "u", name: "U", role }),
}));

HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };
HTMLDialogElement.prototype.close = function close() { this.removeAttribute("open"); this.dispatchEvent(new Event("close")); };

const render = (ui: ReactElement) => plainRender(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  role = "analyst";
  window.location.hash = "";
});

const QUOTE = "The undertaking shall disclose its transition plan";
const field = (id: string, over: Partial<FieldDefinition> = {}): FieldDefinition => ({
  field_id: id, name: `Field ${id}`, description: `About ${id}`, data_type: "boolean", extraction_instructions: `Read ${id}`, required: false,
  source_doc_types: [], seed_keywords: [], version: 1, status: "draft", ...over,
});
const drafted = (): DataPointSchema => ({
  schema_id: "sch_alpha", name: "Alpha", description: "", created_at: "2026-12-13", version: 1, release_flag: false,
  fields: [
    field("f1", { source_refs: [{ document_id: "srcdoc_1", title: "fixture", page: 2, quote: QUOTE }] }),
    field("f2", { source_refs: [{ document_id: "srcdoc_1", title: "fixture", page: null, quote: "Plain html quote" }] }),
  ],
});
const draft = (over: Partial<SchemaDraft> = {}): SchemaDraft => ({
  draft_id: "sdr_aaaaaaaaaaaa", run_id: "run_1", name: "Alpha", schema_id: "sch_alpha", status: "done", message: null,
  progress: { windows_done: 1, windows_total: 1 }, document: { document_id: "srcdoc_1", title: "fixture", suffix: ".pdf", pages: 3 },
  kind: "disclosures", focus: null, framework_id: null,
  report: { windows: 1, proposed: 2, dropped_unverified: 0, merged: 0, cut: 0, truncated: false, fields: 2 }, schema: drafted(), ...over,
});
const row = (over: Partial<SchemaDraftRow>): SchemaDraftRow => ({
  draft_id: "sdr_a", name: "Alpha", schema_id: "sch_alpha", status: "done", message: null, created_at: "2026-12-13T00:00:00Z", framework_id: null, ...over,
});
const overviewRow: SchemaOverviewRow = {
  schema_id: "sch_x", name: "Existing", workspace: "Argus", latest_version: 1, latest_released_version: null, state: "draft", field_count: 1, read_only: false,
};

const pdf = () => new File(["%PDF-1.4"], "fixture.pdf", { type: "application/pdf" });
function chooseDocument(name = "Alpha") {
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: name } });
  fireEvent.click(screen.getByRole("button", { name: "From a document" }));
  const file = screen.getByLabelText("File") as HTMLInputElement;
  fireEvent.change(file, { target: { files: [pdf()] } });
  return file;
}

describe("New schema, From a document", () => {
  const dialog = (over: Partial<Parameters<typeof NewSchemaDialog>[0]> = {}) =>
    render(<NewSchemaDialog rows={[overviewRow]} onClose={vi.fn()} onCreated={vi.fn()} onDrafted={vi.fn()} onDocumentStarted={vi.fn()} onDocumentReady={vi.fn()} {...over} />);

  it("lists four routes with the document second, and shows the file, kind, focus and licence note (AC-30, AC-31)", () => {
    dialog();
    const routes = within(screen.getByRole("group", { name: "How to start" })).getAllByRole("button").map((b) => b.textContent);
    expect(routes).toEqual(["From text", "From a document", "From a preset", "Copy a schema"]);
    fireEvent.click(screen.getByRole("button", { name: "From a document" }));
    expect((screen.getByLabelText("File") as HTMLInputElement).accept).toBe(".pdf,.docx,.html,.htm");
    const kind = screen.getByLabelText("Kind") as HTMLSelectElement;
    expect([...kind.options].map((o) => o.textContent)).toEqual(["Technical criteria", "Disclosure requirements"]);
    expect(kind.value).toBe("disclosures");
    expect((screen.getByLabelText("Focus (optional)") as HTMLInputElement).maxLength).toBe(500);
    expect(screen.getByText("Use standards you may share, such as EU law, TPT or TNFD. ISO texts are not licensed.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Draft" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("starts the draft with the file, name, kind and focus, then shows what it is reading (AC-35a)", async () => {
    const start = vi.spyOn(api, "startSchemaDraft").mockResolvedValue({ draft_id: "sdr_aaaaaaaaaaaa", run_id: "run_1", schema_id: "sch_alpha" });
    vi.spyOn(api, "getSchemaDraft").mockResolvedValue(draft({ status: "running", progress: { windows_done: 0, windows_total: 1 }, report: null, schema: null }));
    const onDocumentStarted = vi.fn();
    dialog({ onDocumentStarted });
    chooseDocument();
    fireEvent.change(screen.getByLabelText("Kind"), { target: { value: "criteria" } });
    fireEvent.change(screen.getByLabelText("Focus (optional)"), { target: { value: " Activity 4.1 only " } });
    fireEvent.click(screen.getByRole("button", { name: "Draft" }));
    expect(await screen.findByText("Reading fixture: 0 of 1 parts")).toBeTruthy();
    expect(start).toHaveBeenCalledWith({ file: expect.any(File), name: "Alpha", kind: "criteria", focus: "Activity 4.1 only" });
    expect(onDocumentStarted).toHaveBeenCalledTimes(1);
  });

  it("says Reading <title> until the windows are cut, using the file name before the draft answers", async () => {
    vi.spyOn(api, "startSchemaDraft").mockResolvedValue({ draft_id: "sdr_aaaaaaaaaaaa", run_id: "run_1", schema_id: "sch_alpha" });
    vi.spyOn(api, "getSchemaDraft").mockResolvedValue(draft({ status: "running", progress: null, report: null, schema: null }));
    dialog();
    chooseDocument();
    fireEvent.click(screen.getByRole("button", { name: "Draft" }));
    expect(await screen.findByText("Reading fixture…")).toBeTruthy();
    expect(screen.getByText(/drafting goes on/)).toBeTruthy();
  });

  it("hands a finished draft to onDocumentReady and says why a failed one failed (AC-35b)", async () => {
    vi.spyOn(api, "startSchemaDraft").mockResolvedValue({ draft_id: "sdr_aaaaaaaaaaaa", run_id: "run_1", schema_id: "sch_alpha" });
    const get = vi.spyOn(api, "getSchemaDraft").mockResolvedValue(draft());
    const onDocumentReady = vi.fn();
    dialog({ onDocumentReady });
    chooseDocument();
    fireEvent.click(screen.getByRole("button", { name: "Draft" }));
    await waitFor(() => expect(onDocumentReady).toHaveBeenCalledWith("sdr_aaaaaaaaaaaa"));
    cleanup();
    get.mockResolvedValue(draft({ status: "failed", message: "Model unavailable.", report: null, schema: null }));
    vi.spyOn(api, "startSchemaDraft").mockResolvedValue({ draft_id: "sdr_bbbbbbbbbbbb", run_id: "run_2", schema_id: "sch_beta" });
    dialog();
    chooseDocument("Beta");
    fireEvent.click(screen.getByRole("button", { name: "Draft" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Drafting failed. Model unavailable.");
  });

  it("shows the server's message when the draft cannot start, and keeps the form", async () => {
    vi.spyOn(api, "startSchemaDraft").mockRejectedValue(new Error("422: This PDF cannot be read."));
    dialog();
    chooseDocument();
    fireEvent.click(screen.getByRole("button", { name: "Draft" }));
    expect((await screen.findByRole("alert")).textContent).toBe("This PDF cannot be read.");
    expect(screen.getByLabelText("File")).toBeTruthy();
  });

  it("does not offer Draft while the name matches a registered schema", () => {
    dialog();
    chooseDocument("x");
    expect(screen.getByRole("alert").textContent).toContain("A schema with id sch_x exists");
    expect((screen.getByRole("button", { name: "Draft" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("Drafts section and a draft in the workbench", () => {
  const open = (search: string, drafts: SchemaDraftRow[] = []) => {
    vi.spyOn(api, "schemasOverview").mockResolvedValue([overviewRow]);
    vi.spyOn(api, "listSchemaDrafts").mockResolvedValue({ drafts });
    return render(<Definitions search={search} />);
  };

  it("lists each draft as drafting, ready to review (a link) or failed with its message (AC-32, AC-35b)", async () => {
    open("", [
      row({ draft_id: "sdr_a", name: "Alpha", status: "running" }),
      row({ draft_id: "sdr_b", name: "Beta", status: "done" }),
      row({ draft_id: "sdr_c", name: "Gamma", status: "failed", message: "Model unavailable." }),
      row({ draft_id: "sdr_d", name: "Delta", status: "failed" }),
    ]);
    const section = await screen.findByRole("region", { name: "Drafts" });
    expect(within(section).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Alpha, drafting", "Beta, ready to review", "Gamma, failed: Model unavailable.", "Delta, failed"]);
    expect(within(section).getByRole("link", { name: "Beta, ready to review" }).getAttribute("href")).toBe("#/definitions/extraction?draft=sdr_b");
    expect(within(section).getAllByRole("link")).toHaveLength(1);
  });

  it("lists the ten newest drafts and counts the rest", async () => {
    open("", Array.from({ length: 12 }, (_, i) => row({ draft_id: `sdr_${i}`, name: `Draft ${String(i).padStart(2, "0")}`, created_at: `2026-12-13T00:${String(i).padStart(2, "0")}:00Z` })));
    const section = await screen.findByRole("region", { name: "Drafts" });
    const names = within(section).getAllByRole("listitem").map((li) => li.textContent);
    expect(names).toHaveLength(10);
    expect(names[0]).toBe("Draft 11, ready to review");
    expect(names[9]).toBe("Draft 02, ready to review");
    expect(within(section).getByText("and 2 more")).toBeTruthy();
  });

  it("has no Drafts section without drafts", async () => {
    open("");
    await screen.findByText("Existing");
    expect(screen.queryByRole("region", { name: "Drafts" })).toBeNull();
  });

  it("opens a ready draft unregistered with its report line and each field's sources (AC-33, AC-33d)", async () => {
    vi.spyOn(api, "getSchemaDraft").mockResolvedValue(draft());
    open("?draft=sdr_aaaaaaaaaaaa");
    expect(await screen.findByText("2 fields from 1 parts; 0 merged, 0 dropped without a matching quote")).toBeTruthy();
    const sources = await screen.findByRole("region", { name: "Sources" });
    expect(within(sources).getByText(`p. 2: "${QUOTE}"`)).toBeTruthy();
    const link = within(sources).getByRole("link", { name: "Open document" });
    expect(link.getAttribute("href")).toContain("/api/extraction/schema-drafts/sdr_aaaaaaaaaaaa/document");
    fireEvent.click(screen.getByRole("button", { name: /Field f2/ }));
    expect(within(await screen.findByRole("region", { name: "Sources" })).getByText('"Plain html quote"')).toBeTruthy();
  });

  it("puts the report line under the schema name, not above it", async () => {
    vi.spyOn(api, "getSchemaDraft").mockResolvedValue(draft());
    open("?draft=sdr_aaaaaaaaaaaa");
    const report = await screen.findByText("2 fields from 1 parts; 0 merged, 0 dropped without a matching quote");
    const name = screen.getByText(/Alpha · schema v1/);
    expect(name.compareDocumentPosition(report) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("gives a viewer no Save button and no editable fields on a draft", async () => {
    role = "viewer";
    vi.spyOn(api, "getSchemaDraft").mockResolvedValue(draft());
    open("?draft=sdr_aaaaaaaaaaaa");
    expect(await screen.findByText("Analysts and approvers save drafts.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save new draft version" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
  });

  it("names a truncated draft's cut", () => {
    expect(reportLine({ windows: 4, proposed: 400, dropped_unverified: 7, merged: 12, cut: 20, truncated: true, fields: 300 }))
      .toBe("300 fields from 4 parts; 12 merged, 7 dropped without a matching quote; cut at 300 fields");
  });

  it("saves the draft as v1, marks it saved and opens the schema (AC-34)", async () => {
    vi.spyOn(api, "getSchemaDraft").mockResolvedValue(draft());
    const register = vi.spyOn(api, "registerSchema").mockImplementation(async (s) => ({ ...s, version: 1 }));
    const mark = vi.spyOn(api, "markSchemaDraftSaved").mockResolvedValue({ draft_id: "sdr_aaaaaaaaaaaa", status: "saved" });
    open("?draft=sdr_aaaaaaaaaaaa");
    fireEvent.click(await screen.findByRole("button", { name: "Save new draft version" }));
    await waitFor(() => expect(window.location.hash).toBe("#/definitions/extraction/sch_alpha"));
    expect(register).toHaveBeenCalledTimes(1);
    expect(register.mock.calls[0][0].schema_id).toBe("sch_alpha");
    expect(register.mock.calls[0][0].fields[0].source_refs?.[0].quote).toBe(QUOTE);
    expect(register.mock.calls[0][1]).toBeUndefined();
    expect(mark).toHaveBeenCalledWith("sdr_aaaaaaaaaaaa", "sch_alpha");
  });

  it("goes back to the address it came from, with the schema and draft added (return)", async () => {
    vi.spyOn(api, "getSchemaDraft").mockResolvedValue(draft());
    vi.spyOn(api, "registerSchema").mockImplementation(async (s) => ({ ...s, version: 1 }));
    vi.spyOn(api, "markSchemaDraftSaved").mockResolvedValue({ draft_id: "sdr_aaaaaaaaaaaa", status: "saved" });
    open(`?draft=sdr_aaaaaaaaaaaa&return=${encodeURIComponent("#/transitionIntel/frameworks/fw_1?step=2")}`);
    fireEvent.click(await screen.findByRole("button", { name: "Save new draft version" }));
    await waitFor(() => expect(window.location.hash).toBe("#/transitionIntel/frameworks/fw_1?step=2&schema=sch_alpha&draft=sdr_aaaaaaaaaaaa"));
  });

  it("keeps the page and says so when the registered schema's draft cannot be marked saved", async () => {
    vi.spyOn(api, "getSchemaDraft").mockResolvedValue(draft());
    vi.spyOn(api, "registerSchema").mockImplementation(async (s) => ({ ...s, version: 1 }));
    vi.spyOn(api, "markSchemaDraftSaved").mockRejectedValue(new Error("409: Only a finished draft can be saved."));
    open("?draft=sdr_aaaaaaaaaaaa");
    fireEvent.click(await screen.findByRole("button", { name: "Save new draft version" }));
    expect((await screen.findByText(/sch_alpha is saved, but its draft could not be marked saved: Only a finished draft can be saved\./)).getAttribute("role")).toBe("alert");
    expect(window.location.hash).toBe("");
  });

  it("says where a draft is when it is not ready, saved, or gone", async () => {
    const get = vi.spyOn(api, "getSchemaDraft").mockResolvedValue(draft({ status: "running", progress: null, report: null, schema: null }));
    const view = open("?draft=sdr_aaaaaaaaaaaa");
    expect(await screen.findByText("Drafting Alpha…")).toBeTruthy();
    view.unmount();
    get.mockResolvedValue(draft({ status: "failed", message: "Model unavailable.", report: null, schema: null }));
    open("?draft=sdr_aaaaaaaaaaaa").unmount();
    get.mockResolvedValue(draft({ status: "saved", schema: null }));
    const saved = open("?draft=sdr_aaaaaaaaaaaa");
    expect((await screen.findByRole("link", { name: "sch_alpha" })).getAttribute("href")).toBe("#/definitions/extraction/sch_alpha");
    saved.unmount();
    get.mockRejectedValue(new Error("404: Draft not found"));
    open("?draft=sdr_000000000000");
    expect(await screen.findByText("This draft does not exist or has expired.")).toBeTruthy();
  });

  it("reads a failed draft's message in the pane", async () => {
    vi.spyOn(api, "getSchemaDraft").mockResolvedValue(draft({ status: "failed", message: "Model unavailable.", report: null, schema: null }));
    open("?draft=sdr_aaaaaaaaaaaa");
    expect(await screen.findByText("Drafting Alpha failed. Model unavailable.")).toBeTruthy();
  });

  it("shows a draft's way out when it cannot be read for another reason", async () => {
    vi.spyOn(api, "getSchemaDraft").mockRejectedValue(new Error("500: Something broke"));
    open("?draft=sdr_aaaaaaaaaaaa");
    expect(await screen.findByText("Something broke")).toBeTruthy();
  });

  it("keeps the schema in the address when both are given", async () => {
    const get = vi.spyOn(api, "getSchemaDraft");
    vi.spyOn(api, "schemasOverview").mockResolvedValue([overviewRow]);
    vi.spyOn(api, "listSchemaDrafts").mockResolvedValue({ drafts: [] });
    vi.spyOn(api, "getSchema").mockResolvedValue({ ...drafted(), schema_id: "sch_x", name: "Existing" });
    render(<Definitions schemaId="sch_x" search="?draft=sdr_aaaaaaaaaaaa" />);
    expect(await screen.findByText(/Existing · schema v1/)).toBeTruthy();
    expect(get).not.toHaveBeenCalled();
  });
});

describe("returnAddress", () => {
  it("adds schema and draft to the query of an address in this app", () => {
    expect(returnAddress("#/a/b", "sch_x", "sdr_1")).toBe("/a/b?schema=sch_x&draft=sdr_1");
    expect(returnAddress("/a/b?step=2&schema=old", "sch_x", "sdr_1")).toBe("/a/b?step=2&schema=sch_x&draft=sdr_1");
  });

  it("refuses anything that is not an address in this app", () => {
    expect(returnAddress(null, "sch_x", "sdr_1")).toBeNull();
    expect(returnAddress("https://example.com/x", "sch_x", "sdr_1")).toBeNull();
    expect(returnAddress("//example.com", "sch_x", "sdr_1")).toBeNull();
  });
});
