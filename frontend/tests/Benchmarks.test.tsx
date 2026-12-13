// Provider benchmark, slice 2 (spec provider-benchmark): the Benchmarks tab of Definitions, its four steps, the Argus step 2 line.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render as plainRender, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { currentHref } from "../src/lib/sidebar";
import { Definitions } from "../src/features/data_hub/definitions/Definitions";
import { ArgusDocuments } from "../src/pages/ArgusDocuments";
import type { ArgusFlow } from "../src/types";

let role = "analyst";
vi.mock("../src/lib/reviewer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/reviewer")>(),
  useMe: () => ({ user_id: "u", name: "U", role }),
}));

HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };
HTMLDialogElement.prototype.close = function close() { this.removeAttribute("open"); this.dispatchEvent(new Event("close")); };

const render = (ui: ReactElement) => plainRender(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);
const BM = "bm_000000000001";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  role = "analyst";
  window.location.hash = "";
});

const run = { flow_id: "f1", run_id: "R1", reporting_year: 2024, schema_id: "sch_a", schema_version: 1, profile: null, status: "done", step: 3, created_at: "2026-12-13T08:00:00+00:00" };
const view = (over: object = {}) => ({
  benchmark_id: BM, name: "Pilot", created_at: "", created_by: "u", updated_at: "", provider: "msci", provider_name: "MSCI", period_ends: ["2024-12-31"],
  pass_agreement: 0.99, pass_coverage: 0.98, runs: [], mapping: [], schema_id: null, upload: null, ...over,
});
const upload = { rows: 4, issuers: 3, matched: 2, metrics: [{ code: "S1", name: "Scope 1", data_type: "number" }, { code: "S2", name: "Scope 2", data_type: "number" }], unmatched: [{ isin: "DE000X", cik: null, lei: null, name: "Gone AG" }], unchanged: false, blank_values: 0, collisions: [], file_name: "f.csv" };
const mapping = [
  { provider_code: "S1", provider_name: "Scope 1", data_type: "number", field_id: "f_s1", field_name: "Scope 1", tolerance_pct: 1, scale: 1, confirmed: false },
  { provider_code: "S2", provider_name: "Scope 2", data_type: "number", field_id: null, field_name: null, tolerance_pct: 1, scale: 1, confirmed: false },
];

type Call = { method: string; path: string; search: string; body: unknown };
/** Answers `/api/benchmarks…` from a table of "METHOD path" → JSON and records every request. */
function stubApi(answers: Record<string, unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: Request) => {
    const url = new URL(input.url);
    const text = input.method === "GET" ? "" : await input.clone().text();
    calls.push({ method: input.method, path: url.pathname, search: url.search, body: text.startsWith("{") ? JSON.parse(text) : text });
    const answer = answers[`${input.method} ${url.pathname}`];
    return new Response(JSON.stringify(answer ?? { detail: "no stub" }), { status: answer === undefined ? 404 : 200, headers: { "Content-Type": "application/json" } });
  }));
  vi.spyOn(api, "schemasOverview").mockResolvedValue([{ schema_id: "sch_a", name: "Alpha", workspace: "Argus", latest_version: 1, latest_released_version: 1, state: "released", field_count: 2, read_only: false }]);
  vi.spyOn(api, "getSchema").mockResolvedValue({ schema_id: "sch_a", name: "Alpha", description: "", created_at: "", version: 1, fields: [{ field_id: "f_s1", name: "Scope 1" }, { field_id: "f_s2", name: "Scope 2" }] } as never);
  return calls;
}

