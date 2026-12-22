// Schema Workbench paths around the taxonomy schema line: generate, release, pin to Argus, routing order, API calls.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render as plainRender, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { TaxonomySchemaLine } from "../src/components/TaxonomySchemaLine";
import { TaxonomyStepSchema } from "../src/components/TaxonomyStepSchema";
import * as argusStart from "../src/pages/ArgusStart";
import type { DataPointSchema, Taxonomy } from "../src/types";

let role = "approver";
vi.mock("../src/lib/reviewer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/reviewer")>(),
  useMe: () => ({ user_id: "u", name: "U", role }),
}));

HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };
HTMLDialogElement.prototype.close = function close() { this.removeAttribute("open"); };

const render = (ui: ReactElement) => plainRender(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  role = "approver";
});

const field = {
  field_id: "grid_revenue", version: 1, status: "released" as const, name: "Grid revenue", description: "Reported revenue",
  data_type: "currency_amount" as const, extraction_instructions: "Use segment sales", unit: "USD",
  seed_keywords: ["grid"], source_doc_types: [], required: false,
};
const schema = (over: Partial<DataPointSchema> = {}): DataPointSchema => ({
  schema_id: "sch_grid_v1", name: "Grid", description: "", created_at: "2026-01-01", version: 1, release_flag: false,
  fields: [field], ...over,
});
const taxonomy = { taxonomy_id: "grid", version: 1, status: "ratified" } as Taxonomy;

/** The schema every read answers with: the taxonomy line's own and the workbench's. */
const mockSchema = (value: DataPointSchema) => {
  vi.spyOn(api, "getTaxonomySchema").mockResolvedValue(value);
  vi.spyOn(api, "getSchema").mockResolvedValue(value);
};

describe("API client", () => {
  it("asks for the released schema and sends the version a draft was opened from", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    await api.getTaxonomySchema("grid", 1, true);
    await api.getTaxonomySchema("grid", 1);
    await api.registerSchema(schema(), 3);
    await api.registerSchema(schema());
    const urls = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(urls[0]).toMatch(/\/api\/taxonomies\/grid\/versions\/1\/schema\?released=true$/);
    expect(urls[1]).toMatch(/\/versions\/1\/schema$/);
    expect(urls[2]).toMatch(/\/api\/extraction\/schemas\?base_version=3$/);
    expect(urls[3]).toMatch(/\/api\/extraction\/schemas$/);
    vi.unstubAllGlobals();
  });
});

describe("opening Argus with a schema", () => {
  it("pins the schema version on the new extraction", async () => {
    vi.spyOn(api, "createArgusFlow").mockResolvedValue({ flow_id: "f1" } as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue({} as never);
    await argusStart.openNewFlow({ schema: { schema_id: "sch_grid_v1", version: 2 } });
    expect(patch).toHaveBeenCalledWith("f1", { schema_choice: {
      kind: "schema", schema_id: "sch_grid_v1", version: 2, profile: null, pinned: true } });
    expect(window.location.hash).toContain("f1");
  });
});

describe("Stepper step 4", () => {
  it("sends to the central Schema Workbench instead of embedding it, beside the state line and a Release schema button (AC-136, AC-52)", async () => {
    mockSchema(schema());
    render(<TaxonomyStepSchema ratified={taxonomy} />);
    expect(await screen.findByText(/Not released/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open in Schema Workbench" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Schema Workbench" })).toBeNull();
    expect(screen.getByRole("button", { name: "Release schema" })).toBeTruthy();
  });

  it("asks for a ratified version first", () => {
    render(<TaxonomyStepSchema ratified={null} />);
    expect(screen.getByText(/Ratify in Check and send first/)).toBeTruthy();
  });
});

