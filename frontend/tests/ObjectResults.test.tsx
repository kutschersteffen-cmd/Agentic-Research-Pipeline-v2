// The results of a schema with list objects (spec new-screens, slice 4: AC-21, AC-22): one line per object, one tab per kind.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ArgusRunPage } from "../src/pages/ArgusRunPage";
import { objectRows, objectTypes } from "../src/lib/objectFacts";
import { createQueryClient } from "../src/lib/queryClient";
import type { ExtractedField, ExtractionRecord, ObjectFields } from "../src/types";
import { PanelHost } from "./PanelHost";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const OBJECT_FIELDS: ObjectFields = { paid: { type: "Pay component", dated: true }, cap: { type: "Pay component", dated: true }, goal: { type: "Measure", dated: false } };
const NAMES = { paid: "Paid in", cap: "Cap", goal: "Target", rev: "Revenue" };

const fact = (field_id: keyof typeof NAMES, object: string | null, over: Partial<ExtractedField> = {}): ExtractedField => ({
  field_id, field_name: NAMES[field_id], value: 1, value_state: "found", unit: "USD", confidence: 1, grounded: true, conflicting_sources: false, route: "auto_accept", period_end: "2025-12-31",
  citations: [{ doc_id: "d", company_id: "c1", source_filename: "ar.pdf", doc_type: "annual_report", quote: "The bonus is paid in cash.", page: 12 }] as unknown as ExtractedField["citations"],
  ...(object ? { object_type: object.split(":")[0], object_name: object.split(":")[1], basis: `object:${object.toLowerCase()}` } : {}), ...over });
const record = (company_id: string, fields: ExtractedField[]) => ({ company_id, issuer_key: `I-${company_id}`, name: `Company ${company_id}`, schema_id: "s", run_id: "rA", fields }) as unknown as ExtractionRecord;

let rows: ExtractionRecord[] = [];
let objectFields: ObjectFields | undefined;

