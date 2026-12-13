// Definitions page and Schema Workbench (spec schema-workbench, slice 3): the list, the editor, graph terms, release, New schema.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render as plainRender, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { Definitions } from "../src/features/data_hub/definitions/Definitions";
import { NewSchemaDialog } from "../src/features/data_hub/definitions/NewSchemaDialog";
import { SchemaWorkbench } from "../src/features/data_hub/definitions/SchemaWorkbench";
import type { DataPointSchema, FieldDefinition, SchemaOverviewRow } from "../src/types";

let role = "approver";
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
  role = "approver";
  window.location.hash = "";
});

const field = (id: string, over: Partial<FieldDefinition> = {}): FieldDefinition => ({
  field_id: id, name: `Field ${id}`, description: `About ${id}`, data_type: "string", extraction_instructions: `Read ${id}`, required: false,
  source_doc_types: [], seed_keywords: [], version: 1, status: "draft", ...over,
});
const schema = (version: number, fields: FieldDefinition[], over: Partial<DataPointSchema> = {}): DataPointSchema => ({
  schema_id: "sch_a", name: "Alpha", description: "", created_at: "2026-12-01", version, release_flag: false, fields, ...over,
});
const row = (over: Partial<SchemaOverviewRow>): SchemaOverviewRow => ({
  schema_id: "sch_a", name: "Alpha", workspace: "Argus", latest_version: 1, latest_released_version: null, state: "draft", field_count: 1, read_only: false, ...over,
});

/** The register as a map of versions; `getSchema` answers from it, `registerSchema` appends. */
function register(...versions: DataPointSchema[]) {
  const stored = [...versions];
  vi.spyOn(api, "getSchema").mockImplementation(async (_id, version) => {
    const found = version === undefined ? stored[stored.length - 1] : stored.find((s) => s.version === version);
    if (!found) throw new Error("404: Schema not found");
    return found;
  });
  return vi.spyOn(api, "registerSchema").mockImplementation(async (draft, base) => {
    if (base !== undefined && base !== stored[stored.length - 1].version) throw new Error("409: Alpha now has version 2. Reload before saving.");
    const saved = { ...draft, version: stored.length + 1, release_flag: false };
    stored.push(saved);
    return saved;
  });
}

