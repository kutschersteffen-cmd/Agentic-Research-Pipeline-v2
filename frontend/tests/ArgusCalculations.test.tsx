// The Calculations tab of an Argus project (spec calculation-workbench, slice 3).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP } from "./projectSetup";
import { holdOn } from "./hold";
import { pickIn } from "./pick";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { calcHref, gapText, whenStepEnds, numberText, printedText, stateText, unknownName, valueText, yearOf, type CalcResult } from "../src/lib/argusCalculations";
import { Calculations } from "../src/features/argus/calculations/Calculations";
import type { ArgusProfileOverrides, Project } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const project: Project = { project_id: "esg", name: "ESG", universe: ["a", "b"], document_kinds: [], settings: {} as ArgusProfileOverrides, setup: SETUP,
  schema_ref: { schema_id: "s", version: 3 }, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1 };
const FIELDS = [
  { field_id: "fe", name: "Renewable energy", data_type: "number", unit: "MWh" },
  { field_id: "ft", name: "Total energy use", data_type: "number", unit: "MWh" },
  { field_id: "fs", name: "Renewable share", data_type: "percentage", unit: "%" },
  { field_id: "fo", name: "Energy total", data_type: "number", unit: "MWh", object_type: "energy", distinguish: { level: ["group", "site"], net: ["gross", "net"] } },
];
const row = (company_id: string, over: Partial<CalcResult> = {}): CalcResult => ({ company_id, year: 2025, state: "calculated", value: 24, unit: "%", parts: null, reason: null, way: 1, worked: "24 ÷ 100", inputs: [], printed: null, gap: null, ...over }) as CalcResult;
const LINE = { calculation_id: "c1", field_id: "fs", addon_id: null, name: "Renewable share", unit: "%", released_version: 1, has_draft: false, has_suggestion: false, counts: { calculated: 1, check: 0, waiting: 1, missing: 0 } };
const body = (...ways: string[]) => ({ ways, scope: null, group: null });

interface World { role: string; released: unknown; draft: unknown; rows: CalcResult[]; errors: (null | { message: string; start: number; end: number })[]; calls: string[]; lines: unknown[]; years: number[]; conflict: boolean }

function stub(over: Partial<World> = {}): World {
  const w: World = { role: "analyst", released: body("[Renewable energy] / [Total energy use] * 100"), draft: null, rows: [row("a", { value: 24.04, printed: 24, gap: 0.04 }), row("b", { state: "missing", value: null, reason: "Missing: Total energy use", way: null, worked: null })],
    errors: [null], calls: [], lines: [LINE], years: [2025, 2024], conflict: false, ...over };
  const view = () => ({ calculation_id: "c1", rev: 2, name: "Renewable share", unit: "%", released: w.released, draft: w.draft, suggestion: null, versions: [{ version: 1, body: w.released, released_by: "u1", released_at: "2026-12-29T10:00:00Z" }], years: w.years,
    inputs: [{ field_id: "fe", name: "Renewable energy", companies_with_value: 2 }, { field_id: "ft", name: "Total energy use", companies_with_value: 1 }] });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const { pathname: path } = new URL(req ? req.url : String(input), "http://x");
    const method = req?.method ?? init?.method ?? "GET";
    const text = req ? await req.clone().text() : String(init?.body ?? "");
    const P = "/api/argus/projects/esg";
    if (path === "/api/me") return json({ user_id: "u1", role: w.role, name: "Alice" });
    if (path === "/api/extraction/schemas/s") return json({ schema_id: "s", version: 3, fields: FIELDS, object_types: [{ type_id: "energy", name: "Energy use" }] });
    if (path === `${P}/results`) return json({ year: 2025, sectors: [], fields: [], rows: [{ company_id: "a", name: "Alpha", values: {} }, { company_id: "b", name: "Beta", values: {} }] });
    w.calls.push(`${method} ${path.replace(`${P}/calculations`, "")} ${text}`.trim());
    if (path === `${P}/calculations` && method === "GET") return json({ year: 2025, last_run_at: "2026-12-29T10:00:00Z", running: false, calculations: w.lines });
    if (path === `${P}/calculations/run`) return json({ running: true });
    if (path === `${P}/calculations/c1` && method === "GET") return json(view());
    if (path === `${P}/calculations/c1/try`) return json({ errors: w.errors, works_for: w.errors.map(() => 1), rows: w.rows });
    if (path === `${P}/calculations/c1/results`) return json({ year: 2025, rows: w.rows });
    if (path === `${P}/calculations/c1/draft` && w.conflict) return json({ detail: "Someone else changed this calculation. Load it again." }, 409);
    if (path === `${P}/calculations/c1/draft`) { w.draft = JSON.parse(text).body; return json(view()); }
    if (path === `${P}/calculations/c1/release`) { w.released = w.draft ?? w.released; w.draft = null; return json(view()); }
    if (path === `${P}/calculations/c1/formula-draft`) return json({ ways: ["[Renewable energy] / [Total energy use] * 100"] });
    if (path === `${P}/schema/fields`) return json({ field_id: "fh", schema_ref: { schema_id: "s", version: 4 } }, 201);
    return json({ detail: `unexpected ${method} ${path}` }, 404);
  }));
  return w;
}