describe("Schema line", () => {
  it("shows an error when the schema cannot be read, and 'Not generated' for a 404", async () => {
    vi.spyOn(api, "getTaxonomySchema").mockRejectedValueOnce(new Error("500 broken"));
    const { unmount } = render(<TaxonomySchemaLine taxonomy={taxonomy} />);
    expect((await screen.findByRole("alert")).textContent).toContain("500 broken");
    unmount();
    vi.spyOn(api, "getTaxonomySchema").mockRejectedValueOnce(new Error("404 none"));
    const generated = vi.spyOn(api, "generateTaxonomySchema").mockResolvedValue(schema());
    render(<TaxonomySchemaLine taxonomy={taxonomy} />);
    expect(await screen.findByText(/Not generated/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Generate schema" }));
    expect(await screen.findByText(/Not released/)).toBeTruthy();
    expect(generated).toHaveBeenCalledWith("grid", 1);
  });

  it("asks before it releases, and shows who released it", async () => {
    vi.spyOn(api, "getTaxonomySchema").mockResolvedValue(schema());
    const release = vi.spyOn(api, "releaseSchema").mockResolvedValue(schema({ release_flag: true, released_by: "approver", released_at: "2026-12-06T10:00:00Z" }));
    render(<TaxonomySchemaLine taxonomy={taxonomy} />);
    fireEvent.click(await screen.findByRole("button", { name: "Release schema" }));
    expect(await screen.findByText(/Releasing lets Theme Builder runs/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByText(/Releasing lets Theme Builder runs/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Release schema" }));
    const dialog = await screen.findByText(/Releasing lets Theme Builder runs/);
    const buttons = within(dialog.closest("div")!.parentElement!).getAllByRole("button");
    fireEvent.click(buttons.find((b) => b.textContent === "Release schema")!);
    await waitFor(() => expect(release).toHaveBeenCalledWith("sch_grid_v1", 1));
    expect(await screen.findByText(/Released by approver on 2026-12-06/)).toBeTruthy();
  });

  it("opens a released version in Argus pinned, and a viewer cannot edit or open it", async () => {
    mockSchema(schema({ release_flag: true }));
    const open = vi.spyOn(argusStart, "openNewFlow").mockResolvedValue(undefined as never);
    const { unmount } = render(<TaxonomySchemaLine taxonomy={taxonomy} />);
    fireEvent.click(await screen.findByRole("button", { name: "Schema Workbench" }));
    const bench = within(screen.getByRole("region", { name: "Schema Workbench" }));
    expect(await bench.findByText("Grid · schema v1 · released")).toBeTruthy();
    expect(bench.getByText("All available types")).toBeTruthy();
    fireEvent.click(bench.getByRole("button", { name: "Use in Argus" }));
    await waitFor(() => expect(open).toHaveBeenCalledWith({ schema: { schema_id: "sch_grid_v1", version: 1 } }));
    unmount();
    role = "viewer";
    render(<TaxonomySchemaLine taxonomy={taxonomy} />);
    fireEvent.click(await screen.findByRole("button", { name: "Schema Workbench" }));
    expect(screen.queryByRole("button", { name: "Edit fields" })).toBeNull();
  });

  it("offers 'Try in Argus' for a draft, shows the routing of a field and reports a conflict", async () => {
    const routed = { ...field, status: "draft" as const, document_routing: { doc_types: ["10-K" as const], sections: ["Segments"], fallback: false } };
    mockSchema(schema({ fields: [routed, { ...field, field_id: "other", name: "Other" }] }));
    const save = vi.spyOn(api, "registerSchema").mockRejectedValue(new Error("409 Grid now has version 2. Reload before saving."));
    render(<TaxonomySchemaLine taxonomy={taxonomy} />);
    fireEvent.click(await screen.findByRole("button", { name: "Schema Workbench" }));
    const bench = within(screen.getByRole("region", { name: "Schema Workbench" }));
    expect(bench.getByRole("button", { name: "Try in Argus" })).toBeTruthy();
    expect(await bench.findByText("Segments")).toBeTruthy();
    expect(bench.getByText("Keep the preferred scope")).toBeTruthy();
    fireEvent.click(bench.getByRole("button", { name: /Other/ }));
    expect(bench.getByRole("button", { name: /Other/ }).getAttribute("aria-current")).toBe("true");
    fireEvent.click(bench.getByRole("button", { name: "Edit fields" }));
    fireEvent.click(bench.getByRole("button", { name: "Save new draft version" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    expect((await screen.findByRole("alert")).textContent).toContain("Reload before saving");
    fireEvent.click(bench.getByRole("button", { name: "Cancel" }));
    expect(bench.getByRole("button", { name: "Edit fields" })).toBeTruthy();
  });

  it("adds a field by hand and leaves out one without a name", async () => {
    mockSchema(schema());
    const save = vi.spyOn(api, "registerSchema").mockImplementation(async (draft) => ({ ...draft, version: 2 }));
    render(<TaxonomySchemaLine taxonomy={taxonomy} />);
    fireEvent.click(await screen.findByRole("button", { name: "Schema Workbench" }));
    const bench = within(screen.getByRole("region", { name: "Schema Workbench" }));
    fireEvent.click(await bench.findByRole("button", { name: "Edit fields" }));
    fireEvent.click(bench.getByRole("button", { name: "Add field" }));
    expect(bench.getByRole("button", { name: /New field/ }).getAttribute("aria-current")).toBe("true");
    fireEvent.click(bench.getByRole("button", { name: "Add field" }));
    fireEvent.change(bench.getByLabelText("Field 1 name"), { target: { value: "Capex" } });
    fireEvent.click(bench.getByRole("button", { name: "Save new draft version" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    expect(save.mock.calls[0][0].fields.map((f) => f.name)).toEqual(["Grid revenue", "Capex"]);
    expect(save.mock.calls[0][0].fields[1].field_id).toMatch(/^fld_[0-9a-f]{12}$/);
  });

  it("orders, removes and relaxes the preferred document types of a field", async () => {
    const routed = { ...field, document_routing: { doc_types: ["10-K" as const, "other" as const], sections: [], fallback: true } };
    mockSchema(schema({ release_flag: true, fields: [routed] }));
    const save = vi.spyOn(api, "registerSchema").mockImplementation(async (draft) => ({ ...draft, version: 2, release_flag: false }));
    render(<TaxonomySchemaLine taxonomy={taxonomy} />);
    fireEvent.click(await screen.findByRole("button", { name: "Schema Workbench" }));
    const bench = within(screen.getByRole("region", { name: "Schema Workbench" }));
    fireEvent.click(await bench.findByRole("button", { name: "Edit fields" }));
    fireEvent.click(bench.getByText("Source routing"));
    fireEvent.click(bench.getByLabelText("Search Other earlier"));
    fireEvent.click(bench.getByLabelText("Search SEC annual report (10-K) later"));
    fireEvent.click(bench.getByLabelText("Remove Other"));
    fireEvent.click(bench.getByLabelText("Broaden the search if a preferred source or section is unavailable"));
    fireEvent.click(bench.getByRole("button", { name: "Save new draft version" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith(expect.objectContaining({
      fields: [expect.objectContaining({ document_routing: { doc_types: ["10-K"], sections: [], fallback: false } })],
    }), 1));
  });
});
