// What the agent suggested, on the Calculations tab (spec calculation-workbench, slice 5, "The agent"): a formula in the editor,
// a case in the company's panel, and the document and page of each input.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import type { CalcCase, CalcResult } from "../src/lib/argusCalculations";
import { Calculations } from "../src/features/argus/calculations/Calculations";
import type { ArgusProfileOverrides, Project } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const project: Project = { project_id: "esg", name: "ESG", universe: ["a", "b"], document_kinds: [], settings: {} as ArgusProfileOverrides, setup: SETUP,
  schema_ref: { schema_id: "s", version: 3 }, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1 };
const FIELDS = [
  { field_id: "fe", name: "Renewable energy", data_type: "number", unit: "MWh" },
  { field_id: "ft", name: "Total energy use", data_type: "number", unit: "MWh" },
  { field_id: "fs", name: "Renewable share", data_type: "percentage", unit: "%" },
];
const RELEASED = { ways: ["[Renewable energy] / [Total energy use] * 100"], scope: null, group: null };
const SUGGESTED = { ways: ["[Renewable energy] / [Total energy use] * 50"], scope: null, group: null };
const input = (field_id: string, name: string, over: object = {}) =>
  ({ field_id, name, year: 2025, part: null, value: 1260860, unit: "MWh", status: "approved", origin: "read", run_id: "r1", item_key: `b/${field_id}`, ...over });
const row = (over: Partial<CalcResult> = {}): CalcResult => ({ company_id: "b", year: 2025, state: "calculated", value: 24, unit: "%", parts: null, reason: null, way: 1, worked: "24 ÷ 100",
  inputs: [input("fe", "Renewable energy"), input("ft", "Total energy use")], printed: null, gap: null, case_id: null, open_case: null, released_value: 24, ...over }) as CalcResult;
const suggestedCase = { case_id: "k1", company_id: "b", year: 2025, state: "suggested", author: "Agent", reason: "The report names 2005", body: { values: { ft: { own: 5000000, source: "Report" } } },
  note: null, decided_by: null, result: row({ value: 25.2 }) } as CalcCase;

interface World { calls: string[]; draft: unknown; suggestion: unknown; cases: CalcCase[]; sourced: boolean }