function mount(calculationId?: string, companyId?: string, search = "", show?: () => void) {
  render(<QueryClientProvider client={createQueryClient()}><PanelHost show={show}><Calculations project={project} calculationId={calculationId} companyId={companyId} search={search} /></PanelHost></QueryClientProvider>);
}

beforeEach(() => { window.location.hash = ""; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

describe("what a person reads", () => {
  it("shows one decimal, no decimals from 1,000, the printed unit and a two-decimal gap", () => {
    expect(numberText(23.955, "%")).toBe("24.0 %");
    expect(numberText(1260860, "MWh")).toBe("1,260,860 MWh");
    expect(gapText(0.0449)).toBe("0.04");
    expect(gapText(null)).toBe("");
    expect(printedText({ printed: 5, printed_unit: "GWh", unit: "MWh" })).toBe("5.0 GWh");
    expect(printedText({ printed: 5, printed_unit: null, unit: "MWh" })).toBe("5.0 MWh");
    expect(printedText({ printed: "yes", printed_unit: null, unit: null })).toBe("yes");
  });
  it("words a value, shares, a state and an unknown name", () => {
    expect(valueText({ value: 3, unit: "%", parts: null })).toBe("3.0 %");
    expect(valueText({ value: "text", unit: null, parts: null })).toBe("text");
    expect(valueText({ value: false, unit: null, parts: null })).toBe("No");
    expect(printedText({ printed: true, printed_unit: null, unit: null })).toBe("Yes");
    expect(valueText({ value: null, unit: null, parts: [{ name: "A", share: 50 }, { name: "B", share: 30 }, { name: "C", share: 20 }] })).toBe("A 50.0 %, B 30.0 % +1");
    expect(stateText({ state: "calculated", way: 2, reason: null }, 2)).toBe("Calculated, way 2");
    expect(stateText({ state: "calculated", way: 1, reason: null }, 1)).toBe("Calculated");
    expect(stateText({ state: "calculated", way: 1, reason: null, inputs: [{ assumed: { net: "gross" } }] as CalcResult["inputs"] }, 1)).toBe("Calculated, counted as gross");
    expect(stateText({ state: "missing", way: null, reason: "Missing: X" }, 1)).toBe("Missing: X");
    expect(unknownName("No field “Hydro power” in this schema.")).toBe("Hydro power");
    expect(unknownName("Something else")).toBeNull();
  });
  it("builds the address and reads the year", () => {
    expect(calcHref("esg")).toBe("#/argus/projects/esg/calculations");
    expect(calcHref("esg", "c 1", "b", 2025)).toBe("#/argus/projects/esg/calculations/c%201/b?year=2025");
    expect(yearOf("?year=2024")).toBe(2024);
    expect(yearOf("?year=x")).toBeNull();
  });
});

describe("the list of calculations", () => {
  it("shows the columns, what is open and the run button", async () => {
    setMe({ user_id: "u1", role: "analyst", name: "Alice" } as never);
    const w = stub();
    mount();
    expect(await screen.findByText("Renewable share")).toBeTruthy();
    for (const h of ["Calculated value", "Calculated", "Open", "Version"]) expect(screen.getAllByText(h).length).toBeGreaterThan(0);
    expect(screen.getByText("1 wait for review")).toBeTruthy();
    expect(screen.getByText("Released, version 1")).toBeTruthy();
    expect(screen.getByText(/No model is used\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Run calculations" }));
    await waitFor(() => expect(w.calls.some((c) => c.startsWith("POST /run"))).toBe(true));
  });
  it("offers the fields that can be calculated in New calculation", async () => {
    stub();
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "New calculation" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("The field the calculation fills")).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Add a field" })).toBeTruthy();
  });
  it("keeps a field with one value per object out of New calculation", async () => {
    stub();
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "New calculation" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).queryByText(/Energy total/)).toBeNull();
  });
  it("hides the write buttons from a viewer", async () => {
    stub({ role: "viewer" });
    mount();
    await screen.findByText("Renewable share");
    expect(screen.queryByRole("button", { name: "Run calculations" })).toBeNull();
    expect(screen.queryByRole("button", { name: "New calculation" })).toBeNull();
  });
});

describe("the editor", () => {
  it("shows the formula, what it gives per company, and the coverage of the inputs", async () => {
    stub();
    mount("c1");
    expect(await screen.findByText("Say it in your own words")).toBeTruthy();
    expect(await screen.findByText("Works for 1 of 2 companies.")).toBeTruthy();
    expect(await screen.findByText("Missing: Total energy use")).toBeTruthy();
    expect(screen.getByText("Released, version 1")).toBeTruthy();
    expect(screen.getByText(/Renewable energy \(2 of 2\)/)).toBeTruthy();
    expect(screen.getAllByText("24.0 %")).toHaveLength(2);
    expect(screen.getByText("0.04")).toBeTruthy();
  });
  it("asks Which figures and Which object only when the formula reads a field with one value per object, and saves the choice", async () => {
    const w = stub({ released: body("[Energy total] / 2") });
    mount("c1");
    expect(await screen.findByLabelText(/Which object/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Which object/), { target: { value: "Alpha SE" } });
    await pickIn(screen.getByRole("combobox", { name: "Which figures, level" }), "site");
    fireEvent.click(await screen.findByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(w.draft).toEqual({ ...body("[Energy total] / 2"), figures: { level: "site" }, objects: { energy: "Alpha SE" } }));
  });
  it("shows no object choice for a formula that reads no such field", async () => {
    stub();
    mount("c1");
    await screen.findByLabelText("Formula");
    expect(screen.queryByLabelText(/Which object/)).toBeNull();
    expect(screen.queryByText(/Which figures/)).toBeNull();
  });
  it("saves a draft, then releases it", async () => {
    const w = stub();
    mount("c1");
    const formula = await screen.findByLabelText("Formula");
    fireEvent.change(formula, { target: { value: "[Renewable energy] * 2" } });
    fireEvent.click(await screen.findByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(w.draft).toEqual(body("[Renewable energy] * 2")));
    await holdOn("Release");
    await waitFor(() => expect(w.released).toEqual(body("[Renewable energy] * 2")));
    expect(w.calls.some((c) => c.startsWith("POST /c1/release"))).toBe(true);
  });
  it("shows what an unsaved way would change as was <value>, and stores nothing", async () => {
    const w = stub();
    mount("c1");
    const formula = await screen.findByLabelText("Formula");
    w.rows = [row("a", { value: 43.9, released_value: null }), row("b", { value: 30, released_value: 25 })];
    fireEvent.change(formula, { target: { value: "[Renewable energy] / [Total energy use] * 200" } });
    expect(await screen.findByText("was empty")).toBeTruthy();
    expect(await screen.findByText("was 25.0 %")).toBeTruthy();
    expect(w.calls.some((c) => c.startsWith("PUT"))).toBe(false);
    expect(w.draft).toBeNull();
  });
  it("puts the sentence's formula in a Proposed box and changes nothing until Use it", async () => {
    const w = stub();
    mount("c1");
    fireEvent.change(await screen.findByLabelText("Say it in your own words"), { target: { value: "Share of renewable energy" } });
    fireEvent.click(screen.getByRole("button", { name: "Write the formula" }));
    expect(await screen.findByText("Proposed")).toBeTruthy();
    expect(w.calls.some((c) => c.startsWith("POST /c1/formula-draft"))).toBe(true);
    expect(w.released).toEqual(body("[Renewable energy] / [Total energy use] * 100"));
    expect(w.calls.some((c) => c.startsWith("POST /c1/release"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Use it" }));
    await waitFor(() => expect(screen.queryByText("Proposed")).toBeNull());
  });
  it("offers to add an unknown field to the extraction", async () => {
    const w = stub({ errors: [{ message: "No field “Hydro power” in this schema.", start: 0, end: 13 }] });
    mount("c1");
    fireEvent.change(await screen.findByLabelText("Formula"), { target: { value: "[Hydro power]" } });
    fireEvent.click(await screen.findByRole("button", { name: "Add it to the extraction" }));
    const dialog = await screen.findByRole("dialog");
    expect((within(dialog).getByLabelText("Name") as HTMLInputElement).value).toBe("Hydro power");
    fireEvent.change(within(dialog).getByLabelText("Unit"), { target: { value: "MWh" } });
    fireEvent.change(within(dialog).getByLabelText("Description for the model"), { target: { value: "Energy from hydro power" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add the field" }));
    await waitFor(() => expect(w.calls.some((c) => c.startsWith("POST /schema/fields") || c.includes("schema/fields"))).toBe(true));
  });
  it("shows a viewer the stored results and no editing buttons", async () => {
    const w = stub({ role: "viewer" });
    mount("c1");
    expect((await screen.findAllByText("24.0 %")).length).toBe(2);
    expect(screen.queryByRole("button", { name: "Save draft" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Hold to release" })).toBeNull();
    expect(w.calls.some((c) => c.includes("/try"))).toBe(false);
  });
  it("shows a company's inputs in the panel, an open one with a Review link", async () => {
    stub({ rows: [row("a", { state: "check", value: null, reason: "Check Total energy use", inputs: [
      { field_id: "ft", name: "Total energy use", year: 2025, part: null, value: 100, unit: "MWh", status: "needs_you", origin: "read", run_id: "r 1", item_key: "a/ft/2025" } as never] })] });
    mount("c1", "a");
    expect(await screen.findByText(/Not reviewed yet/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Review" }).getAttribute("href")).toBe("#/argus/review/r%201/a%2Fft%2F2025");
  });
});

describe("what the review of the tab found", () => {
  it("opens the panel again when the company that is open is picked again", async () => {
    stub();
    const show = vi.fn();
    mount("c1", "a", "", show);
    const table = await screen.findByRole("region", { name: "Companies" });
    const row = (await within(table).findByText("Alpha")).closest("tr")!;
    show.mockClear();
    fireEvent.click(row);
    expect(show).toHaveBeenCalled();
  });
  it("tries the formula without a group list that has fewer than two choices, and sends no empty choice", async () => {
    const w = stub();
    mount("c1");
    fireEvent.click((await screen.findByText("Scope and group list")));
    fireEvent.change(await screen.findByLabelText("Group list"), { target: { value: "Industry" } });
    expect(await screen.findByText("A group list needs at least two choices.")).toBeTruthy();
    await waitFor(() => expect(w.calls.filter((c) => c.includes("/try")).some((c) => c.includes("Industry"))).toBe(false));
    expect((screen.getByRole("button", { name: "Save draft" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Choices of the group list, one per line"), { target: { value: "Steel\nCement\n" } });
    expect((screen.getByLabelText("Choices of the group list, one per line") as HTMLTextAreaElement).value).toBe("Steel\nCement\n"); // the line break stays while typing
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(w.draft).toEqual({ ...body("[Renewable energy] / [Total energy use] * 100"), group: { name: "Industry", choices: ["Steel", "Cement"] } }));
  });
  it("keeps the choices and the open section while the name of the group list is changed", async () => {
    stub();
    mount("c1");
    fireEvent.click(await screen.findByText("Scope and group list"));
    fireEvent.change(await screen.findByLabelText("Group list"), { target: { value: "Industry" } });
    fireEvent.change(screen.getByLabelText("Choices of the group list, one per line"), { target: { value: "Steel\nCement" } });
    fireEvent.change(screen.getByLabelText("Group list"), { target: { value: "" } });
    expect(screen.getByLabelText("Group list")).toBeTruthy(); // the section stays open
    fireEvent.change(screen.getByLabelText("Group list"), { target: { value: "Sector" } });
    expect((screen.getByLabelText("Choices of the group list, one per line") as HTMLTextAreaElement).value).toBe("Steel\nCement");
    expect(screen.queryByText("A group list needs at least two choices.")).toBeNull();
  });
  it("keeps the typed text after a save conflict and says that saving replaces the other person's draft", async () => {
    stub({ conflict: true });
    mount("c1");
    const formula = await screen.findByLabelText("Formula");
    fireEvent.change(formula, { target: { value: "[Renewable energy] * 2" } });
    fireEvent.click(await screen.findByRole("button", { name: "Save draft" }));
    expect(await screen.findByText(/Someone else changed this calculation\./)).toBeTruthy();
    expect(screen.getByText(/your text is kept; saving it now replaces/)).toBeTruthy();
    expect((screen.getByLabelText("Formula") as HTMLTextAreaElement).value).toBe("[Renewable energy] * 2");
  });
  it("drops only the typed text on Discard changes after a conflict, not the other person's draft", async () => {
    const w = stub({ conflict: true, draft: body("[Renewable energy] * 5") });
    mount("c1");
    const formula = await screen.findByLabelText("Formula");
    fireEvent.change(formula, { target: { value: "[Renewable energy] * 2" } });
    fireEvent.click(await screen.findByRole("button", { name: "Save draft" }));
    expect(await screen.findByText(/Someone else changed this calculation\./)).toBeTruthy();
    expect(screen.getByText(/Discard changes drops only your text/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Discard changes" }));
    await waitFor(() => expect((screen.getByLabelText("Formula") as HTMLTextAreaElement).value).toBe("[Renewable energy] * 5"));
    expect(w.calls.filter((c) => c.startsWith("PUT")).map((c) => JSON.parse(c.slice(c.indexOf("{"))).body)).toEqual([body("[Renewable energy] * 2")]); // no PUT that discards the draft
  });
  it("holds Release back while the typed formula is not checked yet", async () => {
    stub();
    mount("c1");
    fireEvent.change(await screen.findByLabelText("Formula"), { target: { value: "[Renewable energy] * 3" } });
    expect((screen.getByRole("button", { name: "Hold to release" }) as HTMLButtonElement).disabled).toBe(true);
    await waitFor(() => expect((screen.getByRole("button", { name: "Hold to release" }) as HTMLButtonElement).disabled).toBe(false));
  });
});

describe("a project that cannot calculate", () => {
  it("says what is missing", () => {
    render(<QueryClientProvider client={createQueryClient()}><Calculations project={{ ...project, universe: [] }} calculationId={undefined} companyId={undefined} search="" /></QueryClientProvider>);
    expect(screen.getByText("This project has no companies yet.")).toBeTruthy();
  });
});

describe("after a release", () => {
  it("makes the project's pages ask again once the step has ended, not before", async () => {
    vi.useFakeTimers();
    try {
      const answers = [true, true, false];
      vi.stubGlobal("fetch", vi.fn(async () => json({ year: 2025, last_run_at: null, running: answers.shift() ?? false, calculations: [] })));
      const queryClient = createQueryClient();
      queryClient.setQueryData(["argus", "projects", "esg", "results"], { rows: [] });
      whenStepEnds(queryClient, "esg");
      await vi.advanceTimersByTimeAsync(0);
      expect(queryClient.getQueryState(["argus", "projects", "esg", "results"])?.isInvalidated).toBe(false); // still running
      await vi.advanceTimersByTimeAsync(2000);
      expect(queryClient.getQueryState(["argus", "projects", "esg", "results"])?.isInvalidated).toBe(false);
      await vi.advanceTimersByTimeAsync(2000);
      expect(queryClient.getQueryState(["argus", "projects", "esg", "results"])?.isInvalidated).toBe(true); // ended
    } finally {
      vi.useRealTimers();
    }
  });
});
