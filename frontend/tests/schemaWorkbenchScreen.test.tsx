// The Schema Workbench screen (spec schema-workbench-a, slice 1): read, search, edit a draft, a next version, versions, roles.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { SchemaModal } from "../src/features/transition/workbench/SchemaModal";
import { WorkbenchScreen } from "../src/features/transition/workbench/WorkbenchScreen";
import { canLeave } from "../src/lib/leaveGuard";
import type { DataPointSchema, FieldDefinition, SchemaOverviewRow } from "../src/types";
import { typeIn } from "./pick";

let role = "analyst";
vi.mock("../src/lib/reviewer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/reviewer")>(),
  useMe: () => ({ user_id: "u", name: "U", role }),
}));
HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };

const field = (id: string, name: string): FieldDefinition => ({
  field_id: id, name, description: `About ${name}`, data_type: "currency_amount", unit: "EUR", extraction_instructions: `Read ${name}`, required: false,
  source_doc_types: [], seed_keywords: ["capex"], version: 1, status: "draft",
});
const A = field("s_a", "Total capex");
const B = field("s_b", "Green capex");
const schema = (version: number, over: Partial<DataPointSchema> = {}): DataPointSchema => ({
  schema_id: "sch_s", name: "Capex plan", description: "Spending.", created_at: "2026-12-22", version, release_flag: false, fields: [A, B], ...over,
});
const row = (schema_id: string, name: string, over: Partial<SchemaOverviewRow> = {}): SchemaOverviewRow => ({
  schema_id, name, workspace: "Argus", latest_version: 1, latest_released_version: null, state: "draft", field_count: 2, field_names: ["Total capex", "Green capex"], read_only: false, ...over,
});

let stored: DataPointSchema[]; // every stored version, oldest first
let puts: { base: DataPointSchema; schema: DataPointSchema }[];
let refuse: string | null;
let source: { draft_id: string; file_name: string } | null;

beforeEach(() => {
  role = "analyst";
  stored = [schema(1)];
  puts = [];
  refuse = null;
  source = null;
  vi.spyOn(api, "schemasOverview").mockResolvedValue([row("sch_s", "Capex plan"), row("sch_n", "Nature", { field_names: ["Water"], workspace: "R&D Lab" })]);
  vi.spyOn(api, "getSchema").mockImplementation(async (id, version) => {
    if (id === "sch_none") throw new Error("404: Schema not found");
    return version ? stored[version - 1] : stored[stored.length - 1];
  });
  vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [] } as never);
  vi.spyOn(api, "schemaRuns").mockResolvedValue([{ run_id: "r", version: 1, trial: true, status: "completed", created_at: "2026-12-22" }]);
  vi.stubGlobal("fetch", vi.fn(async (request: Request) => {
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (request.url.endsWith("/versions")) {
      const common = { field_count: 2, removed: 0, released_at: null, released_by: null };
      return json({ versions: [
        { ...common, version: 2, state: "draft", current: false, added: 0, changed: 1 },
        { ...common, version: 1, state: "released", current: true, added: 0, changed: 0 },
      ] });
    }
    if (request.url.endsWith("/source")) return json(source);
    if (refuse) return json({ detail: refuse }, 409);
    const body = await request.json();
    puts.push(body);
    const latest = stored[stored.length - 1];
    const saved = { ...body.schema, version: (latest.version ?? 1) + (latest.release_flag ? 1 : 0), release_flag: false };
    stored = latest.release_flag ? [...stored, saved] : [...stored.slice(0, -1), saved];
    return json(saved);
  }));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