function stub(over: Partial<World> = {}): World {
  const w: World = { calls: [], draft: null, suggestion: SUGGESTED, cases: [], sourced: true, ...over };
  vi.stubGlobal("fetch", vi.fn(async (target: RequestInfo | URL, init?: RequestInit) => {
    const req = target instanceof Request ? target : null;
    const { pathname: path, search } = new URL(req ? req.url : String(target), "http://x");
    const method = req?.method ?? init?.method ?? "GET";
    const text = req ? await req.clone().text() : String(init?.body ?? "");
    const P = "/api/argus/projects/esg";
    if (path === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    if (path === "/api/extraction/schemas/s") return json({ schema_id: "s", version: 3, fields: FIELDS });
    if (path === `${P}/results`) return json({ year: 2025, sectors: [], fields: [], rows: [{ company_id: "a", name: "Alpha", values: {} }, { company_id: "b", name: "Beta", values: {} }] });
    w.calls.push(`${method} ${path.replace(`${P}/calculations`, "")}${search} ${text}`.trim());
    if (path === `${P}/calculations` && method === "GET")
      return json({ year: 2025, last_run_at: null, running: false, calculations: [{ calculation_id: "c1", field_id: "fs", addon_id: null, name: "Renewable share", unit: "%", released_version: 1,
        has_draft: !!w.draft, has_suggestion: !!w.suggestion, counts: { calculated: 2, check: 0, waiting: 0, missing: 0, refused: 0 } }] });
    if (path === `${P}/calculations/c1` && method === "GET")
      return json({ calculation_id: "c1", rev: 2, name: "Renewable share", unit: "%", released: RELEASED, draft: w.draft, suggestion: w.suggestion,
        versions: [{ version: 1, body: RELEASED, released_by: "u1", released_at: "2026-12-29T10:00:00Z" }], years: [2025], inputs: [] });
    if (path === `${P}/calculations/c1/suggestion`) {
      w.draft = JSON.parse(text).take ? w.suggestion : w.draft;
      w.suggestion = null;
      return json({ calculation_id: "c1", rev: 3, name: "Renewable share", unit: "%", released: RELEASED, draft: w.draft, suggestion: null, versions: [], years: [2025], inputs: [] });
    }
    if (path === `${P}/calculations/c1/try`) return json({ errors: [null], works_for: [2], rows: [row()] });
    if (path === `${P}/calculations/c1/results`)
      return json({ year: 2025, rows: [row({ inputs: w.sourced ? [input("fe", "Renewable energy", { document: "Beta annual report 2025.pdf", page: 40 }), input("ft", "Total energy use", { document: "Beta annual report 2025.pdf", page: 41 })] : [] })] });
    if (path === `${P}/calculations/c1/values`) return json({ fields: [] });
    if (path === `${P}/calculations/c1/cases` && method === "GET") return json({ cases: w.cases });
    if (path.startsWith(`${P}/calculations/c1/cases/`)) return json({ ...suggestedCase, state: JSON.parse(text).decision === "take" ? "proposed" : "rejected" });
    return json({ detail: `unexpected ${method} ${path}` }, 404);
  }));
  return w;
}

function mount(companyId: string | null = null) {
  render(<QueryClientProvider client={createQueryClient()}><PanelHost><Calculations project={project} calculationId="c1" companyId={companyId} search="" /></PanelHost></QueryClientProvider>);
}
const posted = (w: World, start: string) => w.calls.filter((c) => c.startsWith(start)).map((c) => JSON.parse(c.slice(c.indexOf("{"))));

beforeEach(() => { window.location.hash = ""; setMe({ user_id: "u1", role: "analyst", name: "Alice" } as never); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

describe("the agent's formula in the editor", () => {
  it("shows it in a Proposed box, and Use it makes it the draft at once", async () => {
    const w = stub();
    mount();
    const box = within(await screen.findByRole("group", { name: "Suggestion from the agent" }));
    expect(box.getByText("Proposed")).toBeTruthy();
    expect(box.getByText(SUGGESTED.ways[0])).toBeTruthy();
    fireEvent.click(box.getByRole("button", { name: "Use it" }));
    await waitFor(() => expect(posted(w, "POST /c1/suggestion").at(-1)).toEqual({ rev: 2, take: true }));
    await waitFor(() => expect(screen.queryByRole("group", { name: "Suggestion from the agent" })).toBeNull());
    expect(await screen.findByText("Draft of version 2")).toBeTruthy();
    expect((await screen.findAllByRole("textbox", { name: /Formula/ }))[0]).toHaveProperty("value", SUGGESTED.ways[0]);
  });
  it("says Replace my draft where there is a draft, and Discard leaves the draft as it is", async () => {
    const w = stub({ draft: { ways: ["[Renewable energy] / 2"], scope: null, group: null } });
    mount();
    const box = within(await screen.findByRole("group", { name: "Suggestion from the agent" }));
    expect(box.queryByRole("button", { name: "Use it" })).toBeNull();
    expect(box.getByRole("button", { name: "Replace my draft" })).toBeTruthy();
    fireEvent.click(box.getByRole("button", { name: "Discard" }));
    await waitFor(() => expect(posted(w, "POST /c1/suggestion").at(-1)).toEqual({ rev: 2, take: false }));
    await waitFor(() => expect(screen.queryByRole("group", { name: "Suggestion from the agent" })).toBeNull());
    expect((await screen.findAllByRole("textbox", { name: /Formula/ }))[0]).toHaveProperty("value", "[Renewable energy] / 2");
  });
  it("keeps what the person typed when the suggestion is discarded, and replaces it with Use it", async () => {
    stub();
    mount();
    const box = within(await screen.findByRole("group", { name: "Suggestion from the agent" }));
    const formula = (await screen.findAllByRole("textbox", { name: /Formula/ }))[0];
    fireEvent.change(formula, { target: { value: "[Renewable energy] / 3" } });
    fireEvent.click(await box.findByRole("button", { name: "Replace my draft" }));
    await waitFor(() => expect(screen.queryByRole("group", { name: "Suggestion from the agent" })).toBeNull());
    expect((await screen.findAllByRole("textbox", { name: /Formula/ }))[0]).toHaveProperty("value", SUGGESTED.ways[0]);
  });
  it("keeps the typed text on Discard", async () => {
    stub();
    mount();
    const box = within(await screen.findByRole("group", { name: "Suggestion from the agent" }));
    fireEvent.change((await screen.findAllByRole("textbox", { name: /Formula/ }))[0], { target: { value: "[Renewable energy] / 3" } });
    fireEvent.click(await box.findByRole("button", { name: "Discard" }));
    await waitFor(() => expect(screen.queryByRole("group", { name: "Suggestion from the agent" })).toBeNull());
    expect((await screen.findAllByRole("textbox", { name: /Formula/ }))[0]).toHaveProperty("value", "[Renewable energy] / 3");
  });
  it("shows no box where nothing was suggested", async () => {
    stub({ suggestion: null });
    mount();
    await screen.findByText("Released, version 1");
    expect(screen.queryByRole("group", { name: "Suggestion from the agent" })).toBeNull();
  });
});

describe("the agent's case and the sources in the company panel", () => {
  it("shows the suggested case in a Proposed box: Use it takes it, Discard drops it", async () => {
    const w = stub({ cases: [suggestedCase] });
    mount("b");
    const panel = within(await screen.findByRole("tabpanel", { name: "Value" }));
    const box = within(await panel.findByRole("region", { name: "Case suggested by the agent" }));
    expect(box.getByText("Proposed")).toBeTruthy();
    expect(box.getByText("Agent: The report names 2005")).toBeTruthy();
    fireEvent.click(box.getByRole("button", { name: "Use it" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases/k1/decision").at(-1)).toEqual({ decision: "take" }));
    fireEvent.click(box.getByRole("button", { name: "Discard" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases/k1/decision").at(-1)).toEqual({ decision: "discard" }));
  });
  it("shows the document and page of each input", async () => {
    const w = stub({ suggestion: null });
    mount("b");
    const panel = within(await screen.findByRole("tabpanel", { name: "Value" }));
    expect((await panel.findByText("Beta annual report 2025.pdf, page 40"))).toBeTruthy();
    expect(panel.getByText("Beta annual report 2025.pdf, page 41")).toBeTruthy();
    expect(w.calls.some((c) => c.startsWith("GET /c1/results?year=2025&company_id=b"))).toBe(true);
  });
  it("shows no source where the run has none", async () => {
    stub({ suggestion: null, sourced: false });
    mount("b");
    const panel = within(await screen.findByRole("tabpanel", { name: "Value" }));
    await panel.findByText("Total energy use");
    expect(panel.queryByText(/page \d+/)).toBeNull();
  });
});