describe("Benchmarks list and tabs", () => {
  it("shows the empty text and starts a benchmark at step 1 (AC-42, AC-41)", async () => {
    const calls = stubApi({ "GET /api/benchmarks": { benchmarks: [] }, "POST /api/benchmarks": view() });
    render(<Definitions benchmarks={[]} />);
    expect(screen.getByRole("tab", { name: "Benchmarks" }).getAttribute("aria-selected")).toBe("true");
    expect(await screen.findByText("No benchmarks yet. A benchmark compares a data provider's values with what ARP extracts.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "New benchmark" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: " Pilot " } });
    fireEvent.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(window.location.hash).toBe(`#/definitions/benchmarks/${BM}/1`));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ name: "Pilot" });
  });

  it("lists benchmarks with provider, companies, runs and date", async () => {
    stubApi({ "GET /api/benchmarks": { benchmarks: [{ benchmark_id: BM, name: "Pilot", provider: "MSCI", companies: 2, runs: 1, updated_at: "2026-12-13T08:00:00+00:00" }] } });
    render(<Definitions benchmarks={[]} />);
    const cells = within(await screen.findByRole("row", { name: /Pilot/ })).getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toEqual(["Pilot", "MSCI", "2", "1", "2026-12-13"]);
    expect(screen.getByRole("link", { name: "Pilot" }).getAttribute("href")).toBe(`#/definitions/benchmarks/${BM}/1`);
  });

  it("switches tabs by address (AC-54)", () => {
    stubApi({ "GET /api/benchmarks": { benchmarks: [] } });
    render(<Definitions benchmarks={[]} />);
    fireEvent.click(screen.getByRole("tab", { name: "Extraction" }));
    expect(window.location.hash).toBe("#/definitions/extraction");
    fireEvent.click(screen.getByRole("tab", { name: "Benchmarks" }));
    expect(window.location.hash).toBe("#/definitions/benchmarks");
  });

  it("keeps Definitions marked in the sidebar on the Benchmarks tab", () => {
    const links = ["#/argus/ledger", "#/definitions/extraction"];
    expect([currentHref("#/definitions/benchmarks", links), currentHref(`#/definitions/benchmarks/${BM}/3`, links), currentHref("#/definitions/benchmarks", ["#/argus/ledger"])]).toEqual(["#/definitions/extraction", "#/definitions/extraction", null]);
  });

  it("hides New benchmark from a viewer (AC-45b)", async () => {
    role = "viewer";
    stubApi({ "GET /api/benchmarks": { benchmarks: [] } });
    render(<Definitions benchmarks={[]} />);
    await screen.findByText(/No benchmarks yet/);
    expect(screen.queryByRole("button", { name: "New benchmark" })).toBeNull();
  });
});

