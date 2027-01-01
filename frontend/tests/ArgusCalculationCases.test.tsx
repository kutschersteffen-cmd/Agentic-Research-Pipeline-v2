// One company's case in the panel of the Calculations tab (spec calculation-workbench, slice 4, "The single case").
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { pickIn } from "./pick";
import { SETUP } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { CASE_WAITING, caseText, type CalcCase, type CalcResult } from "../src/lib/argusCalculations";
import { bodyOf, formOf, usable } from "../src/features/argus/calculations/caseForm";
import { Calculations } from "../src/features/argus/calculations/Calculations";
import type { ArgusProfileOverrides, Project } from "../src/types";
import { answerWrites, never, pressUnanswered } from "./noAnswer";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const project: Project = { project_id: "esg", name: "ESG", universe: ["a", "b"], document_kinds: [], settings: {} as ArgusProfileOverrides, setup: SETUP,
  schema_ref: { schema_id: "s", version: 3 }, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1 };
const FIELDS = [
  { field_id: "fe", name: "Renewable energy", data_type: "number", unit: "MWh" },
  { field_id: "ft", name: "Total energy use", data_type: "number", unit: "MWh", object_type: "energy" },
  { field_id: "fs", name: "Renewable share", data_type: "percentage", unit: "%" },
  { field_id: "fp", name: "Plan approved", data_type: "boolean" }, { field_id: "fd", name: "Report date", data_type: "date" },
  { field_id: "fk", name: "Coal class", data_type: "enum", allowed_values: ["high", "low"] }, { field_id: "fc", name: "Country", data_type: "string" },
];
const input = (field_id: string, name: string, value: number | string | boolean | null, over: object = {}) =>
  ({ field_id, name, year: 2025, part: null, value, unit: "MWh", status: value === null ? null : "approved", origin: "read", run_id: value === null ? null : "r1", item_key: value === null ? null : `b/${field_id}`, ...over });
const row = (company_id: string, over: Partial<CalcResult> = {}): CalcResult => ({ company_id, year: 2025, state: "calculated", value: 24, unit: "%", parts: null, reason: null, way: 1, worked: "24 ÷ 100",
  inputs: [input("fe", "Renewable energy", 1260860), input("ft", "Total energy use", 5263457)], printed: null, gap: null, case_id: null, open_case: null, released_value: 24, ...over }) as CalcResult;
const LINE = { calculation_id: "c1", field_id: "fs", addon_id: null, name: "Renewable share", unit: "%", released_version: 1, has_draft: false, has_suggestion: false, counts: { calculated: 2, check: 0, waiting: 0, missing: 0, refused: 0 } };
const GROUP = { name: "Industry", choices: ["Energy trading", "Power generation"] };
const caseOf = (state: string, over: Partial<CalcCase> = {}): CalcCase => ({ case_id: "k1", company_id: "b", year: 2025, state, author: "Alice", reason: "Checked", body: { values: { ft: { own: 5000000, source: "Report" } } },
  note: null, decided_by: null, result: row("b", { value: 25.2 }), ...over }) as CalcCase;

interface World { role: string; group: unknown; rows: CalcResult[]; cases: CalcCase[]; calls: string[]; me: object; conflict: boolean; draft: unknown; objects?: boolean; previewed?: CalcResult[] }

