// The run page's facts by object (spec page-reading-fact-vocabulary, slice 5: AC-57, AC-57a, AC-59).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ArgusRunPage } from "../src/pages/ArgusRunPage";
import { distinctionText, factsByObject, factStatus } from "../src/lib/objectFacts";
import { createQueryClient } from "../src/lib/queryClient";
import type { ExtractedField, ExtractionRecord, ObjectFields } from "../src/types";
import { PanelHost } from "./PanelHost";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const PROJECT = { type: "Project", dated: false };
const OBJECT_FIELDS = { scope1: { type: "Emissions", dated: true }, capex: PROJECT, start: PROJECT };
const NAMES = { rev: "Revenue", scope1: "Scope 1 emissions", capex: "Investment", start: "Start of operation" };

const fact = (field_id: keyof typeof NAMES, object: string | null, answers: string, over: Partial<ExtractedField> = {}): ExtractedField => ({
  field_id, field_name: NAMES[field_id], value: 1, value_state: "found", unit: "Mt CO2", confidence: 1, grounded: true, conflicting_sources: false, route: "auto_accept", period_end: "2025-12-31",
  citations: [{ doc_id: "d", doc_type: "annual_report", quote: "q", page: 12 }] as unknown as ExtractedField["citations"],
  ...(object ? { object_type: object.split(":")[0], object_name: object.split(":")[1], basis: `object:${object.toLowerCase()}${answers}` } : {}), ...over });
const record = (fields: ExtractedField[], company_id = "c1") => ({ company_id, issuer_key: "I1", name: `Company ${company_id}`, schema_id: "s", run_id: "rA", fields }) as unknown as ExtractionRecord;

let posts: { url: string; body: Record<string, unknown> }[] = [];
let state = "decided";
let rows: ExtractionRecord[] = [];
let objectFields: ObjectFields | undefined;