describe("Benchmark steps", () => {
  it("marks the open step and replaces an unknown step with step 1 (AC-45)", async () => {
    stubApi({ [`GET /api/benchmarks/${BM}`]: view() });
    render(<Definitions benchmarks={[BM, "9"]} />);
    await waitFor(() => expect(window.location.href).toContain(`#/definitions/benchmarks/${BM}/1`));
    cleanup();
    render(<Definitions benchmarks={[BM, "1"]} />);
    const steps = within(await screen.findByRole("navigation", { name: "Benchmark steps" }));
    expect(steps.getAllByRole("link").map((a) => a.textContent)).toEqual(["1 Source", "2 Schema", "3 Run", "4 Compare"]);
    expect(steps.getByRole("link", { name: "1 Source" }).getAttribute("aria-current")).toBe("step");
    expect(screen.getByRole("link", { name: "All benchmarks" }).getAttribute("href")).toBe("#/definitions/benchmarks");
  });

  it("step 1 reports the upload and the companies not in the register; Other asks for a name (AC-41, AC-46)", async () => {
    const calls = stubApi({ [`GET /api/benchmarks/${BM}`]: view({ upload }), [`POST /api/benchmarks/${BM}/source`]: view({ upload }) });
    render(<Definitions benchmarks={[BM, "1"]} />);
    expect((await screen.findByRole("status")).textContent).toBe("4 rows, 2 data points, 2 of 3 companies matched.");
    expect(screen.getByText("Not in the company register (1)")).toBeTruthy();
    expect(screen.getByText("DE000X · Gone AG")).toBeTruthy();
    expect(screen.getByText("Provider values are stored under their own fields and never replace ARP values.")).toBeTruthy();
    expect(screen.queryByLabelText("Provider name")).toBeNull();
    fireEvent.change(screen.getByLabelText("Provider"), { target: { value: "other" } });
    expect(screen.getByLabelText("Provider name")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Provider"), { target: { value: "msci" } });
    expect(screen.queryByLabelText("Provider name")).toBeNull();
    expect((screen.getByLabelText("File") as HTMLInputElement).accept).toBe(".csv,.xlsx");

    fireEvent.change(screen.getByLabelText("File"), { target: { files: [new File(["a"], "f.csv", { type: "text/csv" })] } });
    fireEvent.change(screen.getByLabelText("Period end (if the file has none)"), { target: { value: "2024-12-31" } });
    fireEvent.click(screen.getByRole("button", { name: "Upload" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const sent = String(calls.find((c) => c.method === "POST")?.body);
    expect(sent).toContain('name="provider"');
    expect(sent).toContain("msci");
    expect(sent).toContain("2024-12-31");
    expect(screen.getByRole("link", { name: "Download the template" }).getAttribute("href")).toContain("/api/benchmarks/template.csv");
  });

  it("step 1 uses the singular for one row, data point and company", async () => {
    const one = { ...upload, rows: 1, issuers: 1, matched: 1, metrics: [upload.metrics[0]], unmatched: [] };
    stubApi({ [`GET /api/benchmarks/${BM}`]: view({ upload: one }) });
    render(<Definitions benchmarks={[BM, "1"]} />);
    expect((await screen.findByRole("status")).textContent).toBe("1 row, 1 data point, 1 of 1 company matched.");
  });

  it("step 2 blocks Save mapping while a tolerance is empty", async () => {
    stubApi({ [`GET /api/benchmarks/${BM}`]: view({ upload, schema_id: "sch_a", mapping }) });
    render(<Definitions benchmarks={[BM, "2"]} />);
    const first = within(await screen.findByRole("table", { name: "Field mapping" })).getAllByRole("row")[1];
    fireEvent.change(within(first).getByLabelText("Tolerance %"), { target: { value: "" } });
    expect(screen.getByText("Enter a tolerance and a scale for every row.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Save mapping" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(within(first).getByLabelText("Tolerance %"), { target: { value: "3" } });
    expect((screen.getByRole("button", { name: "Save mapping" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("step 3 says why Open in Argus is off when no schema is picked", async () => {
    stubApi({ [`GET /api/benchmarks/${BM}`]: view({ upload }) });
    render(<Definitions benchmarks={[BM, "3"]} />);
    expect(await screen.findByText(/Pick a schema first\./)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Open in Argus" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("link", { name: "Go to step 2" }).getAttribute("href")).toBe(`#/definitions/benchmarks/${BM}/2`);
  });

  it("step 1 offers a viewer no upload (AC-45b)", async () => {
    role = "viewer";
    stubApi({ [`GET /api/benchmarks/${BM}`]: view({ upload }) });
    render(<Definitions benchmarks={[BM, "1"]} />);
    await screen.findByRole("status");
    expect(screen.queryByRole("button", { name: "Upload" })).toBeNull();
  });

  it("step 2 waits for an upload, then confirms suggestions and saves the mapping (AC-45, AC-48b)", async () => {
    stubApi({ [`GET /api/benchmarks/${BM}`]: view() });
    render(<Definitions benchmarks={[BM, "2"]} />);
    expect(await screen.findByText(/Upload the provider's data first\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Go to step 1" }).getAttribute("href")).toBe(`#/definitions/benchmarks/${BM}/1`);
    cleanup();

    const saved = view({ upload, schema_id: "sch_a", mapping: mapping.map((m) => ({ ...m, confirmed: !!m.field_id })) });
    const calls = stubApi({ [`GET /api/benchmarks/${BM}`]: view({ upload, schema_id: "sch_a", mapping }), [`PUT /api/benchmarks/${BM}/mapping`]: saved });
    render(<Definitions benchmarks={[BM, "2"]} />);
    await screen.findByRole("table", { name: "Field mapping" });
    expect((screen.getByLabelText("Schema") as HTMLSelectElement).value).toBe("sch_a");
    expect(screen.getByRole("link", { name: "Edit fields and rules in Schema Workbench" }).getAttribute("href")).toBe("#/definitions/extraction/sch_a");
    const [first, second] = within(screen.getByRole("table", { name: "Field mapping" })).getAllByRole("row").slice(1);
    expect((within(second).getByLabelText("Confirmed") as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Confirm all suggestions" }));
    expect((within(first).getByLabelText("Confirmed") as HTMLInputElement).checked).toBe(true);
    expect((within(second).getByLabelText("Confirmed") as HTMLInputElement).checked).toBe(false);
    fireEvent.change(within(first).getByLabelText("Tolerance %"), { target: { value: "2.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save mapping" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ rows: [
      { provider_code: "S1", field_id: "f_s1", tolerance_pct: 2.5, scale: 1, confirmed: true },
      { provider_code: "S2", field_id: null, tolerance_pct: 1, scale: 1, confirmed: false },
    ] });
  });

  describe("draft from the methodology document", () => {
    const ready = (over: object = {}) => view({ upload, draft_id: "dr_1", ...over });
    const draftIs = (status: string, message = "") =>
      vi.spyOn(api, "getSchemaDraft").mockResolvedValue({ draft_id: "dr_1", status, message, name: "Pilot schema" } as never);

    it("starts a draft from the dialog and keeps its id on the benchmark (AC-50)", async () => {
      const calls = stubApi({ [`GET /api/benchmarks/${BM}`]: view({ upload }), [`PATCH /api/benchmarks/${BM}`]: ready() });
      const start = vi.spyOn(api, "startSchemaDraft").mockResolvedValue({ draft_id: "dr_1", run_id: "r", schema_id: "sch_x" });
      draftIs("running");
      render(<Definitions benchmarks={[BM, "2"]} />);
      fireEvent.click(await screen.findByRole("button", { name: "Draft from the methodology document" }));
      expect((screen.getByLabelText("Schema name") as HTMLInputElement).value).toBe("Pilot schema");
      expect((screen.getByLabelText("Kind") as HTMLSelectElement).selectedOptions[0].textContent).toBe("Disclosure requirements");
      const pdf = new File(["x"], "method.pdf", { type: "application/pdf" });
      fireEvent.change(screen.getByLabelText("File", { selector: "input" }), { target: { files: [pdf] } });
      fireEvent.click(screen.getByRole("button", { name: "Draft" }));
      await waitFor(() => expect(start).toHaveBeenCalledWith({ file: pdf, name: "Pilot schema", kind: "disclosures", focus: undefined }));
      await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ draft_id: "dr_1" }));
      expect(await screen.findByText("Drafting…")).toBeTruthy();
    });

    it("links a finished draft to the Workbench with a return address (AC-50)", async () => {
      stubApi({ [`GET /api/benchmarks/${BM}`]: ready() });
      draftIs("done");
      render(<Definitions benchmarks={[BM, "2"]} />);
      const link = await screen.findByRole("link", { name: "Review in Schema Workbench" });
      expect(link.getAttribute("href")).toBe(`#/definitions/extraction?draft=dr_1&return=%23%2Fdefinitions%2Fbenchmarks%2F${BM}%2F2`);
    });

    it("says why a draft failed (AC-52)", async () => {
      stubApi({ [`GET /api/benchmarks/${BM}`]: ready() });
      draftIs("failed", "The document has no text.");
      render(<Definitions benchmarks={[BM, "2"]} />);
      expect(await screen.findByText("Drafting failed: The document has no text.")).toBeTruthy();
    });

    it("picks the saved schema once and drops schema and draft from the address (AC-51)", async () => {
      const calls = stubApi({ [`GET /api/benchmarks/${BM}`]: ready(), [`PATCH /api/benchmarks/${BM}`]: ready({ schema_id: "sch_a", mapping }) });
      draftIs("saved");
      window.location.hash = `/definitions/benchmarks/${BM}/2?schema=sch_a&draft=dr_1`;
      render(<Definitions benchmarks={[BM, "2"]} search="?schema=sch_a&draft=dr_1" />);
      await waitFor(() => expect(window.location.hash).toBe(`#/definitions/benchmarks/${BM}/2`));
      expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([{ schema_id: "sch_a" }]);
    });

    it("cleans the address for a viewer without sending a change", async () => {
      role = "viewer";
      const calls = stubApi({ [`GET /api/benchmarks/${BM}`]: ready() });
      draftIs("saved");
      window.location.hash = `/definitions/benchmarks/${BM}/2?schema=sch_a&draft=dr_1`;
      render(<Definitions benchmarks={[BM, "2"]} search="?schema=sch_a&draft=dr_1" />);
      await waitFor(() => expect(window.location.hash).toBe(`#/definitions/benchmarks/${BM}/2`));
      expect(calls.some((c) => c.method === "PATCH")).toBe(false);
    });

    it("offers a viewer no draft button, but still shows the draft's state", async () => {
      role = "viewer";
      stubApi({ [`GET /api/benchmarks/${BM}`]: ready() });
      draftIs("running");
      render(<Definitions benchmarks={[BM, "2"]} />);
      expect(await screen.findByText("Drafting…")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Draft from the methodology document" })).toBeNull();
    });
  });

  it("step 2 is read-only for a viewer (AC-45b)", async () => {
    role = "viewer";
    stubApi({ [`GET /api/benchmarks/${BM}`]: view({ upload, schema_id: "sch_a", mapping }) });
    render(<Definitions benchmarks={[BM, "2"]} />);
    await screen.findByRole("table", { name: "Field mapping" });
    expect((screen.getByLabelText("Schema") as HTMLSelectElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Save mapping" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Confirm all suggestions" })).toBeNull();
  });

  it("step 3 lists the runs and opens a flow at its step 2 (AC-48b)", async () => {
    const waiting = { ...run, run_id: null, status: null, created_at: null, step: 2 };
    const calls = stubApi({
      [`GET /api/benchmarks/${BM}`]: view({ upload, schema_id: "sch_a", runs: [waiting], period_ends: ["2023-12-31", "2024-12-31"] }),
      [`POST /api/benchmarks/${BM}/runs`]: { flow_id: "f9" },
    });
    render(<Definitions benchmarks={[BM, "3"]} />);
    const row = within(await screen.findByRole("row", { name: /2024/ })).getAllByRole("cell");
    expect(row.map((c) => c.textContent)).toEqual(["2024", "Alpha v1", "default", "–", "–"]);
    expect(within(row[0]).getByRole("link").getAttribute("href")).toBe("#/argus/f1/2");
    expect(screen.getByText("Find the documents and pick a settings profile in Argus. The run appears here once it starts.")).toBeTruthy();
    expect(within(screen.getByLabelText("Reporting year")).getAllByRole("option").map((o) => o.textContent)).toEqual(["2024", "2023"]);
    fireEvent.click(screen.getByRole("button", { name: "Open in Argus" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/f9/2"));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ reporting_year: 2024 });
  });

  it("step 4 asks to run first when nothing has started (AC-45)", async () => {
    stubApi({ [`GET /api/benchmarks/${BM}`]: view({ upload, schema_id: "sch_a" }) });
    render(<Definitions benchmarks={[BM, "4"]} />);
    expect(await screen.findByText(/Run the benchmark first\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Go to step 3" }).getAttribute("href")).toBe(`#/definitions/benchmarks/${BM}/3`);
  });
});

describe("Benchmark comparison (step 4)", () => {
  const counts = (over: object) => ({ equal: 0, different: 0, arp_only: 0, provider_only: 0, no_result: 0, both_empty: 0, ...over });
  const comparison = {
    run, period_end: "2024-12-31",
    fields: [{ provider_code: "S1", field_name: "Scope 1", field_id: "f_s1", counts: counts({ equal: 1, different: 1, arp_only: 1, provider_only: 1, both_empty: 1 }), classes: {}, agreement: 0.5, agreement_low: 0.09, agreement_high: 0.91, coverage: 0.667, pass: false }],
    rows: [
      { company_id: "b", company_name: "Beta Inc", field_id: "f_s1", provider_code: "S1", outcome: "different", provider_value: 1000, provider_unit: "t", arp: { value: 1100, unit: "t", value_state: "found", page: 14, quote: "Scope 1: 1,100 t", item_key: "k 1", doc_id: "d", period_end: "2024-12-31" }, class: null, stage: null },
      { company_id: "d", company_name: "Delta plc", field_id: "f_s1", provider_code: "S1", outcome: "provider_only", provider_value: 5, arp: { value_state: "not_found" }, class: null, stage: null },
      { company_id: "e", company_name: "Echo SA", field_id: "f_s1", provider_code: "S1", outcome: "no_result", provider_value: 7, arp: null, arp_reason: "documents_held", class: null, stage: null },
      { company_id: "a", company_name: "Alpha Corp", field_id: "f_s1", provider_code: "S1", outcome: "equal", provider_value: 10, arp: { value: 10, value_state: "found" }, class: null, stage: null },
    ],
  };
  const stubCompare = () => stubApi({
    [`GET /api/benchmarks/${BM}`]: view({ upload, schema_id: "sch_a", runs: [run], mapping }),
    [`GET /api/benchmarks/${BM}/comparison`]: comparison,
    [`PUT /api/benchmarks/${BM}/classes`]: view(),
  });

  it("shows the field result, the default Differences filter and the sources (AC-43)", async () => {
    stubCompare();
    render(<Definitions benchmarks={[BM, "4"]} />);
    const fields = within(await screen.findByRole("table", { name: "Fields" }));
    expect(fields.getAllByRole("cell").map((c) => c.textContent)).toEqual(["Scope 1", "1", "1", "1", "1", "0", "1", "50 %", "9–91 %", "67 %", "No"]);
    expect(screen.getByText("Pass: agreement ≥ 99 % and coverage ≥ 98 %.")).toBeTruthy();
    expect((screen.getByLabelText("Run") as HTMLSelectElement).textContent).toBe("2024 · Alpha v1 · default");
    const rows = within(screen.getByRole("table", { name: "Rows" }));
    expect(rows.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell")[0].textContent)).toEqual(["Beta Inc", "Delta plc", "Echo SA"]);
    const beta = within(rows.getByRole("row", { name: /Beta Inc/ })).getAllByRole("cell");
    expect(beta.slice(1, 5).map((c) => c.textContent)).toEqual(["Scope 1", "1,000 t", "1,100 t", 'p. 14: "Scope 1: 1,100 t" Open in Argus']);
    expect(within(beta[4]).getByRole("link", { name: "Open in Argus" }).getAttribute("href")).toBe("#/argus/review/R1/k%201");
    expect(within(rows.getByRole("row", { name: /Delta plc/ })).getAllByRole("cell")[3].textContent).toBe("not found");
    expect(within(rows.getByRole("row", { name: /Echo SA/ })).getAllByRole("cell")[3].textContent).toBe("no result (documents held)");
    fireEvent.click(screen.getByRole("button", { name: "Equal" }));
    expect(within(screen.getByRole("table", { name: "Rows" })).getAllByRole("row").slice(1)).toHaveLength(1);
    expect(within(screen.getByRole("table", { name: "Rows" })).queryByLabelText("Class")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    expect(within(screen.getByRole("table", { name: "Rows" })).getAllByRole("row").slice(1)).toHaveLength(4);
  });

  it("saves a class, and a stage for ARP wrong (AC-44)", async () => {
    const calls = stubCompare();
    render(<Definitions benchmarks={[BM, "4"]} />);
    const beta = await screen.findByRole("row", { name: /Beta Inc/ });
    expect(within(beta).queryByLabelText("Stage")).toBeNull();
    fireEvent.change(within(beta).getByLabelText("Class"), { target: { value: "arp_wrong" } });
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ run_id: "R1", company_id: "b", provider_code: "S1", period_end: "2024-12-31", class: "arp_wrong", stage: null });
  });

  it("sends the stage with ARP wrong, and shows the Stage select once the class is saved (AC-44)", async () => {
    const marked = { ...comparison, rows: comparison.rows.map((r) => (r.company_id === "b" ? { ...r, class: "arp_wrong", stage: null } : r)) };
    const calls = stubApi({ [`GET /api/benchmarks/${BM}`]: view({ upload, schema_id: "sch_a", runs: [run] }), [`GET /api/benchmarks/${BM}/comparison`]: marked, [`PUT /api/benchmarks/${BM}/classes`]: view() });
    render(<Definitions benchmarks={[BM, "4"]} />);
    const beta = await screen.findByRole("row", { name: /Beta Inc/ });
    fireEvent.change(within(beta).getByLabelText("Stage"), { target: { value: "ranking" } });
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    expect(calls.find((c) => c.method === "PUT")?.body).toMatchObject({ class: "arp_wrong", stage: "ranking" });
  });

  it("shows a viewer the table without Class selects (AC-45b)", async () => {
    role = "viewer";
    stubCompare();
    render(<Definitions benchmarks={[BM, "4"]} />);
    await screen.findByRole("row", { name: /Beta Inc/ });
    expect(screen.queryByLabelText("Class")).toBeNull();
  });
});

describe("Argus step 2 of a flow from a benchmark", () => {
  const flow = (benchmark: unknown) => ({ flow_id: "f1", source: "upload", reporting_year: 2024, discovery: null, companies: [], files: [], benchmark }) as unknown as ArgusFlow;

  it("says where the flow comes from and links back (AC-48)", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    plainRender(<ArgusDocuments flow={flow({ benchmark_id: BM, name: "Pilot" })} busy={false} act={() => {}} refresh={() => {}} onContinue={() => {}} />);
    expect(screen.getByText(/^From benchmark Pilot\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to the benchmark" }).getAttribute("href")).toBe(`#/definitions/benchmarks/${BM}/3`);
  });

  it("has no such line on other flows (AC-53)", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    plainRender(<ArgusDocuments flow={flow(null)} busy={false} act={() => {}} refresh={() => {}} onContinue={() => {}} />);
    expect(screen.queryByText(/From benchmark/)).toBeNull();
  });
});
