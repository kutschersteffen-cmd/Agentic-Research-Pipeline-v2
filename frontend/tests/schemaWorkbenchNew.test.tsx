// New schema and its draft (spec schema-workbench-a, slice 2): the four ways to start, progress, failure, and what the window shows of a draft.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { draftSteps } from "../src/features/transition/workbench/schemaStart";
import { WorkbenchScreen } from "../src/features/transition/workbench/WorkbenchScreen";
import { canLeave } from "../src/lib/leaveGuard";
import { referenceLibraryApi } from "../src/lib/referenceLibrary";
import type { DataPointSchema, FieldDefinition, SchemaDraft, SchemaOverviewRow } from "../src/types";

HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };
HTMLDialogElement.prototype.close = function close() { this.removeAttribute("open"); };

let role = "analyst";
vi.mock("../src/lib/reviewer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/reviewer")>(),
  useMe: () => ({ user_id: "u", name: "U", role }),
}));

const field = (id: string, name: string, over: Partial<FieldDefinition> = {}): FieldDefinition => ({
  field_id: id, name, description: `About ${name}`, data_type: "currency_amount", unit: "EUR", extraction_instructions: `Read ${name}`, required: false,
  source_doc_types: [], seed_keywords: [], version: 3, status: "released", ...over,
});
const SOURCE: DataPointSchema = {
  schema_id: "sch_s", name: "Capex plan", description: "Spending.", created_at: "2026-12-22", version: 2, release_flag: true,
  fields: [field("s_a", "Total capex"), field("s_b", "Green capex", { check_config: { le_of: ["s_a"] } as never })],
};
const draft = (over: Partial<SchemaDraft> = {}): SchemaDraft => ({
  draft_id: "sdr_1", run_id: "r", name: "My plan", schema_id: "sch_my_plan", status: "running", message: null, progress: null, document: null, text: "How green?",
  kind: "description", focus: null, framework_id: null, report: null, schema: null, ...over,
} as SchemaDraft);

let rows: SchemaOverviewRow[];
let current: SchemaDraft;
let registered: DataPointSchema[];
let sent: { url: string; body: Record<string, unknown> }[];