function stub(over: Partial<World> = {}): World {
  const w: World = { role: "analyst", group: null, rows: [row("a"), row("b")], cases: [], calls: [], me: {}, conflict: false, draft: null, ...over };
  const released = () => ({ ways: ["[Renewable energy] / [Total energy use] * 100"], scope: null, group: w.group });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const { pathname: path } = new URL(req ? req.url : String(input), "http://x");
    const method = req?.method ?? init?.method ?? "GET";
    const text = req ? await req.clone().text() : String(init?.body ?? "");
    const P = "/api/argus/projects/esg";
    if (path === "/api/me") return json({ user_id: "u1", role: w.role, name: "Alice", ...w.me });
    if (path === "/api/extraction/schemas/s") return json({ schema_id: "s", version: 3, fields: FIELDS });
    if (path === `${P}/results`) return json({ year: 2025, sectors: [], fields: [], rows: [{ company_id: "a", name: "Alpha", values: {} }, { company_id: "b", name: "Beta", values: {} }] });
    w.calls.push(`${method} ${path.replace(`${P}/calculations`, "")} ${text}`.trim());
    if (path === `${P}/calculations` && method === "GET") return json({ year: 2025, last_run_at: null, running: false, calculations: [LINE] });
    if (path === `${P}/calculations/c1` && method === "GET")
      return json({ calculation_id: "c1", rev: 2, name: "Renewable share", unit: "%", released: released(), draft: w.draft, suggestion: null, versions: [{ version: 1, body: released(), released_by: "u1", released_at: "2026-12-29T10:00:00Z" }], years: [2025], inputs: [] });
    if (path === `${P}/calculations/c1/draft` && w.conflict) return json({ detail: "Someone else changed this calculation. Load it again." }, 409);
    if (path === `${P}/calculations/c1/try`) return json({ errors: [null], works_for: [2], rows: w.previewed && text.includes('"case":{') ? w.previewed : w.rows });
    if (path === `${P}/calculations/c1/results`) return json({ year: 2025, rows: w.rows });
    if (path === `${P}/calculations/c1/values`)
      return json({ fields: [{ field_id: "ft", name: "Total energy use", year: 2025, values: [
        { run_id: "r1", item_key: "b/ft", value: 5263457, unit: "MWh", status: "approved", basis: null }, { run_id: "r0", item_key: "b/ft0", value: 5000000, unit: "MWh", status: "approved", basis: null, ...(w.objects ? { object: "Power", answers: { level: "segment" } } : {}) }] }] });
    if (path === `${P}/calculations/c1/cases` && method === "GET") return json({ cases: w.cases });
    if (path === `${P}/calculations/c1/cases` && method === "POST") { w.cases = [caseOf("proposed", { body: JSON.parse(text).body }), ...w.cases]; return json(w.cases[0], 201); }
    if (path.startsWith(`${P}/calculations/c1/cases/`)) return json(caseOf("approved"));
    return json({ detail: `unexpected ${method} ${path}` }, 404);
  }));
  return w;
}

function mount(companyId = "b") {
  render(<QueryClientProvider client={createQueryClient()}><PanelHost><Calculations project={project} calculationId="c1" companyId={companyId} search="" /></PanelHost></QueryClientProvider>);
}
const panel = async () => within(await screen.findByRole("tabpanel", { name: "Value" }));
const inputRow = async (name: string) => within((await (await panel()).findByText(name)).closest("li")!);
const posted = (w: World, start: string) => w.calls.filter((c) => c.startsWith(start)).map((c) => JSON.parse(c.slice(c.indexOf("{"))));