beforeEach(() => {
  objectFields = OBJECT_FIELDS;
  rows = [
    record("c1", [
      fact("paid", "Pay component:Annual bonus", { value: 800, route: "review" }), fact("cap", "Pay component:Annual bonus", { value: 2 }),
      fact("paid", "Pay component:Annual bonus", { value: 700, period_end: "2024-12-31" }),
      fact("goal", "Measure:Free cash flow", { period_end: "2025-12-31", value: "cfo" }),
    ]),
    record("c2", [fact("paid", "Pay component:Stock award", { value: "base" })]),
  ];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const path = decodeURIComponent(new URL(input instanceof Request ? input.url : String(input), "http://x").pathname);
    if (path === "/api/runs") return json({ runs: [{ run_id: "rA", run_type: "extraction", status: "completed", created_at: "2026-12-14T10:00:00Z", params: {} }] });
    if (path.endsWith("/results/summary")) return json({ companies: rows.length, fields: Object.entries(NAMES).map(([field_id, field_name]) => ({ field_id, field_name, found: 1 })), field_names: NAMES, object_fields: objectFields });
    if (path.endsWith("/results")) {
      const only = new URL(input instanceof Request ? input.url : String(input), "http://x").searchParams.getAll("company_id");
      const found = only.length ? rows.filter((r) => only.includes(r.company_id)) : rows; // as the server filters
      return json({ total: found.length, results: found });
    }
    return json(path.endsWith("/calls") ? [] : {});
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const mount = () => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost><ArgusRunPage runId="rA" /></PanelHost></MemoryRouter></QueryClientProvider>);
const objects = async () => within(await screen.findByRole("region", { name: "Objects" }));

it("opens on the first company's first kind of object: a table with lines without a click, one tab per kind", async () => { // AC-21
  mount();
  const shown = await objects();
  expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Pay components", "Measures"]);
  expect(shown.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Name", "Year", "Paid in", "Cap"]);
  const lines = shown.getAllByRole("row").filter((r) => r.querySelector("td"));
  expect(lines.map((r) => r.querySelector("th")?.textContent)).toEqual(["Annual bonus", "Annual bonus"]); // two years, the latest first
  expect(lines.map((r) => r.children[1].textContent)).toEqual(["2025", "2024"]);
  fireEvent.click(screen.getByRole("tab", { name: "Measures" }));
  expect(within(screen.getByRole("region", { name: "Objects" })).getByRole("rowheader", { name: "Free cash flow" })).toBeTruthy();
  expect(within(screen.getByRole("region", { name: "Objects" })).queryByRole("columnheader", { name: "Year" })).toBeNull(); // a measure has no reporting year
});

it("switches the company; one without that kind of object says so", async () => { // AC-21
  mount();
  await objects();
  fireEvent.click(screen.getByRole("button", { name: "Company c2" }));
  expect(within(screen.getByRole("region", { name: "Objects" })).getByRole("rowheader", { name: "Stock award" })).toBeTruthy();
  fireEvent.click(screen.getByRole("tab", { name: "Measures" }));
  expect(screen.getByText("Company c2 has no measure in this run.")).toBeTruthy();
});

it("a line opens the panel with the object's fields, the quote of the picked field and Open in review", async () => { // AC-22
  mount();
  const shown = await objects();
  fireEvent.click(shown.getAllByRole("rowheader", { name: "Annual bonus" })[0]);
  const panel = await screen.findByRole("tabpanel", { name: "Value" });
  expect(screen.getAllByText("Annual bonus").length).toBeGreaterThan(0); // the panel's title is the object's name
  expect(within(panel).getByRole("button", { name: "Cap" })).toBeTruthy();
  expect(await within(panel).findByText(/The bonus is paid in cash\./)).toBeTruthy();
  expect(within(panel).getByRole("link", { name: "Open in review" }).getAttribute("href")).toMatch(/^#\/argus\/review\/rA\//);
});

it("keeps the grid of every company and field in a fold, and a run without lists as before", async () => {
  mount();
  await objects();
  expect(screen.queryByRole("region", { name: "Results" })).toBeNull();
  fireEvent.click(screen.getByText("All companies and fields"));
  expect(await screen.findByRole("region", { name: "Results" })).toBeTruthy();
  cleanup();
  objectFields = undefined;
  mount();
  expect(await screen.findByRole("region", { name: "Results" })).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Objects" })).toBeNull();
});

it("lists the kinds of object in schema order and a company's lines newest year first", () => {
  expect(objectTypes(OBJECT_FIELDS)).toEqual([{ type: "Pay component", dated: true, fieldIds: ["paid", "cap"] }, { type: "Measure", dated: false, fieldIds: ["goal"] }]);
  expect(objectRows(rows[0], "Pay component", OBJECT_FIELDS).map((r) => r.year)).toEqual(["2025", "2024"]);
});

it("a line's panel has the fields, then the source, then the stored attributes in a fold; a kind without years names none", async () => {
  mount();
  const shown = await objects();
  fireEvent.click(shown.getAllByRole("rowheader", { name: "Annual bonus" })[0]);
  const panel = await screen.findByRole("tabpanel", { name: "Value" });
  const fold = within(panel).getByText("Details for checking").closest("details")!;
  expect(fold.textContent).toContain("Field id"); // the codes are in the fold
  const quote = await within(panel).findByText(/The bonus is paid in cash\./);
  expect(fold.compareDocumentPosition(quote) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy(); // the quote stands above the fold
  expect(screen.getByText("Company c1 · 2025")).toBeTruthy();
  fireEvent.click(screen.getByRole("tab", { name: "Measures" }));
  fireEvent.click(within(screen.getByRole("region", { name: "Objects" })).getByRole("rowheader", { name: "Free cash flow" }));
  await waitFor(() => expect(document.querySelector(".ctx-head p")?.textContent).toBe("Company c1")); // a kind without years: no year beside the company, though the fact carries one
});

it("words of the model stand with a capital, a short one in capitals", async () => {
  mount();
  fireEvent.click(await screen.findByRole("tab", { name: "Measures" }));
  expect((await objects()).getByText("CFO")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Company c2" }));
  fireEvent.click(screen.getByRole("tab", { name: "Pay components" }));
  expect((await objects()).getByText("Base")).toBeTruthy();
});

it("the panel writes a word the way the table does", async () => {
  mount();
  await objects();
  fireEvent.click(screen.getByRole("button", { name: "Company c2" }));
  fireEvent.click(within(screen.getByRole("region", { name: "Objects" })).getByRole("rowheader", { name: "Stock award" }));
  const panel = await screen.findByRole("tabpanel", { name: "Value" });
  expect(within(panel.querySelector<HTMLElement>("[aria-label='Fields of this object']")!).getByText("Base")).toBeTruthy();
});

it("a field the model left without a value reads as a dash in the table and in the panel", async () => {
  rows = [record("c1", [fact("paid", "Pay component:Annual bonus", { value: 800 }), fact("cap", "Pay component:Annual bonus", { value: null, value_state: "not_found" })])];
  mount();
  const table = await objects();
  expect(table.getByRole("button", { name: "Annual bonus, Cap" }).textContent).toBe("—");
  fireEvent.click(table.getByRole("rowheader", { name: "Annual bonus" }));
  const panel = await screen.findByRole("tabpanel", { name: "Value" });
  expect(within(panel.querySelector<HTMLElement>("[aria-label='Fields of this object']")!).getAllByText("—").length).toBeGreaterThan(0);
});