beforeEach(() => {
  role = "analyst";
  current = draft({ status: "saved" }); // no open draft
  registered = [];
  sent = [];
  rows = [{ schema_id: "sch_s", name: "Capex plan", workspace: "Argus", latest_version: 2, latest_released_version: 2, state: "released", field_count: 2, field_names: ["Total capex"], read_only: false }];
  vi.spyOn(api, "schemasOverview").mockImplementation(async () => [...rows, ...registered.map((s) => ({ ...rows[0], schema_id: s.schema_id, name: s.name, state: "draft" as const }))]);
  vi.spyOn(api, "getSchema").mockImplementation(async (id) => (id === "sch_s" ? SOURCE : registered.find((s) => s.schema_id === id)!));
  vi.spyOn(api, "registerSchema").mockImplementation(async (s) => { registered.push(s); return s; });
  vi.spyOn(api, "markSchemaDraftSaved").mockImplementation(async () => { current = { ...current, status: "saved" }; return { draft_id: "sdr_1", status: "saved" }; });
  vi.spyOn(api, "listSchemaDrafts").mockImplementation(async () => ({ drafts: current.status === "saved" ? [] : [{ ...current, status: current.status, created_at: new Date().toISOString() }] }));
  vi.spyOn(api, "getSchemaDraft").mockImplementation(async () => current);
  vi.spyOn(api, "startSchemaDraft").mockImplementation(async () => { current = draft({ document: { document_id: "d", title: "ESRS E1", suffix: ".pdf", pages: 3 }, text: null }); return { draft_id: "sdr_1", run_id: "r", schema_id: "sch_my_plan" }; });
  vi.spyOn(api, "listTaxonomyVersions").mockResolvedValue({ versions: [{ name: "Old name", version: 1 }, { name: "Grid storage", version: 2 }] } as never);
  vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [] } as never);
  vi.spyOn(referenceLibraryApi, "getLibrary").mockResolvedValue({
    frameworks: [{ id: "TPT", short: "TPT" }, { id: "TCFD", short: "TCFD" }],
    indicators: [{ key: "gov_a", fw: "TCFD", name: "Board oversight", code: "TCFD Gov-a" }, { key: "gov_b", fw: "TCFD", name: "Management role", code: "TCFD Gov-b" }],
  } as never);
  vi.spyOn(referenceLibraryApi, "getEuTaxonomy").mockResolvedValue({ activities: [
    { id: 7, name: "Solar power", sector: "Energy", obj: "CCM", objName: "Mitigation", nace: ["D35.11"] }, { id: 8, name: "Wind power", sector: "Energy", obj: "CCM", objName: "Mitigation", nace: [] },
  ] } as never);
  vi.stubGlobal("fetch", vi.fn(async (request: Request) => {
    const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
    if (request.url.endsWith("/versions")) return json({ versions: [{ version: 2, state: "released", current: true, field_count: 2 }, { version: 1, state: "released", current: false, field_count: 1 }] });
    const body = request.headers.get("content-type")?.includes("json") ? await request.json().catch(() => ({})) : {};
    sent.push({ url: new URL(request.url).pathname, body });
    if (request.url.endsWith("/draft-from-text")) return json({ draft_id: "sdr_1", run_id: "r", schema_id: "sch_my_plan" });
    if (request.url.endsWith("/cancel")) return json((current = { ...current, status: "failed", message: "Stopped." }));
    if (request.url.includes("/eu-taxonomy/7/")) return json({ schema_id: "sch_eutax", name: "x", description: "d", release_flag: "draft", fields: [field("eutax_eligible", "Eligible")] });
    return json({ ...SOURCE, schema_id: "sch_my_plan", name: "My plan", fields: (body.indicator_keys as string[]).map((k) => field(`my_plan_${k}`, k)) });
  }));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

function At() {
  const { pathname, search } = useLocation();
  return <><output data-testid="path">{pathname + search}</output><WorkbenchScreen params={pathname.split("/").slice(3).map(decodeURIComponent)} /></>;
}
const open = (path: string) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[`/transition/workbench${path}`]}><At /></MemoryRouter></QueryClientProvider>);
const path = () => screen.getByTestId("path").textContent!.replace("/transition/workbench", "");
const click = (name: string) => fireEvent.click(screen.getAllByRole("button", { name }).at(-1)!);
const way = async (name: string) => fireEvent.click(await screen.findByRole("radio", { name }));
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const input = (label: string) => screen.getByLabelText(label) as HTMLInputElement;