beforeEach(() => { window.location.hash = ""; setMe({ user_id: "u1", role: "analyst", name: "Alice" } as never); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

describe("what a case says", () => {
  it("turns what a person changed into the body the server takes, and sees what is missing", () => {
    const form = { values: { ft: { kind: "own" as const, own: "5000000", of: "number" as const, source: " Report " }, fe: { kind: "leave_out" as const } }, parts: { A: "Steel" }, objects: { energy: "Alpha SE" }, formula: " ", accepted: [] };
    expect(bodyOf(form)).toEqual({ values: { ft: { own: 5000000, source: "Report" }, fe: { leave_out: true } }, parts: { A: "Steel" }, objects: { energy: "Alpha SE" } });
    expect(usable(form)).toBe(true);
    expect(usable({ ...form, values: { ft: { kind: "own", own: "", of: "number", source: "Report" } } })).toBe(false);
    expect(usable({ ...form, values: { ft: { kind: "own", own: "5", of: "number", source: " " } } })).toBe(false);
    expect(usable({ values: {}, parts: {}, objects: {}, formula: null, accepted: [] })).toBe(false);
    expect(formOf(bodyOf(form)).values.ft).toEqual({ kind: "own", own: "5000000", of: "number", source: "Report" });
  });
  it("keeps the kind of an own yes, no or text on the way to the server and back", () => {
    const body = { values: { fp: { own: false, source: "Report" }, fc: { own: "2030-12-31", source: "Report" } } };
    expect(bodyOf(formOf(body))).toEqual(body);
    expect(usable(formOf(body))).toBe(true);
  });
  it("names the case of a row: the approved one counts before the one that waits", () => {
    expect(caseText({ case_id: "k", open_case: "j" })).toBe("Own case, approved");
    expect(caseText({ case_id: null, open_case: "j" })).toBe("Own case, waits for approval");
    expect(caseText({ case_id: null, open_case: null })).toBeNull();
  });
});

describe("the case in the panel", () => {
  it("offers another stored value, shows what it gives, and saves only what changed with the reason", async () => {
    const w = stub();
    mount();
    const total = await inputRow("Total energy use");
    fireEvent.click(total.getByRole("button", { name: "Change" }));
    expect((await total.findByRole("button", { name: "5,263,457 MWh (used now)" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(total.getByRole("button", { name: "5,000,000 MWh" }));
    expect(await (await panel()).findByText(/With your change:/)).toBeTruthy();
    expect(await (await panel()).findByText(/Without your change:/)).toBeTruthy();
    await waitFor(() => expect(posted(w, "POST /c1/try").at(-1).case).toEqual({ company_id: "b", body: { values: { ft: { pick: { run_id: "r0", item_key: "b/ft0" } } } } }));
    const save = (await panel()).getByRole("button", { name: "Save for Beta only" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true); // no reason yet
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "The older run is the audited one" } });
    await waitFor(() => expect(save.disabled).toBe(false));
    fireEvent.click(save);
    await waitFor(() => expect(posted(w, "POST /c1/cases").at(-1)).toEqual({ company_id: "b", year: 2025, reason: "The older run is the audited one", body: { values: { ft: { pick: { run_id: "r0", item_key: "b/ft0" } } } } }));
  });
  it("takes an own value with its source, and Undo takes it back", async () => {
    const w = stub({ rows: [row("a"), row("b", { state: "missing", value: null, reason: "Missing: Base year", inputs: [input("ft", "Total energy use", null)] })] });
    mount();
    const total = await inputRow("Total energy use");
    fireEvent.click(total.getByRole("button", { name: "Change" }));
    fireEvent.change(total.getByLabelText("Own value"), { target: { value: "2005" } });
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "Printed in the report" } });
    expect(((await panel()).getByRole("button", { name: "Save for Beta only" }) as HTMLButtonElement).disabled).toBe(true); // no source yet
    fireEvent.change(total.getByLabelText("Source"), { target: { value: "Annual report, p. 12" } });
    await waitFor(() => expect(((screen.getByRole("button", { name: "Save for Beta only" })) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(total.getByRole("button", { name: "Undo" }));
    expect(((await panel()).getByRole("button", { name: "Save for Beta only" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(total.getByRole("button", { name: "Change" }));
    fireEvent.change(total.getByLabelText("Own value"), { target: { value: "2005" } });
    fireEvent.change(total.getByLabelText("Source"), { target: { value: "Annual report, p. 12" } });
    fireEvent.click(screen.getByRole("button", { name: "Save for Beta only" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases").at(-1).body).toEqual({ values: { ft: { own: 2005, source: "Annual report, p. 12" } } }));
  });
  it("asks for an own value as the field's type says", async () => {
    const empty = (id: string, name: string) => input(id, name, null, { unit: null });
    const w = stub({ rows: [row("a"), row("b", { value: true, unit: null, worked: "yes = yes: yes", inputs: [empty("fp", "Plan approved"), empty("fd", "Report date"), empty("fk", "Coal class"), empty("fc", "Country")] })] });
    mount();
    expect(await (await panel()).findByText("Yes")).toBeTruthy();
    for (const [name, value] of [["Plan approved", "No"], ["Report date", "31 Mar 2025"], ["Coal class", "high"], ["Country", "Peru"]]) {
      const one = await inputRow(name);
      fireEvent.click(one.getByRole("button", { name: "Change" }));
      const list = one.queryByRole("combobox", { name: "Own value" });
      if (list) await pickIn(list, value);
      else fireEvent.change(one.getByLabelText("Own value"), { target: { value } });
      fireEvent.change(one.getByLabelText("Source"), { target: { value: "p. 9" } });
    }
    expect((await inputRow("Plan approved")).getByText("No", { selector: ".mono" })).toBeTruthy();
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "Read by hand" } });
    fireEvent.click(screen.getByRole("button", { name: "Save for Beta only" }));
    const source = "p. 9";
    await waitFor(() => expect(posted(w, "POST /c1/cases").at(-1).body).toEqual({ values: {
      fp: { own: false, source }, fd: { own: "2025-03-31", source }, fk: { own: "high", source }, fc: { own: "Peru", source } } }));
  });
  it("leaves an input out", async () => {
    const w = stub();
    mount();
    const energy = await inputRow("Renewable energy");
    fireEvent.click(energy.getByRole("button", { name: "Change" }));
    fireEvent.click(energy.getByRole("button", { name: "Leave out" }));
    expect(energy.getByText("Left out")).toBeTruthy();
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "Not part of the group" } });
    fireEvent.click((await panel()).getByRole("button", { name: "Save for Beta only" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases").at(-1).body).toEqual({ values: { fe: { leave_out: true } } }));
  });
  it("sorts parts into the choices of the group list", async () => {
    const parts = [input("fe", "Segment revenue", 1083, { part: "Offshore" }), input("fe", "Segment revenue", 11965, { part: "Trading" })];
    const w = stub({ group: GROUP, rows: [row("a"), row("b", { state: "check", reason: "2 parts have no Industry.", parts: [{ name: "Not assigned", share: 100 }], value: "Not assigned 100.0 %", inputs: parts })] });
    mount();
    await pickIn(await (await panel()).findByRole("combobox", { name: "Trading" }), "Energy trading");
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "As in the report" } });
    fireEvent.click((await panel()).getByRole("button", { name: "Save for Beta only" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases").at(-1).body).toEqual({ parts: { Trading: "Energy trading" } }));
  });
  it("shows the choices that count in this year, also those of another year, and keeps them when one changes", async () => {
    const parts = [input("fe", "Segment revenue", 1083, { part: "Offshore" }), input("fe", "Segment revenue", 11965, { part: "Trading" })];
    const w = stub({ group: GROUP, rows: [row("a"), row("b", { parts: [{ name: "Energy trading", share: 91.7 }], value: "Energy trading 91.7 %", inputs: parts })],
      cases: [caseOf("approved", { year: 2024, body: { parts: { Offshore: "Power generation", Trading: "Energy trading" } } })] });
    mount();
    const trading = await (await panel()).findByRole("combobox", { name: "Trading" });
    await waitFor(() => expect(trading.textContent).toContain("Energy trading"));
    await pickIn(await (await panel()).findByRole("combobox", { name: "Offshore" }), "Not assigned");
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "Not a power plant" } });
    fireEvent.click((await panel()).getByRole("button", { name: "Save for Beta only" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases").at(-1).body).toEqual({ parts: { Offshore: "Not assigned", Trading: "Energy trading" } }));
  });
  it("counts an own value in the unit of the field and says so", async () => {
    stub({ rows: [row("a"), row("b", { inputs: [input("ft", "Total energy use", 5263457, { unit: "GWh" })] })] });
    mount();
    const total = await inputRow("Total energy use");
    fireEvent.click(total.getByRole("button", { name: "Change" }));
    fireEvent.change(total.getByLabelText("Own value"), { target: { value: "5000" } });
    expect(total.getByText("Counted in MWh, as the field is.")).toBeTruthy();
    expect(total.getByText(/5,000 MWh/)).toBeTruthy(); // not in the unit the report printed
  });
  it("shows the second person what a case changes", async () => {
    setMe({ user_id: "u2", role: "approver", name: "Bob" } as never);
    const result = row("b", { state: "check", reason: "Check scope: x.", inputs: [input("ft", "Total energy use", 5000000, { origin: "own" })] });
    stub({ me: { user_id: "u2", name: "Bob", role: "approver" },
      cases: [caseOf("proposed", { body: { values: { ft: { own: 5000000, source: "Annual report, p. 12" } }, parts: { Trading: "Energy trading" }, objects: { energy: "Beta AG" }, formula: "[Renewable energy] * 2", accepted: ["Check scope: x."] }, result: { ...result, objects: [{ type_id: "energy", name: "Energy use", chosen: "Beta AG", options: [] }] } })] });
    mount();
    const notice = within(await screen.findByRole("region", { name: CASE_WAITING }));
    expect(notice.getByText(/Total energy use is set to .*Source: Annual report, p. 12/)).toBeTruthy();
    expect(notice.getByText("Trading: Energy trading")).toBeTruthy();
    expect(notice.getByText("Energy use: Beta AG")).toBeTruthy();
    expect(notice.getByText("Its own formula: [Renewable energy] * 2")).toBeTruthy();
    expect(notice.getByText("The check “Check scope: x.” is accepted.")).toBeTruthy();
    expect(notice.getByText("Check: Check scope: x.")).toBeTruthy();
  });
  it("colours only the words that ask a person: the check of an approved case, not its name", async () => {
    stub({ rows: [row("a"), row("b", { state: "check", reason: "The parts add up to 114.9 % of Total revenue.", case_id: "k1" })], cases: [caseOf("approved")] });
    mount();
    const cell = (await screen.findAllByText("Own case, approved"))[0].closest(".calc-state")!;
    const words = [...cell.querySelectorAll(".calc-word")].map((e) => e.textContent);
    expect(words).toEqual(["The parts add up to 114.9 % of Total revenue."]);
    expect(cell.querySelector(".calc-word")!.closest(".calc-state")).toBe(cell);
    expect(screen.getAllByText("Own case, approved")[0].classList.contains("calc-word")).toBe(false);
  });
  it("accepts a check with its note", async () => {
    const w = stub({ rows: [row("a"), row("b", { state: "check", reason: "Check scope: Renewable energy is location-based, Total energy use is market-based." })] });
    mount();
    fireEvent.click(await (await panel()).findByRole("button", { name: "Use it with this note" }));
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "Both are fine here" } });
    fireEvent.click((await panel()).getByRole("button", { name: "Save for Beta only" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases").at(-1).body).toEqual({ accepted: ["Check scope: Renewable energy is location-based, Total energy use is market-based."] }));
  });
  it("accepts several checks one after the other, each with its own Undo", async () => {
    const A = "Check scope: Renewable energy is location-based, Total energy use is market-based.", B = "Check scope: Renewable energy is location-based, Total revenue is gross.";
    const w = stub({ rows: [row("a"), row("b", { state: "check", reason: A })] });
    mount();
    fireEvent.click(await (await panel()).findByRole("button", { name: "Use it with this note" }));
    w.rows = [row("a"), row("b", { state: "check", reason: B })]; // what the preview answers once the first check is accepted
    expect(await (await panel()).findByText(`Accepted: ${A}`, { exact: false })).toBeTruthy();
    await waitFor(() => expect(document.querySelector(".calc-panel .calc-state")?.textContent).toContain(B)); // the state line is the check the button below it accepts
    fireEvent.click(await (await panel()).findByRole("button", { name: "Use it with this note" }));
    expect((await panel()).getAllByRole("button", { name: "Undo" })).toHaveLength(2);
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "Both are fine here" } });
    fireEvent.click((await panel()).getByRole("button", { name: "Save for Beta only" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases").at(-1).body).toEqual({ accepted: [A, B] }));
  });
  it("settles a check about a changed input by saving the case again, not by accepting it", async () => {
    const note = "Total energy use changed after the case was approved.";
    const w = stub({ rows: [row("a"), row("b", { state: "check", reason: note, case_id: "k1" })], cases: [caseOf("approved")] });
    mount();
    await (await panel()).findByText("Inputs");
    expect((await panel()).queryByRole("button", { name: "Use it with this note" })).toBeNull();
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "Looked at it again" } });
    fireEvent.click((await panel()).getByRole("button", { name: "Save for Beta only" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases").at(-1).body).toEqual({ values: { ft: { own: 5000000, source: "Report" } } }));
  });
  it("shows the object and its answers under an input, and says what was counted as gross", async () => {
    stub({ rows: [row("a"), row("b", { inputs: [input("ft", "Total energy use", 5263457, { object: "Beta SE", answers: { level: "group" }, assumed: { net: "gross" } })] })] });
    mount();
    const total = await inputRow("Total energy use");
    expect(total.getByText("Beta SE, group")).toBeTruthy();
    expect(total.getByText("Counted as gross: the report does not say.")).toBeTruthy();
  });
  it("shows the object of another stored value, and keeps it under the input once picked", async () => {
    stub({ objects: true, rows: [row("a"), row("b", { inputs: [input("ft", "Total energy use", 5263457, { object: "Alpha SE", answers: { level: "group" } })] })] });
    mount();
    const total = await inputRow("Total energy use");
    fireEvent.click(total.getByRole("button", { name: "Change" }));
    const pick = await total.findByRole("button", { name: /5,000,000 MWh/ });
    expect(pick.textContent).toContain("Power, segment");
    fireEvent.click(pick);
    expect(total.getByText("Power, segment")).toBeTruthy();
    expect(total.queryByText("Alpha SE, group")).toBeNull();
  });
  it("says the object is open, not that the value is missing, when several objects have one", async () => {
    const objects = [{ type_id: "energy", name: "Energy use", chosen: null, options: ["Beta SE", "Beta AG"] }];
    stub({ rows: [row("a"), row("b", { state: "refused", value: null, reason: "Several objects of Energy use: Beta AG, Beta SE. Choose one.", inputs: [input("ft", "Total energy use", null)], objects })] });
    mount();
    const total = await inputRow("Total energy use");
    expect(total.getByText("Several objects have a value: choose one below")).toBeTruthy();
    expect(total.queryByText("Not found in the report")).toBeNull();
  });
  it("keeps the stored state in the state line while the preview is not about a check", async () => {
    const objects = [{ type_id: "energy", name: "Energy use", chosen: null, options: ["Beta SE", "Beta AG"] }];
    const refused = "Several objects of Energy use: Beta AG, Beta SE. Choose one.";
    const w = stub({ rows: [row("a"), row("b", { state: "refused", value: null, reason: refused, objects })], previewed: [row("a"), row("b", { objects })] }); // the preview: calculated
    mount();
    const choice = await (await panel()).findByRole("combobox", { name: "Which object" });
    await pickIn(choice, "Beta AG");
    await waitFor(() => expect(w.calls.some((c) => c.startsWith("POST /c1/try") && c.includes("Beta AG"))).toBe(true));
    await waitFor(() => expect(document.querySelector(".calc-panel .calc-state")?.textContent).toContain(refused));
    expect(document.querySelector(".calc-panel .calc-state")?.textContent).not.toContain("Calculated");
  });
  it("lets a person choose which object counts, as a case", async () => {
    const objects = [{ type_id: "energy", name: "Energy use", chosen: "Beta SE", options: ["Beta SE", "Beta AG, a name that is much too long to fit on one line of the panel"] }];
    const w = stub({ rows: [row("a"), row("b", { objects })] });
    mount();
    await pickIn(await (await panel()).findByRole("combobox", { name: "Which object" }), "Beta AG, a name that is much too long to fit on one line of the panel");
    expect(((await panel()).getByRole("combobox", { name: "Which object" })).textContent).toContain("Beta AG, a name that is much too long"); // the whole name stands in the list
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "The AG is the reporting entity" } });
    fireEvent.click((await panel()).getByRole("button", { name: "Save for Beta only" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases").at(-1).body).toEqual({ objects: { energy: "Beta AG, a name that is much too long to fit on one line of the panel" } }));
  });
  it("keeps the object of the approved case in the list, and takes it back with As the calculation says", async () => {
    const objects = [{ type_id: "energy", name: "Energy use", chosen: "Beta AG", options: ["Beta SE", "Beta AG"] }];
    stub({ rows: [row("a"), row("b", { objects, case_id: "k1" })], cases: [caseOf("approved", { body: { objects: { energy: "Beta AG" } } })] });
    mount();
    const choice = await (await panel()).findByRole("combobox", { name: "Which object" });
    await waitFor(() => expect(choice.textContent).toContain("Beta AG"));
    await pickIn(choice, "As the calculation says");
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "Back to the general object" } });
    expect(((await panel()).getByRole("button", { name: "Save for Beta only" }) as HTMLButtonElement).disabled).toBe(true); // nothing is left to save
  });
  it("writes another formula for this company only", async () => {
    const w = stub();
    mount();
    fireEvent.click(await (await panel()).findByText("Another formula for this company only"));
    fireEvent.change((await panel()).getByLabelText("Formula for this company"), { target: { value: "[Renewable energy] * 2" } });
    fireEvent.change((await panel()).getByLabelText("Reason"), { target: { value: "Own definition" } });
    fireEvent.click((await panel()).getByRole("button", { name: "Save for Beta only" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases").at(-1).body).toEqual({ formula: "[Renewable energy] * 2" }));
  });
});

describe("the decision on a case", () => {
  it("lets one person alone approve or reject their own case, and take it back", async () => {
    setMe({ user_id: "u1", role: "approver", name: "Alice", approves_own: true } as never);
    const w = stub({ rows: [row("a"), row("b", { open_case: "k1" })], cases: [caseOf("proposed")] });
    mount();
    const notice = within(await screen.findByRole("region", { name: "Own case, waits for approval" }));
    expect(notice.getByText("Alice: Checked")).toBeTruthy();
    expect(notice.getByRole("button", { name: "Reject" })).toBeTruthy();
    expect(notice.getByRole("button", { name: "Take back" })).toBeTruthy();
    fireEvent.click(notice.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases/k1/decision").at(-1)).toEqual({ decision: "approve" }));
  });
  it("shows the author who signs in only Take back, and another person Approve and Reject", async () => {
    stub({ rows: [row("a"), row("b", { open_case: "k1" })], cases: [caseOf("proposed")] });
    mount();
    const notice = within(await screen.findByRole("region", { name: "Own case, waits for approval" }));
    expect(notice.getByRole("button", { name: "Take back" })).toBeTruthy();
    expect(notice.queryByRole("button", { name: "Approve" })).toBeNull();
    cleanup();
    setMe({ user_id: "u2", role: "analyst", name: "Bob" } as never);
    stub({ rows: [row("a"), row("b", { open_case: "k1" })], cases: [caseOf("proposed")] });
    mount();
    const other = within(await screen.findByRole("region", { name: "Own case, waits for approval" }));
    expect(other.getByRole("button", { name: "Approve" })).toBeTruthy();
    expect(other.getByRole("button", { name: "Reject" })).toBeTruthy();
    expect(other.queryByRole("button", { name: "Take back" })).toBeNull();
  });
  it("returns an approved case to the general formula, and says so in the table", async () => {
    const w = stub({ rows: [row("a"), row("b", { case_id: "k1", released_value: 24 })], cases: [caseOf("approved")] });
    mount();
    const table = within(await screen.findByRole("region", { name: "Companies" }));
    expect(await table.findByText("Own case, approved")).toBeTruthy();
    fireEvent.click(await (await panel()).findByRole("button", { name: "Return to the general formula" }));
    await waitFor(() => expect(posted(w, "POST /c1/cases/k1/decision").at(-1).decision).toBe("end"));
  });
  it("says in the table that a case waits for approval", async () => {
    stub({ rows: [row("a"), row("b", { state: "missing", value: null, reason: "Missing: Base year", open_case: "k1" })], cases: [caseOf("proposed")] });
    mount();
    const table = within(await screen.findByRole("region", { name: "Companies" }));
    expect(await table.findByText("Own case, waits for approval")).toBeTruthy();
    expect(table.getByText("Missing: Base year")).toBeTruthy();
  });
  it("shows a viewer the case and no buttons that write", async () => {
    stub({ role: "viewer", rows: [row("a"), row("b", { open_case: "k1" })], cases: [caseOf("proposed")] });
    setMe({ user_id: "u3", role: "viewer", name: "Vera" } as never);
    mount();
    const notice = within(await screen.findByRole("region", { name: "Own case, waits for approval" }));
    expect(notice.getByText("Alice: Checked")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Save for/ })).toBeNull();
    expect(notice.queryByRole("button")).toBeNull();
  });
});

it("says after 30 s that a decision on a case got no answer (spec recheck-findings, AC-13)", async () => {
  setMe({ user_id: "u2", role: "analyst", name: "Bob" } as never);
  stub({ rows: [row("a"), row("b", { open_case: "k1" })], cases: [caseOf("proposed")] });
  mount();
  const notice = within(await screen.findByRole("region", { name: "Own case, waits for approval" }));
  answerWrites(/cases\/k1\/decision$/, never);
  await pressUnanswered(() => notice.getByRole("button", { name: "Approve" }));
});