function At() {
  const path = useLocation().pathname;
  return <><output data-testid="path">{path}</output><WorkbenchScreen params={path.split("/").slice(3).map(decodeURIComponent)} /></>;
}
const open = async (path = "/sch_s") => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/transition/workbench${path}`]}><At /></MemoryRouter></QueryClientProvider>);
  await screen.findByRole("region", { name: "Schemas" });
  return client;
};
/** A whole press on the darkened page round the window. */
const pressBeside = () => { const back = document.querySelector(".modal-back")!; fireEvent.pointerDown(back); fireEvent.mouseDown(back); fireEvent.mouseUp(back); fireEvent.click(back); };
/** The page below a window can be used again. */
const windowGone = () => waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
const click = (name: string | RegExp, at = 0) => fireEvent.click(screen.getAllByRole("button", { name })[at]);
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const pick = (name: string) => fireEvent.click(within(screen.getByRole("table", { name: "Fields" })).getByText(name));
const edit = (name: string) => { pick(name); click("Edit field"); };

describe("Schema Workbench: read", () => {
  it("opens the first schema and reads a field", async () => {
    await open("");
    expect(await screen.findByText("v1 · draft · 2 fields")).toBeTruthy();
    pick("Green capex");
    const side = screen.getByRole("region", { name: "Field" });
    expect(screen.getByRole("dialog", { name: "Green capex" }).textContent).toContain("2 of 2");
    for (const text of ["Amount", "EUR", "About Green capex", "Read Green capex", "capex", "All documents", "s_b"]) expect(within(side).getByText(text)).toBeTruthy();
  });

  it("opens no field by itself, and the list says what each one asks", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(within(screen.getByRole("table", { name: "Fields" })).getAllByRole("row").map((r) => r.lastElementChild!.textContent)).toEqual(["What it asks", "About Total capex", "About Green capex"]);
    const area = screen.getByRole("region", { name: "Fields" }); // ten-small-ux-findings AC-60
    expect([area.classList.contains("swb-fields"), area.getAttribute("tabindex")]).toEqual([true, "0"]);
  });

  it("goes to the next field in the window; closing it gives the focus to that field's row", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    pick("Total capex");
    expect(document.activeElement).toBe(screen.getByRole("region", { name: "Field" }));
    expect((screen.getByRole("button", { name: "Previous field" }) as HTMLButtonElement).disabled).toBe(true);
    click("Next field");
    expect(screen.getByRole("dialog", { name: "Green capex" })).toBeTruthy();
    fireEvent.keyDown(screen.getByRole("region", { name: "Field" }), { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement?.textContent).toContain("Green capex");
  });

  it("finds by field name, and says when nothing matches", async () => {
    await open();
    type("Find a schema", "water");
    const list = screen.getByRole("region", { name: "Schemas" });
    expect(within(list).getAllByRole("row").slice(1).map((r) => r.textContent)).toEqual(["NatureTheme Lab2Draft"]);
    type("Find a schema", "zzqx");
    expect(screen.getByText("No schema named “zzqx”")).toBeTruthy();
    click("Show all schemas");
    expect(within(list).getAllByRole("row")).toHaveLength(3);
  });

  it("finds a schema by its technical id and shows it", async () => { // schema-workbench-more-settings AC-23
    await open();
    type("Find a schema", "SCH_N");
    expect(within(screen.getByRole("region", { name: "Schemas" })).getAllByRole("row").slice(1).map((r) => r.textContent)).toEqual(["NatureTechnical id sch_nTheme Lab2Draft"]);
  });

  it("links to the file a schema was drafted from", async () => { // schema-workbench-more-settings AC-24
    source = { draft_id: "sdr_1", file_name: "Green guide.pdf" };
    await open();
    const link = await screen.findByRole("link", { name: "Green guide.pdf" });
    expect(link.getAttribute("href")).toBe(api.schemaDraftDocumentUrl("sdr_1"));
    expect(link.parentElement!.textContent).toBe("v1 · draft · 2 fields · read from Green guide.pdf");
  });

  it("goes to the address of the chosen schema, by keyboard too", async () => {
    await open();
    fireEvent.keyDown((await screen.findByText("Nature")).closest("tr")!, { key: "Enter" });
    expect(screen.getByTestId("path").textContent).toBe("/transition/workbench/sch_n");
  });

  it("names an unknown schema and links to all", async () => {
    await open("/sch_none");
    expect((await screen.findByText(/No schema sch_none\./)).textContent).toContain("Show all schemas");
  });

  it("shows a viewer no way to change anything", async () => {
    role = "viewer";
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["Rules", "Versions and use", "All 2", "Incomplete 2"]);
    pick("Green capex");
    expect(screen.queryByRole("button", { name: "Edit field" })).toBeNull();
  });
});

describe("Schema Workbench: edit a draft", () => {
  it("drops a typed country that does not exist and saves the rest", async () => { // shadcn-look AC-34b
    await open();
    await screen.findByText(/^v1 · draft/);
    pick("Green capex");
    click("Edit field");
    click(/More settings/);
    const country = screen.getByLabelText("Add a country") as HTMLInputElement;
    typeIn(country, "Atlantis");
    fireEvent.blur(country);
    expect(country.value).toBe("");
    type("Unit", "EUR m");
    fireEvent.click(screen.getByText("Save"));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(JSON.stringify(puts)).not.toContain("Atlantis");
  });

  it("stores a field at once; the first version shows no marks", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    pick("Green capex");
    click("Edit field");
    type("What counts", "Use table 4.");
    click("Save");
    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(puts[0].base).toEqual(schema(1));
    expect(puts[0].schema.fields.map((f) => f.extraction_instructions)).toEqual(["Read Total capex", "Use table 4."]);
    expect(screen.queryByText("changed")).toBeNull();
  });

  it("adds a field at the end, once every needed input is filled", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    click("Add field");
    expect(screen.getByText("The new field is added at the end of the list.")).toBeTruthy();
    click("Add field");
    expect(screen.getByText("Fill in Field name.")).toBeTruthy();
    expect(puts).toHaveLength(0);
    type("Field name", "Plan end year");
    type("Type", "number");
    type("What it asks", "When");
    type("What counts", "How");
    click("Add to Words for the value");
    type("New entry in Words for the value", "end year, horizon");
    fireEvent.keyDown(screen.getByLabelText("New entry in Words for the value"), { key: "Enter" });
    click("Remove horizon");
    fireEvent.click(screen.getByLabelText("Annual report"));
    click("Add field");
    await screen.findByText("v1 · draft · 3 fields");
    expect(puts[0].schema.fields[2]).toMatchObject({ field_id: "s_plan_end_year", data_type: "number", unit: null, seed_keywords: ["end year"], source_doc_types: ["annual_report"] });
  });

  it("deletes a field after a question, and keeps the last one", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    edit("Total capex");
    click("Delete field");
    expect(screen.getByRole("alertdialog", { name: "Delete this field?" })).toBeTruthy();
    click("Keep it");
    click("Delete field");
    click("Delete field");
    await screen.findByText("v1 · draft · 1 field");
    expect(puts[0].schema.fields.map((f) => f.field_id)).toEqual(["s_b"]);
    edit("Green capex");
    click("Delete field");
    expect(screen.getByRole("alert").textContent).toBe("A schema needs at least one field.");
  });

  it("keeps what was typed when the field is not deleted after all", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    edit("Total capex");
    type("What counts", "Mine");
    click("Delete field");
    fireEvent.keyDown(screen.getByRole("button", { name: "Keep it" }), { key: "Escape" });
    expect((screen.getByLabelText("What counts") as HTMLTextAreaElement).value).toBe("Mine");
  });

  it("takes no input while it saves, then closes the window and puts the focus on the field's row", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    edit("Total capex");
    type("What counts", "Mine");
    click("Save");
    expect(screen.getByLabelText("What counts").matches(":disabled")).toBe(true);
    click("Close"); // the save decides, so neither of these asks or leaves
    click("Next field");
    expect(screen.getAllByRole("dialog").map((d) => d.getAttribute("aria-label"))).toEqual(["Total capex"]);
    await screen.findByText("Saved.");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement?.textContent).toContain("Total capex");
  });

  it("clears the message about an empty input when it is filled, and keeps a comma in a choice", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    click("Add field");
    type("Type", "enum");
    click("Add field");
    type("Field name", "Plan");
    expect(screen.queryByText("Fill in Field name.")).toBeNull();
    click("Add to Choices");
    type("New entry in Choices", "Yes, partly");
    fireEvent.keyDown(screen.getByLabelText("New entry in Choices"), { key: "Enter" });
    expect(screen.getByRole("button", { name: "Remove Yes, partly" })).toBeTruthy();
  });

  it.each([
    ["the Close link", () => click("Close")],
    ["Esc", () => fireEvent.keyDown(screen.getByLabelText("Unit"), { key: "Escape" })],
    ["a click beside the window", () => pressBeside()],
    ["Next field", () => click("Next field")],
  ])("asks before %s drops what was typed", async (_, leave) => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    edit("Total capex");
    type("Unit", "USD");
    leave();
    expect(screen.getByRole("alertdialog", { name: "Discard your changes?" })).toBeTruthy();
    click("Keep editing");
    expect((screen.getByLabelText("Unit") as HTMLInputElement).value).toBe("USD");
  });

  it("stays open when text is selected to beyond its edge", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    pick("Total capex");
    const dialog = screen.getByRole("dialog");
    const text = screen.getByText("About Total capex", { selector: "dd" });
    fireEvent.pointerDown(text);
    fireEvent.mouseDown(text);
    fireEvent.mouseUp(document.querySelector(".modal-back")!); // where the drag ends
    fireEvent.click(dialog); // the browser sends the click to what holds both ends
    expect(screen.getByRole("dialog")).toBe(dialog);
    pressBeside();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("keeps the keyboard in the window at the last field", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    pick("Total capex");
    screen.getByRole("button", { name: "Next field" }).focus();
    click("Next field");
    expect(document.activeElement).toBe(screen.getByRole("region", { name: "Field" }));
  });

  it("Esc in a keyword input closes only that input", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    edit("Total capex");
    click("Add to Words for the value");
    fireEvent.keyDown(screen.getByLabelText("New entry in Words for the value"), { key: "Escape" });
    expect(screen.queryByLabelText("New entry in Words for the value")).toBeNull();
    expect(screen.getByRole("dialog", { name: "Total capex" })).toBeTruthy();
  });

  it("keeps the input when somebody else saved first", async () => {
    await open();
    await screen.findByText("v1 · draft · 2 fields");
    refuse = "Capex plan was changed since you opened it. Reload before saving.";
    edit("Total capex");
    type("What counts", "Mine");
    click("Save");
    expect((await screen.findByRole("alert")).textContent).toBe(refuse);
    expect((screen.getByLabelText("What counts") as HTMLTextAreaElement).value).toBe("Mine");
    expect(screen.getByRole("region", { name: "Field" }).contains(document.activeElement)).toBe(true); // the keyboard stays in the window
  });
});

describe("Schema Workbench: the next version of a released schema", () => {
  beforeEach(() => { stored = [schema(1, { release_flag: true })]; });

  it("collects changes in the browser until Save draft, then marks them", async () => {
    await open();
    expect(await screen.findByText("v1 · released · 2 fields · used in Argus View")).toBeTruthy();
    click("Edit");
    expect(screen.getByText("Draft v2. Runs keep using v1 until you release v2.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Save draft" }) as HTMLButtonElement).disabled).toBe(true);
    pick("Green capex");
    type("Unit", "USD");
    click("Save");
    expect(puts).toHaveLength(0);
    expect(screen.getByText("changed")).toBeTruthy();
    await windowGone();
    click("Save draft");
    expect(await screen.findByText("Saved. Changed fields are marked.")).toBeTruthy();
    expect(screen.getByText("v2 · draft · 2 fields")).toBeTruthy();
    expect(await screen.findByText("changed")).toBeTruthy();
  });

  it("saves against the version the work started from, also when a newer one arrives meanwhile", async () => {
    const client = await open();
    await screen.findByText(/^v1 · released/);
    click("Edit");
    pick("Total capex");
    type("Unit", "USD");
    act(() => client.setQueryData(["schema", "sch_s", "latest"], schema(2, { release_flag: true, fields: [{ ...A, name: "Renamed" }, B] })));
    expect(screen.queryByText("Renamed")).toBeNull();
    click("Save");
    await windowGone();
    click("Save draft");
    await waitFor(() => expect(puts[0]?.base).toEqual(schema(1, { release_flag: true })));
  });

  it("Edit field in the window starts the next version", async () => {
    await open();
    await screen.findByText(/^v1 · released/);
    edit("Total capex");
    type("Unit", "USD");
    click("Save");
    expect(screen.getByText("Draft v2. Runs keep using v1 until you release v2.")).toBeTruthy();
    await windowGone();
    click("Save draft");
    await screen.findByText("v2 · draft · 2 fields");
    expect(puts[0].schema.fields[0].unit).toBe("USD");
  });

  it("keeps the changes while a search finds nothing", async () => {
    await open();
    await screen.findByText(/^v1 · released/);
    click("Edit");
    pick("Total capex");
    type("Unit", "USD");
    click("Save");
    await windowGone();
    type("Find a schema", "zzqx");
    click("Show all schemas");
    expect(within(screen.getByRole("table", { name: "Fields" })).getByText("USD")).toBeTruthy();
  });

  it("asks before unsaved changes are lost", async () => {
    await open();
    await screen.findByText(/^v1 · released/);
    click("Edit");
    expect(canLeave()).toBe(true);
    pick("Total capex");
    type("Unit", "USD");
    click("Cancel");
    expect(screen.getByRole("alertdialog", { name: "Discard your changes?" })).toBeTruthy();
    click("Keep editing");
    expect((screen.getByLabelText("Unit") as HTMLInputElement).value).toBe("USD");
    click("Save");
    await windowGone();
    click("Cancel");
    click("Discard");
    expect(screen.getByRole("button", { name: "Edit" })).toBeTruthy();
    expect(puts).toHaveLength(0);
  });

  it("refuses another address until the person agrees", async () => {
    await open();
    await screen.findByText(/^v1 · released/);
    click("Edit");
    pick("Total capex");
    type("Unit", "USD");
    window.location.hash = "#/transition/workbench/sch_n"; // what the app sees when it asks the guard
    let allowed: boolean | undefined;
    await waitFor(() => { allowed ??= canLeave(); expect(screen.getByRole("alertdialog", { name: "Discard your changes?" })).toBeTruthy(); });
    expect(allowed).toBe(false);
    window.location.hash = "#/transition/workbench/sch_s"; // the app puts the old address back
    click("Discard");
    await waitFor(() => expect(window.location.hash).toBe("#/transition/workbench/sch_n"));
    expect(canLeave()).toBe(true);
    window.location.hash = "";
  });
});

describe("Schema Workbench: versions and use", () => {
  beforeEach(() => { stored = [schema(1, { release_flag: true }), schema(2, { fields: [A, { ...B, unit: "USD" }] })]; });

  it("lists versions and runs, and reads an earlier version", async () => {
    await open("/sch_s/versions");
    const versions = await screen.findByRole("table", { name: "Versions" });
    await within(versions).findByText("v2");
    expect(within(versions).getAllByRole("row").slice(1).map((r) => r.textContent)).toEqual(["v2Draft1 changed2", "v1ReleasedFirst version · Current version2"]);
    expect((await screen.findByRole("table", { name: "Runs that used it" })).textContent).toContain("v1TestFinished");
    fireEvent.click(within(versions).getByText("v1"));
    expect((await screen.findByRole("table", { name: "Fields" })).textContent).toContain("EUR");
  });

  it("starts the next draft from an earlier version", async () => {
    await open("/sch_s/versions");
    fireEvent.click(await within(await screen.findByRole("table", { name: "Versions" })).findByText("v1"));
    await screen.findByRole("table", { name: "Fields" });
    click("Edit as a new version");
    expect(await screen.findByText("These are the fields of v1. Save draft makes them the new draft.")).toBeTruthy();
    click("Save draft");
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0].base.version).toBe(2);
    expect(puts[0].schema.fields[1].unit).toBe("EUR");
  });

  it("goes back to the schema", async () => {
    await open("/sch_s/versions");
    await screen.findByText("Versions and use");
    click("Back");
    expect(await screen.findByText("v2 · draft · 2 fields")).toBeTruthy();
  });
});

describe("Schema Workbench: one schema in a window over another page", () => {
  const closed = vi.fn();
  const openWindow = async () => {
    closed.mockClear();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const Page = () => <><output data-testid="path">{useLocation().pathname}</output><SchemaModal schemaId="sch_s" onClose={closed} /></>;
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/argus/f1/3"]}><Page /></MemoryRouter></QueryClientProvider>);
    await screen.findByRole("dialog", { name: "Capex plan" });
    await screen.findByText("v1 · draft · 2 fields");
  };
  const close = () => fireEvent.click(within(screen.getByRole("dialog", { name: "Capex plan" })).getAllByRole("button", { name: "Close" })[0]);

  it("shows the other screens in the same window; the address of the page stays", async () => {
    await openWindow();
    click("Rules");
    expect(await screen.findByRole("button", { name: "New rule" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open in Schema Workbench" }).getAttribute("href")).toBe("#/transition/workbench/sch_s/rules");
    click("Fields");
    expect(await screen.findByRole("table", { name: "Fields" })).toBeTruthy();
    expect(screen.getByTestId("path").textContent).toBe("/argus/f1/3");
    close();
    expect(closed).toHaveBeenCalledOnce();
  });

  it("asks before it closes over a rule that is not saved, and keeps the input", async () => {
    await openWindow();
    click("Rules");
    fireEvent.click(await screen.findByRole("button", { name: "New rule" }));
    fireEvent.click(await screen.findByRole("tab", { name: "Value in a range" }));
    type("Highest value", "40");
    close();
    fireEvent.click(await screen.findByRole("button", { name: "Keep editing" }));
    expect(closed).not.toHaveBeenCalled();
    expect((screen.getByLabelText("Highest value") as HTMLInputElement).value).toBe("40");
    close();
    fireEvent.click(await screen.findByRole("button", { name: "Discard" }));
    await waitFor(() => expect(closed).toHaveBeenCalledOnce());
  });

  it("goes back to the release once a gap is filled, without a question", async () => { // spec schema-template AC-20
    await openWindow();
    click("Release");
    fireEvent.click(await screen.findByRole("button", { name: "Fill in Green capex" }));
    type("What does not count", "Leases");
    click("Save");
    expect(await screen.findByRole("table", { name: "Before the release" })).toBeTruthy();
    expect(screen.queryByText("Discard your changes?")).toBeNull();
    expect(stored[0].fields[1].does_not_count).toBe("Leases");
  });
});