describe("New schema", () => {
  it("copies a schema under new ids and opens it (AC-32, AC-33)", async () => {
    open("/new");
    await way("Copy a schema");
    expect(await screen.findByText("All 2 fields are copied. The original stays as it is.")).toBeTruthy();
    type("Schema name", "2030 plan");
    click("Create draft");
    await waitFor(() => expect(path()).toBe("/sch_2030_plan"));
    expect(registered[0].fields.map((f) => f.field_id)).toEqual(["f_2030_plan_s_a", "f_2030_plan_s_b"]);
    expect(registered[0].fields[1].check_config?.le_of).toEqual(["f_2030_plan_s_a"]);
    expect(registered[0].release_flag).toBe(false);
  });

  it("does not write over a schema that took the name after the page was loaded", async () => {
    vi.mocked(api.registerSchema).mockRejectedValue(new Error("A schema with id sch_my_plan exists. Choose another name."));
    open("/new");
    await way("Copy a schema");
    await screen.findByText("All 2 fields are copied. The original stays as it is.");
    type("Schema name", "My plan");
    click("Create draft");
    expect((await screen.findByRole("alert")).textContent).toBe("A schema with id sch_my_plan exists. Choose another name.");
    expect(vi.mocked(api.registerSchema).mock.calls[0][1]).toBe(0); // 0: the server refuses when the id is there
    expect(path()).toBe("/new");
  });

  it("asks before typed input is lost, also on the way to a draft", async () => {
    current = draft();
    open("/new");
    await screen.findByLabelText("Schema name");
    expect(canLeave()).toBe(true); // nothing typed: no question
    type("Schema name", "Other");
    fireEvent.click(await screen.findByText("My plan"));
    expect(screen.getByRole("dialog", { name: "Discard your changes?" })).toBeTruthy();
    click("Keep editing");
    expect([path(), input("Schema name").value]).toEqual(["/new", "Other"]);
    act(() => { expect(canLeave()).toBe(false); }); // the app asks this before it shows another address
    click("Keep editing");
    fireEvent.click(screen.getByText("My plan"));
    click("Discard");
    await waitFor(() => expect(path()).toBe("/new?draft=sdr_1"));
    await waitFor(() => expect(canLeave()).toBe(true));
  });

  it("takes at most 100 indicators and says so while picking", async () => {
    const many = Array.from({ length: 101 }, (_, i) => ({ key: `k${i}`, fw: "TPT", name: `Indicator ${i}`, code: `T${i}` }));
    vi.mocked(referenceLibraryApi.getLibrary).mockResolvedValue({ frameworks: [{ id: "TPT", short: "TPT" }], indicators: many } as never);
    open("/new");
    await way("Reference Library");
    await screen.findByLabelText("Indicator 0");
    for (let i = 0; i < 100; i++) fireEvent.click(input(`Indicator ${i}`));
    expect(screen.getByText("100 indicators picked. That is the most one new schema can take.")).toBeTruthy();
    expect([input("Indicator 100").disabled, input("Indicator 0").disabled]).toEqual([true, false]);
    fireEvent.click(input("Indicator 0"));
    expect(input("Indicator 100").disabled).toBe(false);
  });

  it("copies an earlier version", async () => {
    open("/new");
    await way("Copy a schema");
    await screen.findByRole("option", { name: "v1, released" });
    type("Version", "1");
    expect(screen.getByText("The 1 field is copied. The original stays as it is.")).toBeTruthy();
    type("Schema name", "My plan");
    click("Create draft");
    await waitFor(() => expect(api.getSchema).toHaveBeenCalledWith("sch_s", 1));
  });

  it("says what is missing and refuses a taken name", async () => {
    open("/new");
    await way("Describe it");
    click("Create draft");
    expect(screen.getByRole("alert").textContent).toBe("Give the schema a name.");
    type("Schema name", "S");
    expect(screen.getByText("A schema with id sch_s exists. Choose another name.")).toBeTruthy();
    type("Schema name", "Other");
    for (const [name, text] of [["Describe it", "Describe what you want to know."], ["Upload a document", "Choose a document."], ["Reference Library", "Pick at least one indicator, or one activity."]]) {
      await way(name);
      click("Create draft");
      expect(screen.getByRole("alert").textContent).toBe(text);
    }
    expect(sent).toEqual([]);
  });

  it("builds fields from indicators (AC-34)", async () => {
    open("/new");
    await way("Reference Library");
    await screen.findByRole("option", { name: "TCFD" });
    type("Standard", "TCFD");
    fireEvent.click(screen.getByLabelText("Board oversight"));
    expect(screen.getByText("1 indicator picked. It becomes 1 field.")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Management role"));
    expect(screen.getByText("2 indicators picked. They become 2 fields.")).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText("Search indicators"), { target: { value: "gov-b" } });
    expect(screen.queryByLabelText("Board oversight")).toBeNull();
    type("Schema name", "My plan");
    click("Create draft");
    await waitFor(() => expect(path()).toBe("/sch_my_plan"));
    expect(sent[0].body).toEqual({ name: "My plan", indicator_keys: ["gov_a", "gov_b"] });
  });

  it("builds fields from exactly one taxonomy activity (AC-38)", async () => {
    open("/new");
    await way("Reference Library");
    await screen.findByRole("option", { name: "TCFD" });
    type("Standard", "EU Taxonomy activities");
    fireEvent.click(await screen.findByLabelText("Wind power"));
    fireEvent.click(screen.getByLabelText("Solar power"));
    expect(input("Wind power").checked).toBe(false);
    type("Schema name", "My plan");
    click("Create draft");
    await waitFor(() => expect(path()).toBe("/sch_my_plan"));
    expect([registered[0].name, registered[0].release_flag, registered[0].fields[0].field_id]).toEqual(["My plan", false, "my_plan_eutax_eligible"]);
  });

  it("starts from a theme's name and keeps the way back (AC-47b)", async () => {
    open("/new?theme=t1");
    await waitFor(() => expect(input("Schema name").value).toBe("Grid storage"));
    expect((screen.getByRole("radio", { name: "Describe it" }) as HTMLInputElement).checked).toBe(true);
    type("What do you want to know from the reports?", "Capacity");
    click("Create draft");
    await waitFor(() => expect(path()).toBe("/new?draft=sdr_1&theme=t1"));
    expect(sent[0].body).toEqual({ name: "Grid storage", text: "Capacity" });
  });

  it("shows the way back to the theme at the finished schema", async () => {
    open("/sch_s?theme=t1");
    expect((await screen.findByRole("link", { name: "Use this schema" })).getAttribute("href")).toBe("#/taxonomy/theme/t1/schema");
  });

  it("lets a viewer read drafts but not start or open one", async () => {
    role = "viewer";
    open("/new");
    expect(await screen.findByText("Your role can read schemas, not create them.")).toBeTruthy();
    cleanup();
    current = draft({ status: "done" });
    open("/new?draft=sdr_1");
    expect(await screen.findByText("The draft is ready.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Open the draft" })).toBeNull();
  });
});