beforeEach(() => {
  posts = [];
  state = "decided";
  objectFields = OBJECT_FIELDS;
  rows = [record([
    fact("rev", null, "", { value: 21, unit: "EUR bn" }),
    fact("scope1", "emissions:Group", ":net=gross:gas=co2e", { value: 61.3 }),
    fact("scope1", "emissions:Group", ":net=net:gas=co2e", { value: 55, route: "review" }),
    fact("capex", "project:Lengfurt", "", { value: 500, unit: "EUR million", citations: [] }),
    fact("start", null, "", { value: null, value_state: "not_found", route: "review", citations: [] }),
  ])];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = decodeURIComponent(new URL(input instanceof Request ? input.url : String(input), "http://x").pathname);
    if (path === "/api/runs") return json({ runs: [{ run_id: "rA", run_type: "extraction", status: "completed", created_at: "2026-12-14T10:00:00Z", params: {} }] });
    if (path.endsWith("/results/summary")) return json({ companies: rows.length, fields: Object.entries(NAMES).map(([field_id, field_name]) => ({ field_id, field_name, found: 1 })), field_names: NAMES, object_fields: objectFields });
    if (path.endsWith("/results")) return json({ total: rows.length, results: rows });
    if (path.endsWith("/context")) return json({ etag: "e1" });
    if (path.endsWith("/decision")) {
      if (state === "error") return json({ detail: "The value has changed." }, 409);
      posts.push({ url: path, body: JSON.parse(String(init?.body)) });
      if (state === "decided") rows = [record(rows[0].fields.map((f) => (f.value === 55 ? { ...f, review_status: "approve" } : f)))];
      return json({ state });
    }
    return json(path.endsWith("/calls") ? [] : {});
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const mount = () => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost><ArgusRunPage runId="rA" /></PanelHost></MemoryRouter></QueryClientProvider>);
const facts = async () => {
  fireEvent.click(await screen.findByText("All companies and fields")); // the grid of every company is folded while a list run opens on its objects
  fireEvent.click(await screen.findByRole("button", { name: "Company c1" }));
  return within(screen.getByRole("region", { name: "Facts by object" }));
};
const cells = (row: HTMLElement) => [...row.children].map((c) => c.textContent?.trim());

it("the grid has only the fields without an object type; the company's name opens its facts, one block per object", async () => {
  mount();
  const shown = await facts();
  const grid = within(screen.getByRole("region", { name: "Results" }));
  expect(grid.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Company", "Revenue"]);
  expect(shown.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Group Emissions", "Lengfurt Project"]);
  const body = shown.getAllByRole("row").filter((r) => r.querySelector("td"));
  expect(body.map(cells)).toEqual([
    ["Scope 1 emissions", "2025", "61.3 Mt CO2", "gross, CO2e", "Accepted", "p. 12"],
    ["Scope 1 emissions", "2025", "55 Mt CO2", "net, CO2e", "Needs reviewApprove", "p. 12"],
    ["Investment", "—", "500 EUR m", "—", "Accepted", "—"], // a project has no reporting year
  ]);
  expect(shown.getByText("Not found: Start of operation")).toBeTruthy();
});

it("Approve decides the row's own review item; the filter then has no row and the row reads Approved", async () => {
  mount();
  const shown = await facts();
  fireEvent.click(shown.getByRole("button", { name: "Needs review" }));
  expect(shown.getAllByRole("row")).toHaveLength(2); // head + the one open fact
  fireEvent.click(shown.getByRole("button", { name: "Approve" }));
  expect(await shown.findByText("No fact needs review.")).toBeTruthy();
  expect(posts).toHaveLength(1);
  expect(posts[0].url).toBe("/api/review/runs/rA/items/I1:scope1:2025-12-31|object|emissions|group|net=net|gas=co2e/decision");
  expect(posts[0].body).toMatchObject({ decision: "approve", reason_code: "confirmed", context_etag: "e1" });
  fireEvent.click(shown.getByRole("button", { name: "Needs review" }));
  expect(shown.getByText("Approved")).toBeTruthy();
});

it("an approval that needs a second reviewer stays open and says so; a refused one says why", async () => {
  state = "first_done";
  mount();
  const shown = await facts();
  fireEvent.click(shown.getByRole("button", { name: "Approve" }));
  expect(await shown.findByText("waiting for a second reviewer")).toBeTruthy();
  expect(shown.queryByRole("button", { name: "Approve" })).toBeNull();
  cleanup();
  state = "error";
  mount();
  const again = await facts();
  fireEvent.click(again.getByRole("button", { name: "Approve" }));
  expect((await again.findByRole("alert")).textContent).toContain("The value has changed.");
});

it("more than ten facts get a search over objects and features; a short list has none", async () => {
  mount();
  expect((await facts()).queryByRole("searchbox")).toBeNull();
  cleanup();
  rows = [record([
    ...Array.from({ length: 10 }, (_, i) => fact("capex", `project:Plant ${i}`, "")),
    fact("scope1", "emissions:Group", "", { route: "review" }),
  ])];
  mount();
  const shown = await facts();
  const names = () => shown.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
  expect(names()).toHaveLength(11);
  fireEvent.change(shown.getByRole("searchbox"), { target: { value: "invest plant 7" } });
  expect(names()).toEqual(["Plant 7 Project"]);
  expect(shown.getByText("1 of 11")).toBeTruthy();
  fireEvent.click(shown.getByRole("button", { name: "Needs review" }));
  expect(shown.queryByRole("heading", { level: 3 })).toBeNull();
  expect(shown.queryByText("No fact needs review.")).toBeNull(); // one does, the search hides it
});

it("a page opens the source of that very fact, not of the field's first one", async () => {
  mount();
  const shown = await facts();
  fireEvent.click(shown.getAllByRole("button", { name: "Source of Scope 1 emissions, Group" })[1]);
  const panel = await screen.findByRole("tabpanel", { name: "Value" });
  expect((await within(panel).findAllByRole("button", { name: /Scope 1 emissions/ })).length).toBe(2); // the panel names the object's fields too; the stored value below is that of the pressed fact
  expect(within(panel.querySelector<HTMLElement>(".run-value")!).getByText("55 Mt CO2")).toBeTruthy();
});

it("a company without any fact shows only what was not found", async () => {
  rows = [record([fact("start", null, "", { value: null, value_state: "not_found", citations: [] })])];
  mount();
  const shown = await facts();
  expect(shown.getByText("Not found: Start of operation")).toBeTruthy();
  expect(shown.queryByRole("table")).toBeNull();
  expect(shown.queryByRole("button")).toBeNull();
});

it("a run without object types is shown as before", async () => { // AC-59
  objectFields = undefined;
  rows = [record([fact("rev", null, "")])];
  mount();
  expect(await screen.findByRole("rowheader", { name: "Company c1" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Company c1" })).toBeNull();
  expect(screen.queryByText("Facts by object")).toBeNull();
});

it("words the distinctions and the status", () => {
  expect(distinctionText("object:emissions:group:level=group:net=net:gas=co2e:per=t_cementitious")).toBe("group, net, CO2e, per t cementitious");
  expect(distinctionText("object:emissions:group:s2=market")).toBe("market-based");
  expect(distinctionText("object:target:t2030")).toBe("");
  const status = (over: Partial<ExtractedField>) => factStatus({ ...fact("scope1", "emissions:Group", ""), ...over });
  expect([status({ route: "hold" }), status({ route: "review", review_status: "edit" }), status({ review_status: "reject" }), status({ route: "review", review_status: "" })]).toEqual(["Needs review", "Corrected", "Rejected", "Needs review"]);
});

it("sorts a feature's years, the latest first", () => {
  const years = factsByObject(record([fact("scope1", "emissions:Group", "", { period_end: "2024-12-31" }), fact("scope1", "emissions:Group", "")]), OBJECT_FIELDS);
  expect(years[0].facts.map((f) => f.period_end)).toEqual(["2025-12-31", "2024-12-31"]);
});