describe("Definitions page", () => {
  const rows = [
    row({ schema_id: "sch_a", name: "Alpha" }),
    row({ schema_id: "sch_tax_t_v1", name: "Tax T v1", workspace: "R&D Lab", state: "released", latest_released_version: 1 }),
    row({ schema_id: "sch_transition_capex", name: "Transition capex", workspace: "Transition", state: "released", latest_released_version: 1 }),
    row({ schema_id: "sch_transition_rulebook", name: "Transition rule book", workspace: "Transition", state: "read-only", read_only: true, latest_released_version: 1 }),
  ];

  it("lists the schemas by workspace, filters them and searches by name or id (AC-59, AC-60, AC-61, AC-124)", async () => {
    vi.spyOn(api, "schemasOverview").mockResolvedValue(rows);
    render(<Definitions />);
    expect(await screen.findByRole("heading", { name: "Definitions" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Extraction" }).getAttribute("aria-selected")).toBe("true");
    expect((await screen.findAllByRole("heading", { level: 2 })).map((h) => h.textContent)).toEqual(["Argus View", "Theme Lab", "Design Studio"]);
    expect(screen.getByRole("button", { name: "Design Studio 2" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Design Studio 2" }));
    const list = () => within(screen.getByRole("navigation", { name: "Schemas" }));
    expect(list().getAllByRole("link")).toHaveLength(2);
    expect(list().queryByRole("link", { name: /Alpha/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    fireEvent.change(screen.getByLabelText("Find a schema"), { target: { value: "alp" } });
    expect(list().getAllByRole("link")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("Find a schema"), { target: { value: "sch_tr" } });
    expect(list().getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual([
      "#/definitions/extraction/sch_transition_capex", "#/definitions/extraction/sch_transition_rulebook"]);
    fireEvent.change(screen.getByLabelText("Find a schema"), { target: { value: "zzz" } });
    expect(screen.getByText("No schema matches.")).toBeTruthy();
  });

  it("opens the workbench of the chosen schema, and a viewer gets no New schema button", async () => {
    vi.spyOn(api, "schemasOverview").mockResolvedValue(rows);
    register(schema(1, [field("f1")]));
    role = "viewer";
    render(<Definitions schemaId="sch_a" />);
    expect(await screen.findByText("Alpha · schema v1 · draft")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "New schema" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit fields" })).toBeNull();
  });

  it("links back to the list from a chosen schema (narrow screens show only the pane)", async () => {
    vi.spyOn(api, "schemasOverview").mockResolvedValue(rows);
    register(schema(1, [field("f1")]));
    const { container } = render(<Definitions schemaId="sch_a" />);
    await screen.findByText("Alpha · schema v1 · draft");
    expect(screen.getByRole("link", { name: "All schemas" }).getAttribute("href")).toBe("#/definitions/extraction");
    expect(container.querySelector(".defs-split-open")).not.toBeNull();
  });

  it("offers New schema only once the overview has loaded, so a taken id is always seen", async () => {
    let resolve: (r: SchemaOverviewRow[]) => void = () => undefined;
    vi.spyOn(api, "schemasOverview").mockReturnValue(new Promise((r) => { resolve = r; }));
    render(<Definitions />);
    expect(screen.queryByRole("button", { name: "New schema" })).toBeNull();
    resolve(rows);
    expect(await screen.findByRole("button", { name: "New schema" })).toBeTruthy();
  });

  it("shows the rule book read-only, with no way to edit or release it (AC-62)", async () => {
    vi.spyOn(api, "schemasOverview").mockResolvedValue(rows);
    register(schema(1, [field("f1")], { schema_id: "sch_transition_rulebook", name: "Transition rule book", release_flag: true, released_by: "system:builtin", released_at: "2026-12-06T10:00:00Z" }));
    render(<Definitions schemaId="sch_transition_rulebook" />);
    expect(await screen.findByText("Read-only")).toBeTruthy();
    expect(screen.getByText("The rule book schema is read-only; change rule_book.json and sign it.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Edit fields" })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Start version" }));
    expect(screen.queryByRole("button", { name: /^From/ })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Release" }));
    expect(screen.queryByRole("button", { name: "Release schema" })).toBeNull();
  });

  it("asks for a schema to be chosen when none is", async () => {
    vi.spyOn(api, "schemasOverview").mockRejectedValue(new Error("500: broken"));
    render(<Definitions />);
    expect(await screen.findByText("Choose a schema, or start a new one.")).toBeTruthy();
    expect((await screen.findByRole("alert")).textContent).toBe("broken");
  });
});

describe("Schema Workbench", () => {
  it("says so when a schema has no version yet (AC-128)", async () => {
    register();
    render(<SchemaWorkbench schemaId="sch_none" />);
    expect(await screen.findByText("No version of sch_none yet.")).toBeTruthy();
  });

  it("shows another error as an alert", async () => {
    vi.spyOn(api, "getSchema").mockRejectedValue(new Error("500: broken"));
    render(<SchemaWorkbench schemaId="sch_a" />);
    expect((await screen.findByRole("alert")).textContent).toBe("broken");
  });

  it("tags new and changed fields and lists the changes against the previous version (AC-63, AC-123)", async () => {
    register(schema(1, [field("f1"), field("f2")], { release_flag: true }), schema(2, [field("f1"), field("f2", { extraction_instructions: "Use table 4." }), field("f3")]));
    const { unmount } = render(<SchemaWorkbench schemaId="sch_a" />);
    expect(await screen.findByText("Alpha · schema v2 · draft")).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("button", { name: /Field f2/ }).textContent).toContain("changed"));
    expect(screen.getByRole("button", { name: /Field f3/ }).textContent).toContain("new");
    expect(screen.getByRole("button", { name: /Field f1/ }).textContent).not.toMatch(/new|changed/);
    const changes = within(await screen.findByRole("region", { name: "Changes vs v1" }));
    expect(changes.getByText(/Changed/).textContent).toBe("Changed Field f2: extraction_instructions");
    expect(changes.getByText("Field f3")).toBeTruthy();
    unmount();
    render(<SchemaWorkbench schemaId="sch_a" version={1} />);
    expect(await screen.findByText("Alpha · schema v1 · released")).toBeTruthy();
    expect(screen.queryByRole("region", { name: /Changes vs/ })).toBeNull();
    expect(screen.queryByText("new")).toBeNull();
  });

  it("saves an edit over the version it was opened from and shows the new draft (AC-63)", async () => {
    const save = register(schema(1, [field("f1", { status: "released" })], { release_flag: true }));
    const changed = vi.fn();
    render(<SchemaWorkbench schemaId="sch_a" onChange={changed} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit fields" }));
    fireEvent.change(screen.getByLabelText("Extraction instructions"), { target: { value: "Use table 4." } });
    fireEvent.click(screen.getByRole("button", { name: "Save new draft version" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith(expect.objectContaining({
      fields: [expect.objectContaining({ field_id: "f1", version: 2, status: "draft", extraction_instructions: "Use table 4." })],
    }), 1));
    expect(await screen.findByText("Alpha · schema v2 · draft")).toBeTruthy();
    await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
    expect((await screen.findByRole("button", { name: /Field f1/ })).textContent).toContain("changed");
  });

  it("keeps the edits and shows the reason when someone saved first (AC-64)", async () => {
    register(schema(1, [field("f1")]));
    vi.spyOn(api, "registerSchema").mockRejectedValue(new Error("409: Alpha now has version 2. Reload before saving."));
    render(<SchemaWorkbench schemaId="sch_a" />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit fields" }));
    fireEvent.change(screen.getByLabelText("Extraction instructions"), { target: { value: "Mine." } });
    fireEvent.click(screen.getByRole("button", { name: "Save new draft version" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Alpha now has version 2. Reload before saving.");
    expect((screen.getByLabelText("Extraction instructions") as HTMLTextAreaElement).value).toBe("Mine.");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "Edit fields" })).toBeTruthy();
  });

  it("marks graph terms, lets one be left out and saves without it (AC-68)", async () => {
    const withTerms = field("f1", { seed_keywords: ["electrolyser", "PEM stack", "stack"], graph_keywords: ["PEM stack", "stack"] });
    const save = register(schema(1, [withTerms, field("f2", { seed_keywords: ["PEM stack"], graph_keywords: ["PEM stack"] })]));
    render(<SchemaWorkbench schemaId="sch_a" />);
    const terms = within(await screen.findByLabelText("Search terms from the graph"));
    expect(terms.getAllByText("from graph")).toHaveLength(2);
    expect(terms.queryAllByRole("button")).toHaveLength(0); // not editing: plain chips
    fireEvent.click(screen.getByRole("button", { name: "Edit fields" }));
    const chip = within(screen.getByLabelText("Search terms from the graph")).getByRole("button", { name: /PEM stack/ });
    expect(chip.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(chip);
    expect(chip.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(chip);
    expect(chip.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(chip);
    fireEvent.click(screen.getByRole("button", { name: "Save new draft version" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    const [sent] = save.mock.calls[0];
    expect(sent.fields.map((f) => [f.seed_keywords, f.graph_keywords])).toEqual([[["electrolyser", "stack"], ["stack"]], [["PEM stack"], ["PEM stack"]]]);
  });

  it("starts a draft from an older version and saves it over the latest, against the latest field versions (AC-107)", async () => {
    const save = register(
      schema(1, [field("f1", { status: "released" }), field("f2", { status: "released" })], { release_flag: true }),
      schema(2, [field("f1", { name: "F1 new", version: 2, status: "released" }), field("f2", { status: "released" })], { release_flag: true }),
    );
    render(<SchemaWorkbench schemaId="sch_a" />);
    fireEvent.click(await screen.findByRole("tab", { name: "Start version" }));
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(expect.arrayContaining(["From v1", "From v2"]));
    expect(screen.queryByRole("button", { name: /taxonomy/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "From v1" }));
    const f2 = await screen.findByRole("button", { name: /Field f2/ });
    fireEvent.click(f2);
    fireEvent.change(screen.getByLabelText("Extraction instructions"), { target: { value: "New." } });
    fireEvent.click(screen.getByRole("button", { name: "Save new draft version" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    const [sent, base] = save.mock.calls[0];
    expect(base).toBe(2);
    expect(sent.fields.map((f) => [f.name, f.version])).toEqual([["Field f1", 3], ["Field f2", 2]]);
  });

  it("regenerates an R&D Lab schema from its taxonomy with graph terms and opens the saved version (AC-106)", async () => {
    register(schema(1, [field("f1")], { release_flag: true }), schema(2, [field("f1", { seed_keywords: ["PEM"], graph_keywords: ["PEM"] })]));
    const generate = vi.spyOn(api, "generateTaxonomySchema").mockResolvedValue(schema(2, [field("f1")]));
    render(<SchemaWorkbench schemaId="sch_tax_g_v1" taxonomy={{ taxonomy_id: "tax_g", version: 1 }} />);
    fireEvent.click(await screen.findByRole("tab", { name: "Start version" }));
    fireEvent.click(screen.getByRole("button", { name: "From the ratified taxonomy with graph terms" }));
    await waitFor(() => expect(generate).toHaveBeenCalledWith("tax_g", 1, true));
    expect(await screen.findByText("Alpha · schema v2 · draft")).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Edit" }).getAttribute("aria-selected")).toBe("true");
  });

  it("lets only an approver release, after a confirmation, and says who released it (AC-69, AC-126)", async () => {
    register(schema(2, [field("f1")]));
    const release = vi.spyOn(api, "releaseSchema").mockResolvedValue(schema(2, [field("f1")], { release_flag: true, released_by: "approver1", released_at: "2026-12-08T10:00:00Z" }));
    role = "analyst";
    const { unmount } = render(<SchemaWorkbench schemaId="sch_a" />);
    fireEvent.click(await screen.findByRole("tab", { name: "Release" }));
    expect(screen.getByText("Approvers release schemas.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Release schema" })).toBeNull();
    unmount();
    role = "approver";
    render(<SchemaWorkbench schemaId="sch_a" />);
    fireEvent.click(await screen.findByRole("tab", { name: "Release" }));
    fireEvent.click(screen.getByRole("button", { name: "Release schema" }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Release schema sch_a?" })).getByRole("button", { name: "Release schema" }));
    await waitFor(() => expect(release).toHaveBeenCalledWith("sch_a", 2));
  });

  it("shows the released version's releaser and the steps still to come", async () => {
    register(schema(1, [field("f1")], { release_flag: true, released_by: "approver1", released_at: "2026-12-08T10:00:00Z" }));
    render(<SchemaWorkbench schemaId="sch_a" />);
    expect(await screen.findByText("Released by approver1 on 2026-12-08")).toBeTruthy();
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [] });
    vi.spyOn(api, "checkReport").mockRejectedValue(new Error("404: No trial run for this version yet."));
    fireEvent.click(screen.getByRole("tab", { name: "Verify" }));
    expect(await screen.findByRole("button", { name: "Run trial" })).toBeTruthy();
    vi.spyOn(api, "schemaRuns").mockResolvedValue([]);
    fireEvent.click(screen.getByRole("tab", { name: "In use" }));
    expect(await screen.findByText("No run has used this schema yet.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Release" }));
    expect(screen.getByText("This version is released and never changes.")).toBeTruthy();
  });

  it("lists the runs of the schema under In use, newest first (AC-117)", async () => {
    register(schema(2, [field("f1")]));
    vi.spyOn(api, "schemaRuns").mockResolvedValue([
      { run_id: "r2", version: 2, trial: true, status: "partially_completed", created_at: "2026-12-08T10:00:00Z" },
      { run_id: "r1", version: 1, trial: false, status: "completed", created_at: "2026-12-07T10:00:00Z" }]);
    render(<SchemaWorkbench schemaId="sch_a" />);
    fireEvent.click(await screen.findByRole("tab", { name: "In use" }));
    const rows = within(await screen.findByRole("list", { name: "Runs of this schema" })).getAllByRole("listitem");
    expect(rows.map((r) => r.textContent)).toEqual(["v2trialpartially completed2026-12-08", "v1runcompleted2026-12-07"]);
  });

  it("says why In use is empty when the runs cannot be read", async () => {
    register(schema(2, [field("f1")]));
    vi.spyOn(api, "schemaRuns").mockRejectedValue(new Error("500: boom"));
    render(<SchemaWorkbench schemaId="sch_a" />);
    fireEvent.click(await screen.findByRole("tab", { name: "In use" }));
    expect((await screen.findByRole("alert")).textContent).toContain("boom");
  });

  it("tells an approver about the last trial above Release schema and never blocks the release (AC-116, AC-135)", async () => {
    register(schema(2, [field("f1")]));
    const report = vi.spyOn(api, "checkReport").mockRejectedValue(new Error("404: No trial run for this version yet."));
    const { unmount } = render(<SchemaWorkbench schemaId="sch_a" />);
    fireEvent.click(await screen.findByRole("tab", { name: "Release" }));
    expect(await screen.findByText("No trial run for this version. You can still release.")).toBeTruthy();
    unmount();
    const base = { trial_id: "t", run_id: "r", baseline_version: null, companies: ["a", "b", "c"] } as const;
    for (const [answer, text] of [
      [{ ...base, state: "running" }, "Trial running on 3 companies."],
      [{ ...base, state: "failed" }, "The last trial failed. You can still release."],
      [{ ...base, state: "done", fields: [{ field_id: "f1", name: "Field f1", sample: 2, found: 2, cited: 0, rule_broken: 0, uncertain: 0, baseline: null,
        warnings: ["Found in 2 of 2 companies (fewer than 5)."] }] }, "Field f1: Found in 2 of 2 companies (fewer than 5)."],
    ] as const) {
      report.mockResolvedValue(answer as unknown as Awaited<ReturnType<typeof api.checkReport>>);
      const view = render(<SchemaWorkbench schemaId="sch_a" />);
      fireEvent.click(await screen.findByRole("tab", { name: "Release" }));
      const note = await screen.findByText(text);
      const button = screen.getByRole("button", { name: "Release schema" });
      expect(note.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      view.unmount();
    }
    report.mockResolvedValue({ ...base, state: "done", fields: [] });
    const asked = report.mock.calls.length;
    render(<SchemaWorkbench schemaId="sch_a" />);
    fireEvent.click(await screen.findByRole("tab", { name: "Release" }));
    await waitFor(() => expect(report.mock.calls.length).toBeGreaterThan(asked));
    expect(screen.queryByLabelText("Warnings from the last trial")).toBeNull();
  });

  it("registers a draft that is not saved yet as v1 and cannot cancel it (AC-67)", async () => {
    const save = vi.spyOn(api, "registerSchema").mockResolvedValue(schema(1, [field("f1")]));
    const changed = vi.fn();
    render(<SchemaWorkbench schemaId="sch_water_use" unsaved={schema(1, [field("f1")], { schema_id: "sch_water_use", name: "Water use" })} onChange={changed} />);
    expect(await screen.findByText("Water use · schema v1 · draft")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Cancel" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Save new draft version" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith(expect.objectContaining({ schema_id: "sch_water_use" }), undefined));
    await waitFor(() => expect(changed).toHaveBeenCalled());
  });
});

describe("New schema", () => {
  const rows = [row({ schema_id: "sch_a", name: "Alpha", latest_version: 2 }), row({ schema_id: "sch_green_copy", name: "Green copy" })];
  const open = () => {
    const created = vi.fn();
    const drafted = vi.fn();
    render(<NewSchemaDialog rows={rows} onClose={() => undefined} onCreated={created} onDrafted={drafted} />);
    return { created, drafted };
  };

  it("copies a preset under the new name, with new field ids, saved at once (AC-65, AC-118)", async () => {
    vi.spyOn(api, "listPresets").mockResolvedValue([{ preset_id: "sch_green_lowcarbon", name: "Green low carbon", field_count: 1 }]);
    vi.spyOn(api, "getPreset").mockResolvedValue(schema(1, [field("capex_share")], { schema_id: "sch_green_lowcarbon", name: "Green low carbon", release_flag: true }));
    const save = vi.spyOn(api, "registerSchema").mockResolvedValue(schema(1, []));
    const { created } = open();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Green mix" } });
    fireEvent.click(screen.getByRole("button", { name: "From a preset" }));
    await screen.findByRole("option", { name: "Green low carbon" });
    fireEvent.change(screen.getByLabelText("Preset"), { target: { value: "sch_green_lowcarbon" } });
    fireEvent.click(screen.getByRole("button", { name: "Create schema" }));
    await waitFor(() => expect(created).toHaveBeenCalledWith("sch_green_mix"));
    expect(save).toHaveBeenCalledWith(expect.objectContaining({
      schema_id: "sch_green_mix", name: "Green mix", version: 1, release_flag: false,
      fields: [expect.objectContaining({ field_id: "green_mix_capex_share", version: 1, status: "draft" })],
    }));
  });

  it("refuses a name whose id exists (AC-66)", () => {
    open();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Green  Copy!" } });
    expect(screen.getByRole("alert").textContent).toBe("A schema with id sch_green_copy exists. Choose another name.");
    fireEvent.click(screen.getByRole("button", { name: "Copy a schema" }));
    expect((screen.getByRole("button", { name: "Create schema" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("copies a chosen version of a schema (AC-122)", async () => {
    const get = vi.spyOn(api, "getSchema").mockResolvedValue(schema(1, [field("f1")]));
    const save = vi.spyOn(api, "registerSchema").mockResolvedValue(schema(1, []));
    const { created } = open();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Beta" } });
    fireEvent.click(screen.getByRole("button", { name: "Copy a schema" }));
    fireEvent.change(screen.getByLabelText("Version"), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "Create schema" }));
    await waitFor(() => expect(created).toHaveBeenCalledWith("sch_beta"));
    expect(get).toHaveBeenCalledWith("sch_a", 1);
    expect(save).toHaveBeenCalledWith(expect.objectContaining({ fields: [expect.objectContaining({ field_id: "beta_f1", name: "Field f1" })] }));
  });

  it("drafts a schema from text and hands it over unsaved, with the typed name (AC-67)", async () => {
    vi.spyOn(api, "draftSchema").mockResolvedValue(schema(1, [field("f1")], { schema_id: "sch_model_made", name: "Model's name" }));
    const { drafted } = open();
    expect((screen.getByRole("button", { name: "Draft schema" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Water use" } });
    fireEvent.change(screen.getByLabelText("What should it find?"), { target: { value: "Water withdrawn per site." } });
    fireEvent.click(screen.getByRole("button", { name: "Draft schema" }));
    await waitFor(() => expect(drafted).toHaveBeenCalledWith(expect.objectContaining({ schema_id: "sch_water_use", name: "Water use" })));
  });

  it("shows why a create failed and stays open", async () => {
    vi.spyOn(api, "draftSchema").mockRejectedValue(new Error("502: model unavailable"));
    open();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Water use" } });
    fireEvent.change(screen.getByLabelText("What should it find?"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Draft schema" }));
    expect((await screen.findByRole("alert")).textContent).toBe("model unavailable");
  });
});

it("Definitions opens a drafted schema unsaved and a created one by its id", async () => {
  vi.spyOn(api, "schemasOverview").mockResolvedValue([row({})]);
  vi.spyOn(api, "listPresets").mockResolvedValue([{ preset_id: "p", name: "Preset", field_count: 1 }]);
  vi.spyOn(api, "getPreset").mockResolvedValue(schema(1, [field("f1")]));
  vi.spyOn(api, "registerSchema").mockResolvedValue(schema(1, []));
  render(<Definitions />);
  fireEvent.click(await screen.findByRole("button", { name: "New schema" }));
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Gamma" } });
  fireEvent.click(screen.getByRole("button", { name: "From a preset" }));
  await screen.findByRole("option", { name: "Preset" });
  fireEvent.change(screen.getByLabelText("Preset"), { target: { value: "p" } });
  fireEvent.click(screen.getByRole("button", { name: "Create schema" }));
  await waitFor(() => expect(window.location.hash).toBe("#/definitions/extraction/sch_gamma"));
});