describe("A draft ARP writes", () => {
  it("shows the steps, stands first in the window, and is opened as v1 (AC-39, AC-40)", async () => {
    current = draft();
    const view = open("/new?draft=sdr_1");
    expect(await screen.findByText(/^ARP is writing the draft/)).toBeTruthy();
    const first = () => within(screen.getByRole("region", { name: "Schemas" })).getAllByRole("row")[1];
    expect(first().textContent).toBe("My plan——Writing…");
    view.unmount();
    current = draft({ status: "done", schema: { ...SOURCE, schema_id: "sch_my_plan", name: "My plan" } });
    open("");
    await waitFor(() => expect(first().textContent).toBe("My plan——Ready to open"));
    fireEvent.click(first());
    fireEvent.click(await screen.findByRole("button", { name: "Open the draft" }));
    await waitFor(() => expect(path()).toBe("/sch_my_plan"));
    expect(registered.map((s) => s.schema_id)).toEqual(["sch_my_plan"]);
    expect(api.markSchemaDraftSaved).toHaveBeenCalledWith("sdr_1", "sch_my_plan");
  });

  it("can be opened again when only marking it as saved failed", async () => {
    current = draft({ status: "done", schema: { ...SOURCE, schema_id: "sch_my_plan", name: "My plan" } });
    vi.mocked(api.markSchemaDraftSaved).mockRejectedValueOnce(new Error("500: Try again."));
    open("/new?draft=sdr_1");
    fireEvent.click(await screen.findByRole("button", { name: "Open the draft" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Try again.");
    await waitFor(() => expect((screen.getByRole("button", { name: "Open the draft" }) as HTMLButtonElement).disabled).toBe(false));
    click("Open the draft");
    await waitFor(() => expect(path()).toBe("/sch_my_plan"));
    expect(registered).toHaveLength(1);
  });

  it("does not write over a schema that took its id meanwhile", async () => {
    current = draft({ status: "done", schema: { ...SOURCE, schema_id: "sch_my_plan" } });
    registered = [{ ...SOURCE, schema_id: "sch_my_plan", fields: [field("other", "Other")] }];
    open("/new?draft=sdr_1");
    fireEvent.click(await screen.findByRole("button", { name: "Open the draft" }));
    expect((await screen.findByRole("alert")).textContent).toContain("sch_my_plan was made meanwhile");
    expect(registered).toHaveLength(1);
  });

  it("goes back to the page the draft was started from (AC-47)", async () => {
    current = draft({ status: "done", schema: { ...SOURCE, schema_id: "sch_my_plan" }, framework_id: "fw_1" });
    open(`/new?draft=sdr_1&return=${encodeURIComponent("/transition/frameworks/fw_1")}`);
    fireEvent.click(await screen.findByRole("button", { name: "Open the draft" }));
    await waitFor(() => expect(path()).toBe("/transition/frameworks/fw_1?schema=sch_my_plan&draft=sdr_1"));
  });

  it("is stopped, says so, and hands its name, text and framework to the next try (AC-41)", async () => {
    current = draft({ framework_id: "fw_1" });
    open("/new?draft=sdr_1&return=%2Fx");
    fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
    expect(await screen.findByText("Stopped.")).toBeTruthy();
    expect(screen.getByText("Your description")).toBeTruthy();
    click("Describe it instead");
    await waitFor(() => expect(path()).toBe("/new?return=%2Fx"));
    expect([input("Schema name").value, input("What do you want to know from the reports?").value]).toEqual(["My plan", "How green?"]);
    click("Create draft");
    await waitFor(() => expect(sent.at(-1)?.body).toEqual({ name: "My plan", text: "How green?", framework_id: "fw_1" }));
  });

  it("starts from a document and names it when it fails (AC-45)", async () => {
    open("/new");
    await way("Upload a document");
    type("Schema name", "My plan");
    const file = new File(["x"], "ESRS E1.pdf");
    fireEvent.change(screen.getByLabelText("Document"), { target: { files: [file] } });
    expect(screen.getByText("ESRS E1.pdf")).toBeTruthy();
    type("Kind of document", "criteria");
    type("Focus (optional)", " Only capex ");
    click("Create draft");
    await waitFor(() => expect(path()).toBe("/new?draft=sdr_1"));
    expect(api.startSchemaDraft).toHaveBeenCalledWith({ file, name: "My plan", kind: "criteria", focus: "Only capex", framework_id: undefined });
    cleanup();
    current = { ...current, status: "failed", message: "No text could be read from this file." };
    open("/new?draft=sdr_1");
    expect(await screen.findByText("ESRS E1.pdf")).toBeTruthy();
    click("Upload another file");
    expect(((await screen.findByRole("radio", { name: "Upload a document" })) as HTMLInputElement).checked).toBe(true);
    expect(input("Schema name").value).toBe("My plan");
  });

  it("links to the schema once it is saved, and leaves old failures out of the window", async () => {
    current = draft({ status: "saved" });
    open("/new?draft=sdr_1");
    expect((await screen.findByRole("link", { name: "My plan" })).getAttribute("href")).toBe("#/transition/workbench/sch_my_plan");
    cleanup();
    vi.mocked(api.listSchemaDrafts).mockResolvedValue({ drafts: [{ ...draft(), status: "failed", created_at: "2026-01-01T00:00:00Z" }] });
    open("");
    await screen.findByText("Capex plan", { selector: "td" });
    expect(screen.queryByText("Failed")).toBeNull();
  });

  it("counts the parts of a document", () => {
    const document = { document_id: "d", title: "t", suffix: ".pdf", pages: 3 };
    const states = (over: Partial<SchemaDraft>) => draftSteps(draft(over)).map(([, state]) => state);
    expect(states({ document })).toEqual(["Working", "Waiting", "Waiting", "Waiting"]);
    expect(states({ document, progress: { windows_done: 4, windows_total: 7 } })).toEqual(["Done", "Working", "Working, 4 of 7", "Waiting"]);
    expect(states({ document, progress: { windows_done: 7, windows_total: 7 } })).toEqual(["Done", "Done", "Done", "Working"]);
    expect(states({})).toEqual(["Done", "Working", "Working", "Waiting"]);
    expect(states({ status: "done" })).toEqual(["Done", "Done", "Done", "Done"]);
  });
});
