// The Review screen (spec app-layout-linear, slice 8): AC-72 to AC-80.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { PanelHost } from "./PanelHost";
import { api } from "../src/api/client";
import { ArgusReview } from "../src/pages/ArgusReview";
import { createQueryClient } from "../src/lib/queryClient";
import { numberInQuote, passageLines, plainTable, reviewRow } from "../src/lib/reviewRows";
import type { ItemContext, ReviewItem } from "../src/types";
import { alerts, answerWrites, never, NO_ANSWER_YET, pressUnanswered, seconds, stopClock } from "./noAnswer";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const run = { run_id: "R", run_type: "extraction", status: "completed", created_at: "2026-12-06T10:00:00Z", updated_at: "2026-12-06T10:05:00Z", params: { schema_name: "Climate", schema_version: "s:v3" },
  company_count: 2, completed_count: 2, failed_count: 0, review_count: 4, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0 };

const value = (key: string, codes: string[], runId = "R", runType = "extraction"): ReviewItem => ({
  run_id: runId, run_type: runType as ReviewItem["run_type"], kind: "value", item_key: key, state: "pending", escalated: false, high_risk: false, decision: null,
  payload: { name: `Co ${key}`, field_id: `f_${key}`, period_end: "2025-12-31", reason_codes: codes, field: { field_name: `Field ${key}`, value: 61.4, value_state: "found", unit: "Mt", confidence: 0.71, verifier_confidence: 0.8 } },
});
const ITEMS = [value("a", ["verifier_disagrees"]), value("b", ["verifier_disagrees"]), value("c", ["extraction_failed"]), value("d", ["low_confidence"])];
const context = (item: ReviewItem) => ({
  item, etag: `etag-${item.item_key}`, value: { value: 61.4, citations: [{ doc_id: "d1", page: 73, passage_id: "412", match_score: 0.92 }] },
  evidence: [{ doc_id: "d1", doc_type: "annual_report", title: "Annual report 2025", source_filename: null, company_id: null, page: 73, quote: `Scope 1 was 61.4 (${item.item_key})`, char_start: 10, char_end: 40, page_start: 73, page_text: `Before. Scope 1 was 61.4 (${item.item_key}) After.` }],
  field_definition: { field_id: `f_${item.item_key}`, name: "Scope 1 emissions", description: "Direct GHG emissions", extraction_instructions: "Take the group total", unit: "tCO2e", rules: [] },
}) as unknown as ItemContext;

function stub(items: ReviewItem[] = ITEMS, contextOf: (i: ReviewItem) => unknown = context, flows: unknown[] = [], outside: ReviewItem[] = []) {
  const decisions: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    const path = url.pathname;
    if (path === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    if (path === "/api/runs") return json({ runs: [run] });
    if (path === "/api/review/items") return json({ items });
    if (path === "/api/argus/flows") return json({ flows });
    const m = /^\/api\/review\/runs\/[^/]+\/items\/([^/]+)\/(context|decision)$/.exec(path);
    if (m && m[2] === "context") {
      const found = [...items, ...outside].find((i) => i.item_key === m[1]);
      return found ? json(contextOf(found)) : new Response(JSON.stringify({ detail: "Review item not found" }), { status: 404, headers: { "Content-Type": "application/json" } });
    }
    if (m && m[2] === "decision") {
      decisions.push(JSON.parse(String(init?.body)));
      return json({ state: "first_done", snapshot_id: "s", second_reasons: [] });
    }
    return json({});
  }));
  return decisions;
}
const mount = (runId: string | null = "R") => render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusReview runId={runId} itemKey={null} /></PanelHost></QueryClientProvider>);
const rows = () => screen.getAllByRole("row").filter((b) => b.classList.contains("rv-row"));
const chosen = () => rows().find((r) => r.getAttribute("aria-current") === "true")!;
// The panel follows the table by one effect: look the button up again on every try.
const ready = async () => await waitFor(() => expect((screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(false));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Review pills and rows", () => {
  it("AC-72: the pills count the run's open items, the head names the run", async () => {
    stub();
    mount();
    expect(await screen.findByRole("button", { name: "Needs you 4" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Verifier disagrees 2" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Failed 1" })).toBeTruthy();
    expect(await screen.findByText(/Climate v3/)).toBeTruthy();
    expect(screen.getByText("4 values need a decision")).toBeTruthy();
  });

  it("AC-14, AC-15: one chip per reason, the counts add up to All, and a chip shows as many rows as it counts", async () => {
    stub([...ITEMS, value("e", ["extraction_failed"])]);
    mount();
    const all = await screen.findByRole("button", { name: /^All \d+$/ });
    const names = [...document.querySelectorAll(".chips button")].map((b) => b.textContent);
    expect(names).toEqual(["All 5", "Needs you 5", "Failed 2", "Verifier disagrees 2", "Confidence is low 1"]); // All, Needs you, then by count, equal counts by name
    const reasons = names.slice(2).map((n) => Number(/\d+$/.exec(n!)![0]));
    expect(reasons.reduce((a, b) => a + b, 0)).toBe(Number(/\d+$/.exec(all.textContent!)![0]));
    for (const [i, name] of names.slice(2).entries()) {
      fireEvent.click(screen.getByRole("button", { name: name! }));
      await waitFor(() => expect(rows()).toHaveLength(reasons[i]));
    }
  });

  it("says in the list and beside the buttons what the critical review found, and lists it first", async () => {
    const doubted = value("z", ["verifier_disagrees", "check_failed"]);
    Object.assign(doubted.payload.field as object, { checks: [{ check_id: "critical_review", layer: 5, outcome: "fail", severity: "warn", detail: "Critical review: The eligible amount. Report, page 2." }] });
    stub([...ITEMS, doubted]);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Critical review 1" }));
    expect([...document.querySelectorAll(".chips button")][2].textContent).toBe("Critical review 1");
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0].textContent).toContain("Critical review: The eligible amount. Report, page 2.");
    fireEvent.click(rows()[0]);
    expect((await screen.findByRole("region", { name: "Critical review" })).textContent).toBe("Critical reviewThe eligible amount. Report, page 2.");
  });

  it("the rows stand under their company, a list field's object under its own name, with Value of, Reads and Year", async () => {
    const object = { ...value("b", []), payload: { ...value("b", []).payload, name: "Co a", field: { ...(value("b", []).payload.field as object), object_name: "Annual incentive" } } };
    stub([value("a", []), value("c", []), object]);
    mount();
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect([...document.querySelectorAll(".rv-group th")].map((g) => g.textContent)).toEqual(["Co a", "Co c", "Annual incentive\u2003Co a"]);
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Value of", "Reads", "Year"]);
    expect(rows()[0].textContent).toContain("Field a");
    expect(rows()[0].textContent).toContain("61.4 Mt");
    expect(rows()[0].textContent).toContain("FY25");
  });

  it("shows no counts while the items load", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => undefined)));
    mount();
    expect(await screen.findByText("Loading…")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Needs you" })).toBeTruthy();
    expect(screen.queryByText(/need a decision$/)).toBeNull();
  });

  it("a long list has a search over company and field, and the panel follows it (spec argus-project-screens, AC-91)", async () => {
    const many = Array.from({ length: 11 }, (_, i) => { const v = value(`m${i}`, ["low_confidence"]); return { ...v, payload: { ...v.payload, name: i === 3 ? "Nordex SE" : `Company ${i}` } }; });
    stub(many);
    mount();
    await waitFor(() => expect(rows()).toHaveLength(11));
    fireEvent.change(screen.getByRole("searchbox", { name: "Search companies and fields" }), { target: { value: "nordex" } });
    expect(rows()).toHaveLength(1);
    expect(rows()[0].getAttribute("aria-current")).toBe("true"); // the panel shows what the list shows
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    expect(screen.getByLabelText(/Corrected value/)).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "company 7" } });
    await ready();
    expect(screen.queryByLabelText(/Corrected value/)).toBeNull(); // a correction never moves on to another value
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "nobody" } });
    expect(screen.getByText("Nothing matches.")).toBeTruthy();
    expect(screen.queryByText("Nothing is waiting here.")).toBeNull();
  });

  it("the Change form keeps the stored unit while the value reads in millions (spec nine-medium-ux-findings AC-71)", async () => {
    const item = value("a", ["low_confidence"]);
    stub([{ ...item, currency: "USD", payload: { ...item.payload, field: { ...(item.payload.field as object), value: 30734, unit: "$ In millions", canonical_unit: "USD" } } }]);
    mount();
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0].textContent).toContain("30,734 USD m");
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    expect(document.querySelector("#rv-corrected-unit")?.textContent).toBe("$ In millions");
  });

  it("a run's review leads on to its results; the list of all open reviews has no such button", async () => {
    mount();
    expect((await screen.findByRole("link", { name: "Continue to results" })).getAttribute("href")).toBe("#/argus/run/R");
    cleanup();
    mount(null);
    await screen.findByRole("heading", { name: "Open reviews" });
    expect(screen.queryByRole("link", { name: "Continue to results" })).toBeNull();
  });

  it("an item I decided first waits for someone else: its row stays, the Needs you pill does not count it (F4-14)", async () => {
    const waiting = { ...value("w", ["low_confidence"]), state: "first_done" as const, decision: { mine: true } as ReviewItem["decision"] };
    stub([...ITEMS, waiting]);
    mount();
    expect(await screen.findByRole("button", { name: "Needs you 4" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "All 5" })).toBeTruthy();
    expect(rows()).toHaveLength(5);
  });

  it("the panel shows what the report said to the questions of a rule, each once", async () => { // spec rule-formulas, AC-67c
    const said = { question: "Is it firm?", answer: "no", quote: "We aim to exit coal.", page: 12, document: "Annual report 2025" };
    const check = (id: string) => ({ check_id: id, layer: 0, outcome: "fail", severity: "warn", detail: "", answers: [said] });
    stub(ITEMS, (i) => ({ ...context(i), value: { value: 61.4, citations: [], checks: [check("rule.r1"), check("rule.r2"), { ...check("rule.r3"), answers: undefined }] } }));
    mount();
    await ready();
    expect((await screen.findByRole("region", { name: "Questions to the report" })).textContent).toBe("Questions to the reportIs it firm? NoWe aim to exit coal.Annual report 2025, page 12");
  });

  it("an answer to a question of a rule opens the original it was read from", async () => {
    const said = { question: "Is it firm?", answer: "no", quote: "We aim to exit coal.", page: 12, document: "Annual report 2025", src: "/api/documents/acme/annual_report/ar.pdf/raw" };
    stub(ITEMS, (i) => ({ ...context(i), value: { value: 61.4, citations: [], checks: [{ check_id: "rule.r1", layer: 0, outcome: "fail", severity: "warn", detail: "", answers: [said] }] } }));
    mount();
    await ready();
    const region = within(await screen.findByRole("region", { name: "Questions to the report" }));
    expect(region.getByRole("button", { name: "Annual report 2025, page 12" }).getAttribute("aria-expanded")).toBe("true");
    expect(region.getByRole("button", { name: "Original" }).getAttribute("aria-pressed")).toBe("true");
    expect(region.queryByText(/We aim to exit coal/, { selector: "q" })).toBeNull();
  });

  it("a decided row says what was decided and that a second person confirms it", async () => {
    stub();
    mount();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    fireEvent.click(await screen.findByRole("button", { name: "All 4" }));
    expect(await screen.findByText("You rejected it, a second person confirms")).toBeTruthy();
    expect(screen.getByText("3 values need a decision")).toBeTruthy();
  });

  it("a refused override says why in plain words and keeps what was typed", async () => {
    stub();
    vi.spyOn(api, "decideItem").mockRejectedValueOnce(new Error("422: corrected number not in the cited text"));
    mount();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.change(await screen.findByLabelText("Corrected value"), { target: { value: "42" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/^(This number is not in|The marked text has no number)/);
    expect((screen.getByLabelText("Corrected value") as HTMLInputElement).value).toBe("42");
  });

  it("AC-73: a pill filters the table and is pressed", async () => {
    stub();
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Verifier disagrees 2" }));
    expect(screen.getByRole("button", { name: "Verifier disagrees 2" }).getAttribute("aria-pressed")).toBe("true");
    expect(rows()).toHaveLength(2);
  });

  it("AC-74: the first row is chosen on load and arrow keys move the choice", async () => {
    stub();
    mount();
    await ready();
    expect(within(chosen()).getByText("Field a")).toBeTruthy();
    fireEvent.keyDown(chosen(), { key: "ArrowDown" });
    expect(within(chosen()).getByText("Field b")).toBeTruthy();
    fireEvent.keyDown(chosen(), { key: "ArrowUp" });
    expect(within(chosen()).getByText("Field a")).toBeTruthy();
  });

  it("app-a1b-layout AC-35, AC-36: J and K move the choice like the arrows, E opens Change, a modal dialog blocks them", async () => {
    stub();
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "j" });
    expect(within(chosen()).getByText("Field b")).toBeTruthy();
    fireEvent.keyDown(chosen(), { key: "k" });
    expect(within(chosen()).getByText("Field a")).toBeTruthy();
    const dialog = document.body.appendChild(document.createElement("dialog"));
    dialog.setAttribute("open", "");
    fireEvent.keyDown(chosen(), { key: "j" });
    dialog.remove();
    expect(within(chosen()).getByText("Field a")).toBeTruthy();
    fireEvent.keyDown(chosen(), { key: "e" });
    expect(document.getElementById("rv-corrected-unit")?.textContent).toBe("Mt"); // the stored unit, not the one the table converts to
    expect(await screen.findByLabelText("Corrected value")).toBeTruthy();
  });

  it.each([["1,596", "Mt"], ["yes, by 2030", undefined]])("the correction of the stored text %s names the unit %s", async (stored, unit) => {
    const item = value("a", []);
    (item.payload.field as { value: unknown }).value = stored;
    stub([item]);
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "e" });
    expect(await screen.findByLabelText("Corrected value")).toBeTruthy();
    expect(document.getElementById("rv-corrected-unit")?.textContent).toBe(unit);
  });

  it("AC-80: without a run id the rows are the items of Argus runs", async () => {
    stub([value("a", []), value("t", [], "T", "theme"), value("x", [], "X", "transition_plan")]);
    mount(null);
    await waitFor(() => expect(rows()).toHaveLength(2));
  });

  it("S1-04: across runs each row is tagged with its run's name, not the first letters of its id", async () => {
    stub([value("a", [])]);
    mount(null);
    await waitFor(() => expect(document.querySelector(".rv-group th")?.textContent).toBe("Co a Climate v3"));
  });
});

describe("Review decisions", () => {
  it("AC-75: A approves with the confirmed reason code and the context etag", async () => {
    const sent = stub();
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "a" });
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toMatchObject({ decision: "approve", reason_code: "confirmed", context_etag: "etag-a" });
    await waitFor(() => expect(within(chosen()).getByText("Field b")).toBeTruthy()); // the next row is chosen
  });

  it("after a decision a line above the table says what was decided, with the field's name", async () => {
    stub();
    mount();
    await ready();
    expect(document.querySelector(".rv-last")).toBeNull();
    fireEvent.keyDown(chosen(), { key: "a" });
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("Approved: Co a, Field a, a second person confirms."));
  });

  it("AC-76: R rejects", async () => {
    const sent = stub();
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "r" });
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toMatchObject({ decision: "reject", reason_code: "other" });
  });

  it("AC-77 (now E, spec argus-assist-review AC-40) and AC-78: E opens Change; typing a letter in it decides nothing; confirm sends the correction with its citation", async () => {
    const sent = stub();
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "e" });
    const input = await screen.findByLabelText("Corrected value");
    fireEvent.keyDown(input, { key: "a" });
    fireEvent.change(input, { target: { value: "61.0" } });
    expect(sent).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toMatchObject({ decision: "correct", corrected_value: { value: "61.0" }, correction_citation: { doc_id: "d1", doc_type: "annual_report" } });
  });

  it("AC-79: the quoted passage sits in a marked element", async () => {
    stub();
    mount();
    const mark = await screen.findByText(/Scope 1 was 61.4 \(a\)/, { selector: "mark" });
    expect(mark.className).toBe("rv-mark");
    expect(screen.getByRole("region", { name: "Source" }).textContent).toContain("Before.");
  });
});

describe("Review: several values at once", () => {
  const tickOf = (field: string) => screen.getByRole("checkbox", { name: new RegExp(`Co ${field.slice(-1)}.*${field}`) }) as HTMLInputElement;
  const final = { state: "final", snapshot_id: "s", second_reasons: [] } as never;

  it("AC-18: ticked values are approved one after the other, each with its own etag, and leave the list", async () => {
    stub();
    const sent = vi.spyOn(api, "decideItem").mockResolvedValue(final);
    mount();
    await waitFor(() => expect(rows()).toHaveLength(4));
    expect(screen.queryByRole("button", { name: /^Approve \d+ selected$/ })).toBeNull();
    fireEvent.click(tickOf("Field a"));
    fireEvent.click(tickOf("Field c"));
    fireEvent.click(screen.getByRole("button", { name: "Approve 2 selected" }));
    await waitFor(() => expect(rows()).toHaveLength(2));
    expect(sent.mock.calls.map(([, key, body]) => [key, body.decision, body.reason_code, body.context_etag])).toEqual([["a", "approve", "confirmed", "etag-a"], ["c", "approve", "confirmed", "etag-c"]]);
    expect(screen.getByText("2 values need a decision")).toBeTruthy();
    expect(document.querySelector(".rv-last")?.textContent).toBe("Approved 2 values.");
    expect(screen.queryByRole("button", { name: /^Approve \d+ selected$/ })).toBeNull();
  });

  it("the first line reads singular for one value", async () => {
    stub([value("a", [])]);
    mount();
    expect(await screen.findByText("1 value needs a decision")).toBeTruthy();
  });

  it("AC-19: a value the server refuses stays ticked and says how many failed and why; the others leave", async () => {
    stub();
    const real = api.decideItem.bind(api);
    vi.spyOn(api, "decideItem").mockImplementation((run, key, body) => (key === "b" ? Promise.reject(new Error("409: second review must be a different person")) : real(run, key, body)));
    mount();
    await waitFor(() => expect(rows()).toHaveLength(4));
    fireEvent.click(tickOf("Field a"));
    fireEvent.click(tickOf("Field b"));
    fireEvent.click(screen.getByRole("button", { name: "Approve 2 selected" }));
    expect((await screen.findByRole("alert")).textContent).toBe("1 of 2 could not be approved: second review must be a different person");
    expect(tickOf("Field b").checked).toBe(true);
    expect(screen.getByRole("button", { name: "Approve 1 selected" })).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: /Field a/ })).toBeNull(); // approved: no longer offered, says it waits for a second person
  });

  it("says which value it is on, and a value that changed since the list was loaded is not approved unseen", async () => {
    const changed = (i: ReviewItem) => ({ ...context(i), item: i.item_key === "b" ? { ...i, payload: { ...i.payload, field: { ...(i.payload.field as object), value: 99 } } } : i }) as unknown as ItemContext;
    stub(ITEMS, changed);
    let release: (v: never) => void = () => undefined;
    const sent = vi.spyOn(api, "decideItem").mockImplementationOnce(() => new Promise((resolve) => { release = resolve as never; })).mockResolvedValue(final);
    mount();
    await waitFor(() => expect(rows()).toHaveLength(4));
    fireEvent.click(tickOf("Field a"));
    fireEvent.click(tickOf("Field b"));
    fireEvent.click(screen.getByRole("button", { name: "Approve 2 selected" }));
    const working = await screen.findByRole("button", { name: "Approving 1 of 2" });
    expect((working as HTMLButtonElement).disabled).toBe(true);
    release(final);
    expect((await screen.findByRole("alert")).textContent).toBe("1 of 2 could not be approved: The value changed after the list was loaded. Open it and decide it there.");
    expect(sent).toHaveBeenCalledTimes(1); // the changed value was never sent
    expect(tickOf("Field b").checked).toBe(true);
  });

  it("the keys still move the choice while a checkbox has the focus", async () => {
    stub();
    mount();
    await waitFor(() => expect(rows()).toHaveLength(4));
    fireEvent.click(tickOf("Field c"));
    tickOf("Field c").focus();
    fireEvent.keyDown(tickOf("Field c"), { key: "j" });
    await waitFor(() => expect(within(chosen()).getByText("Field b")).toBeTruthy());
  });

  it("A from the checkbox of a row that is not the open one decides nothing", async () => {
    stub();
    const sent = vi.spyOn(api, "decideItem").mockResolvedValue(final);
    mount();
    await ready();
    fireEvent.click(tickOf("Field c"));
    fireEvent.keyDown(tickOf("Field c"), { key: "a" });
    await new Promise((r) => setTimeout(r, 50));
    expect(sent).not.toHaveBeenCalled();
    fireEvent.keyDown(tickOf("Field a"), { key: "a" }); // the open row's own checkbox
    await waitFor(() => expect(sent).toHaveBeenCalledTimes(1));
  });

  it("AC-59: with sign-in my first approval waits for a second reviewer and the row has no checkbox; only values offer one", async () => {
    const mine = (key: string) => ({ ...value(key, []), state: "first_done", decision: { mine: true } }) as unknown as ReviewItem;
    stub([mine("a"), value("b", []), { ...value("c", []), kind: "conflict" } as ReviewItem]);
    mount();
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(rows().map((r) => r.querySelector("input[type=checkbox]") !== null)).toEqual([true, false, false]); // the waiting row goes last, the conflict keeps its own controls
    expect(rows().find((r) => r.textContent!.includes("Field a"))!.textContent).toContain("Waiting for a second reviewer");
  });

  it("one person's several approvals never reach the server twice for a value that waits for a second person", async () => {
    stub();
    const sent = vi.spyOn(api, "decideItem").mockResolvedValue({ state: "first_done", snapshot_id: "s", second_reasons: ["sampled"] } as never);
    mount();
    await waitFor(() => expect(rows()).toHaveLength(4));
    fireEvent.click(tickOf("Field a"));
    fireEvent.click(screen.getByRole("button", { name: "Approve 1 selected" }));
    await waitFor(() => expect(sent).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("Approved: Co a, Field a, a second person confirms."));
    expect(screen.queryByRole("checkbox", { name: /Field a/ })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "All 4" }));
    expect(rows().find((r) => r.textContent!.includes("Field a"))!.textContent).toContain("You approved it, a second person confirms");
  });
});

describe("Review: Undo (spec six-severe-ux-findings, slice 5)", () => {
  const tickOf = (field: string) => screen.getByRole("checkbox", { name: new RegExp(`Co ${field.slice(-1)}.*${field}`) }) as HTMLInputElement;
  const AT = (key: string) => `2026-12-31T10:00:0${key.charCodeAt(0) - 96}Z`;
  const decided = (key: string) => ({ state: "final", snapshot_id: "s", second_reasons: [], decided_at: AT(key) }) as never;

  /** What the server was asked to take back, with an answer per key: 204, or a refusal. */
  function reopens(refuse: Record<string, string> = {}) {
    const sent: { task: string; key: string; at: string }[] = [];
    const inner = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (!url.includes("/api/inbox/reopen")) return inner(input, init);
      const body = JSON.parse(String(init?.body ?? (input instanceof Request ? await input.clone().text() : "{}")));
      sent.push(body);
      return refuse[body.key] ? new Response(JSON.stringify({ detail: refuse[body.key] }), { status: 409, headers: { "Content-Type": "application/json" } }) : new Response(null, { status: 204 });
    }));
    return sent;
  }

  it("AC-44: one value approved says so, Undo takes it back with the time of its decision, and it is open again, first", async () => {
    stub();
    vi.spyOn(api, "decideItem").mockImplementation((_run, key) => Promise.resolve(decided(key)));
    const sent = reopens();
    mount();
    await ready();
    expect(document.querySelector(".rv-last")).toBeNull();
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
    fireEvent.keyDown(chosen(), { key: "a" });
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("Approved: Co a, Field a."));
    expect(screen.getByText("3 values need a decision")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("1 value is open again."));
    expect(sent).toEqual([{ task: "values:R", key: "a", at: AT("a") }]);
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
    expect(screen.getByText("4 values need a decision")).toBeTruthy();
    expect(rows().map((r) => r.querySelector(".rv-company")?.textContent)).toEqual(["Field a", "Field b", "Field c", "Field d"]);
    expect(chosen().textContent).toContain("Field a");
  });

  it("AC-45: several approved at once are taken back one after the other, and none of them is ticked", async () => {
    stub();
    vi.spyOn(api, "decideItem").mockImplementation((_run, key) => Promise.resolve(decided(key)));
    const sent = reopens();
    mount();
    await waitFor(() => expect(rows()).toHaveLength(4));
    for (const f of ["Field a", "Field b", "Field c"]) fireEvent.click(tickOf(f));
    fireEvent.click(screen.getByRole("button", { name: "Approve 3 selected" }));
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("Approved 3 values."));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("3 values are open again."));
    expect(sent.map((r) => r.key)).toEqual(["a", "b", "c"]);
    expect(rows()).toHaveLength(4);
    expect(rows().every((r) => !(r.querySelector("input[type=checkbox]") as HTMLInputElement | null)?.checked)).toBe(true);
  });

  it("AC-47: a value the server will not reopen stays decided, and the line names why, without Undo", async () => {
    stub();
    vi.spyOn(api, "decideItem").mockImplementation((_run, key) => Promise.resolve(decided(key)));
    reopens({ b: "Only the person who decided this can open it again" });
    mount();
    await waitFor(() => expect(rows()).toHaveLength(4));
    for (const f of ["Field a", "Field b", "Field c"]) fireEvent.click(tickOf(f));
    fireEvent.click(screen.getByRole("button", { name: "Approve 3 selected" }));
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("Approved 3 values."));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("1 of 3 could not be taken back: Only the person who decided this can open it again."));
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
    expect(rows()).toHaveLength(3); // a and c are open again, b stays decided
  });

  it("AC-46: one value approved, the next rejected: Undo takes back only the last decision", async () => {
    stub();
    vi.spyOn(api, "decideItem").mockImplementation((_run, key) => Promise.resolve(decided(key)));
    const sent = reopens();
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "a" });
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("Approved: Co a, Field a."));
    await ready();
    fireEvent.keyDown(chosen(), { key: "r" });
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("Rejected: Co b, Field b."));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("1 value is open again."));
    expect(sent).toEqual([{ task: "values:R", key: "b", at: AT("b") }]);
    expect(rows().map((r) => r.querySelector(".rv-company")?.textContent)).toEqual(["Field b", "Field c", "Field d"]); // a stays decided
  });

  it("AC-51: an item that is no value of an Argus run writes the line without Undo", async () => {
    const conflict = { ...value("c", []), kind: "conflict" } as ReviewItem;
    stub([conflict], (i) => ({ ...(context(i) as object), decisions: [], blind: false }));
    mount();
    await waitFor(() => expect(rows()).toHaveLength(1));
    await waitFor(() => expect(document.querySelector(".ctx-head button[data-decision=approve]")).toBeTruthy());
    fireEvent.click(document.querySelector(".ctx-head button[data-decision=approve]")!);
    fireEvent.click(await screen.findByRole("button", { name: /^(Confirm|Submit|Save|Approve)$/ }));
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("Approved: Co c, Data-point extraction\u2003Conflict."));
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("AC-48: a value that needs a second person says so, and is open again after Undo", async () => {
    stub();
    vi.spyOn(api, "decideItem").mockResolvedValue({ state: "first_done", snapshot_id: "s", second_reasons: ["sample"], decided_at: AT("a") } as never);
    reopens();
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "a" });
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("Approved: Co a, Field a, a second person confirms."));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("1 value is open again."));
    expect(screen.getByText("4 values need a decision")).toBeTruthy();
  });

  it("AC-70: while Undo runs nothing can be pressed; afterwards the value is open with its first value", async () => {
    stub();
    vi.spyOn(api, "decideItem").mockResolvedValue(decided("a"));
    let answer: () => void = () => undefined;
    const inner = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (!url.includes("/api/inbox/reopen")) return inner(input, init);
      await new Promise<void>((resolve) => { answer = resolve; });
      return new Response(null, { status: 204 });
    }));
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "e" });
    fireEvent.change(await screen.findByLabelText("Corrected value"), { target: { value: "61.0" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("Changed: Co a, Field a."));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect((screen.getByRole("button", { name: "Undo" }) as HTMLButtonElement).disabled).toBe(true));
    for (const name of ["Approve", "Change", "Reject"]) expect((screen.getByRole("button", { name }) as HTMLButtonElement).disabled).toBe(true);
    answer();
    await waitFor(() => expect(document.querySelector(".rv-last")?.textContent).toBe("1 value is open again."));
    await ready();
    expect(screen.queryByLabelText("Corrected value")).toBeNull(); // the value is open with its first value, not with the correction
    expect(chosen().textContent).toContain("Field a");
  });
});

describe("Review: the last value of a project", () => {
  it("AC-49: the line with Undo stands above the page that says the review is done", async () => {
    const one = [value("a", [])];
    stub(one);
    const inner = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/api/runs")) return json({ runs: [{ ...run, params: { project_id: "esg" } }] });
      if (url.includes("/decisions") && url.includes("/projects/")) return json({ approved: 1, overridden: 0, rejected: 0 });
      return inner(input, init);
    }));
    vi.spyOn(api, "decideItem").mockResolvedValue({ state: "final", snapshot_id: "s", second_reasons: [], decided_at: "2026-12-31T10:00:00Z" } as never);
    const project = { project_id: "esg" } as never;
    render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusReview runId={null} itemKey={null} project={project} /></PanelHost></QueryClientProvider>);
    await ready();
    fireEvent.keyDown(chosen(), { key: "a" });
    expect(await screen.findByText("Nothing left to review")).toBeTruthy();
    expect(document.querySelector(".rv-last")?.textContent).toBe("Approved: Co a, Field a.");
    expect(screen.getByRole("button", { name: "Undo" })).toBeTruthy();
  });
});

describe("Review: open the full document", () => {
  it("a quote from a table opens on the page of the document; its text has no table bars and marks the whole number", async () => {
    const quote = "| Capex 2025 | 1,561.4 | 61.4 |";
    stub(ITEMS, (i) => { const c = context(i); return { ...c, evidence: [{ ...c.evidence![0], quote, page_text: quote, company_id: "c", source_filename: "r.pdf" }] }; });
    mount();
    const pane = await screen.findByRole("button", { name: "Passage" });
    expect(pane.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(pane);
    const mark = document.querySelector("mark.rv-mark")!;
    expect(mark.textContent).toBe("Capex 2025   1,561.4   61.4");
    expect(mark.querySelector(".rv-mark-value")?.previousSibling?.textContent).toBe("Capex 2025   1,561.4   ");
  });

  it("opens on the original page, first on the one the critical review cites; the text says it is not the original", async () => {
    stub(ITEMS, (i) => { const c = context(i); const e = { ...c.evidence![0], company_id: "c", source_filename: "r.pdf" }; return { ...c, evidence: [e, { ...e, page: 2, quote: "Eligible portfolio", char_start: 5, doubt: true }] }; });
    mount();
    expect(await screen.findAllByRole("img", { name: "Page 2" })).toBeTruthy(); // the page and its small picture
    const passages = [...document.querySelectorAll(".rv-passages li")].map((l) => l.textContent);
    expect(passages[0]).toContain("Critical review: Eligible portfolio");
    expect(passages[1]).not.toContain("Critical review");
    expect(screen.queryByText("This is the text ARP read, not the original page.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Passage" }));
    expect(screen.getByText("This is the text ARP read, not the original page.")).toBeTruthy();
  });

  it.each([["900", "allocated 900 million"], ["61.0", "Scope 1 was 61.0"]])("a change to %s cites the passage that holds the number", async (typed, quote) => {
    const sent = stub(ITEMS, (i) => { const c = context(i); const e = c.evidence![0]; return { ...c, evidence: [{ ...e, quote: "Scope 1 was 61.0" }, { ...e, quote: "allocated 900 million", char_start: 5, doubt: true }] }; });
    mount();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.change(await screen.findByLabelText("Corrected value"), { target: { value: typed } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(sent[0]).toMatchObject({ decision: "correct", correction_citation: { quote } }));
  });

  it("a document whose pages cannot be shown falls back to the quote", async () => {
    const quote = "| Capex 2025 | 61.4 |";
    stub(ITEMS, (i) => { const c = context(i); return { ...c, evidence: [{ ...c.evidence![0], quote, page_text: quote, company_id: "c", source_filename: "r.pdf" }] }; });
    const answer = vi.mocked(fetch).getMockImplementation()!;
    vi.mocked(fetch).mockImplementation(async (input, init) => (String(input instanceof Request ? input.url : input).includes("/pages/") || String(input instanceof Request ? input.url : input).includes("r.pdf") ? new Response("{}", { status: 404 }) : answer(input, init)));
    mount();
    await waitFor(() => expect(document.querySelector("mark.rv-mark")?.textContent).toBe("Capex 2025   61.4"));
    expect(screen.getByRole("button", { name: "Passage" }).getAttribute("aria-pressed")).toBe("true");
    const page = screen.getByRole("region", { name: "Page of the report" }); // ten-small-ux-findings AC-58, AC-79: it takes the focus and has a name
    expect(page.getAttribute("tabindex")).toBe("0");
    expect(page.classList.contains("rv-page")).toBe(true);
  });

  it("AC-27b: an item with a cited document and a flow of its run links to the item's source page", async () => {
    stub(ITEMS, context, [{ flow_id: "fl1", run_id: "R" }]);
    mount();
    const link = await screen.findByRole("link", { name: "Open full document" });
    expect(link.getAttribute("href")).toBe("#/argus/fl1/5/a/source/R");
  });

  it("AC-27b: no flow of the run, no link", async () => {
    stub(ITEMS, context, [{ flow_id: "fl9", run_id: "other" }]);
    mount();
    await screen.findByRole("region", { name: "Source" });
    await new Promise((r) => setTimeout(r, 30));
    expect(screen.queryByRole("link", { name: "Open full document" })).toBeNull();
  });
});

describe("Review of a value that is not in the open list (spec calculation-workbench, AC-19c)", () => {
  const mountAt = (itemKey: string) => render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusReview runId="R" itemKey={itemKey} /></PanelHost></QueryClientProvider>);
  const accepted = value("z", []); // ARP accepted it by itself: it is no open item

  it("opens the value of the link, loaded by its key, and no row of the list is chosen in its place", async () => {
    stub(ITEMS, context, [], [accepted]);
    mountAt("z");
    expect(await screen.findByText(/Scope 1 was 61.4 \(z\)/, { selector: "mark" })).toBeTruthy();
    expect(rows()).toHaveLength(4);
    expect(rows().some((r) => r.getAttribute("aria-current") === "true")).toBe(false);
    expect(screen.queryByText(/Scope 1 was 61.4 \(a\)/, { selector: "mark" })).toBeNull();
  });

  it("a key that exists nowhere says so and opens no other value", async () => {
    stub(ITEMS, context, [], []);
    mountAt("nope");
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "This value was not found.");
    expect(rows().some((r) => r.getAttribute("aria-current") === "true")).toBe(false);
    expect(screen.queryByText(/Scope 1 was 61.4/)).toBeNull();
  });

  it("a value of the list still opens as before", async () => {
    stub();
    mountAt("c");
    expect(await screen.findByText(/Scope 1 was 61.4 \(c\)/, { selector: "mark" })).toBeTruthy();
    expect(chosen().textContent).toContain("Field c");
  });
});

describe("Review with a thin context answer", () => {
  it("keeps the table when the answer has no evidence, no value and no field definition", async () => {
    stub(ITEMS, (item) => ({ item, etag: "e" }));
    mount();
    await waitFor(() => expect(rows()).toHaveLength(4));
    await waitFor(() => expect(screen.getByRole("region", { name: "Source" })).toBeTruthy());
    expect(rows()).toHaveLength(4);
  });
});

describe("Review rows", () => {
  it("a row reads company, field, period, value, confidence, verifier and the first reason", () => {
    expect(reviewRow(value("a", ["verifier_disagrees", "low_confidence"]))).toMatchObject({ company: "Co a", field: "Field a", period: "FY25", value: "61.4 Mt", confidence: "0.71", verifier: "disagrees", reason: "The verifier disagrees with the extracted value" });
  });

  it("an amount reads in millions with the currency the server found (spec nine-medium-ux-findings AC-67, AC-68, AC-69)", () => {
    const amount = (currency: string | null): ReviewItem => {
      const item = value("a", []);
      return { ...item, currency, payload: { ...item.payload, field: { ...(item.payload.field as object), value: 30734, unit: "$ In millions" } } };
    };
    expect(reviewRow(amount("USD")).value).toBe("30,734 USD m");
    expect(reviewRow(amount("$")).value).toBe("30,734 $ m");
    expect(reviewRow(amount(null)).value).toBe("30,734 $ In millions");
  });

  it("passages take chunk and score from the value's citation on the same page", () => {
    expect(passageLines(context(value("a", [])))[0]).toMatchObject({ page: 73, chunk: "412", score: 0.92 });
  });
});

describe("a quote from a table", () => {
  it("finds the number as the report writes it, English or German, and nothing that is not there", () => {
    expect(numberInQuote("| 2025 | 1,926.1 |", 1926.1)?.text).toBe("1,926.1");
    expect(numberInQuote("| 2025 | 1.926,1 |", 1926.1)?.text).toBe("1.926,1");
    expect(numberInQuote("| (264.5) |", -264.5)?.text).toBe("264.5");
    expect(numberInQuote("| 2025 | 7 |", 25)).toBeNull();
    expect(numberInQuote("no number", null)).toBeNull();
  });

  it.each([["| Scope 2 emissions | 2 |", 2, 22], ["| CO2 intensity | 2.0 |", 2, 18], ["| Capex 2025 | 2,025 |", 2025, 15], ["Scope 2 emissions   2", 2, 20]])("in %s it is the cell, not the name", (quote, value, at) => {
    expect(numberInQuote(quote, value)?.at).toBe(at);
  });

  it("marks nothing for a number that is part of a word", () => {
    expect(numberInQuote("| Note.5 | 7 |", 5)).toBeNull();
  });

  it("reads without bars and without the ruled line", () => {
    expect(plainTable("| Row | 1 |\n| --- | ---: |\n| Total | 2 |")).toBe("Row   1\nTotal   2");
    expect(plainTable("Plain text - with a dash")).toBe("Plain text - with a dash");
  });
});

describe("A run that does not exist (six-severe-ux-findings AC-16, AC-17)", () => {
  it("says so, with no counts or table, and leads to the run history", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x").pathname;
      if (path === "/api/review/items") return new Response(JSON.stringify({ detail: "Run not found" }), { status: 404, headers: { "Content-Type": "application/json" } });
      if (path === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
      return json({});
    }));
    mount("extraction_unknown");
    expect(await screen.findByText("This run does not exist. It may have been deleted.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open Run history" }).getAttribute("href")).toBe("#/argus/runs");
    expect(screen.queryByText(/need a decision/)).toBeNull();
    expect(screen.queryByRole("group", { name: "Open items" })).toBeNull();
  });
});

describe("the search in the address (nine-medium-ux-findings, slice 2)", () => {
  it("AC-16: an address with q fills the field and the list shows only the rows that match", async () => {
    const many = Array.from({ length: 12 }, (_, i) => value(`k${i}`, ["verifier_disagrees"]));
    stub(many);
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={["/argus/review/R?q=k7"]}><PanelHost><ArgusReview runId="R" itemKey={null} /></PanelHost></MemoryRouter></QueryClientProvider>);
    const field = await screen.findByRole("searchbox", { name: "Search companies and fields" });
    expect((field as HTMLInputElement).value).toBe("k7");
    await waitFor(() => expect(rows()).toHaveLength(1));
  });
});

describe("Review: a decision without an answer (spec recheck-findings, slice 1)", () => {
  const approve = () => screen.getByRole("button", { name: "Approve" });
  const decided = async () => json({ state: "first_done", snapshot_id: "s", second_reasons: [] });
  const last = () => document.querySelector(".rv-last")?.textContent;
  const ticks = () => screen.getAllByRole<HTMLInputElement>("checkbox").filter((c) => c.checked).map((c) => /Field \w/.exec(c.getAttribute("aria-label")!)![0]);
  /** Ticks three values and presses the button that approves them; `answer` answers each decision by the letter of its value. */
  async function approveThree(answer: (key: string) => Promise<Response>) {
    stub();
    mount();
    await waitFor(() => expect(rows()).toHaveLength(4));
    for (const field of ["Field a", "Field b", "Field c"]) fireEvent.click(screen.getByRole("checkbox", { name: new RegExp(field) }));
    const sent = answerWrites(/decision$/, (path) => answer(path.split("/").at(-2)!));
    stopClock();
    fireEvent.click(screen.getByRole("button", { name: "Approve 3 selected" }));
    return () => sent.map((path) => path.split("/").at(-2));
  }
  afterEach(() => { vi.useRealTimers(); });

  it("AC-1, AC-2: says so after 30 s and not before", async () => {
    stub();
    mount();
    await ready();
    answerWrites(/decision$/, never);
    stopClock();
    fireEvent.click(approve());
    await seconds(29);
    expect([approve().getAttribute("aria-busy"), alerts()]).toEqual(["true", []]);
    await seconds(1);
    expect(alerts()).toEqual([NO_ANSWER_YET]);
    expect((approve() as HTMLButtonElement).disabled).toBe(false);
  });

  it("AC-3, AC-4: an answer that comes late changes nothing; the next press is answered as any press", async () => {
    stub();
    mount();
    await ready();
    let answer: (r: Response) => void = () => undefined;
    const sent = answerWrites(/decision$/, () => (sent.length === 1 ? new Promise((done) => { answer = done; }) : decided()));
    await pressUnanswered(approve);
    await act(async () => { answer(await decided()); });
    expect(alerts()).toEqual([NO_ANSWER_YET]);
    expect(rows()).toHaveLength(4);
    fireEvent.click(approve());
    await waitFor(() => expect(last()).toBe("Approved: Co a, Field a, a second person confirms."));
    expect(alerts()).toEqual([]);
    expect(sent).toHaveLength(2);
  });

  it("AC-11: shows ARP's own text of a refusal as before", async () => {
    stub();
    mount();
    await ready();
    answerWrites(/decision$/, async () => new Response(JSON.stringify({ detail: "Somebody else decided." }), { status: 409, headers: { "Content-Type": "application/json" } }));
    fireEvent.click(approve());
    expect((await screen.findByRole("alert")).textContent).toBe("Somebody else decided.");
  });

  it("AC-14: stops at the value without an answer; it and those after it stay ticked", async () => {
    const sent = await approveThree((key) => (key === "a" ? decided() : never()));
    await seconds(0);
    await seconds(30);
    expect(sent()).toEqual(["a", "b"]);
    expect(alerts()).toEqual([NO_ANSWER_YET]);
    expect(ticks()).toEqual(["Field b", "Field c"]);
    expect(screen.queryByRole("checkbox", { name: /Field a/ })).toBeNull(); // approved
  });

  it("AC-45: the 30 seconds count anew for each value", async () => {
    const sent = await approveThree(() => new Promise((done) => { setTimeout(() => void decided().then(done), 15_000); }));
    for (let i = 0; i < 3; i++) { await seconds(0); await seconds(15); }
    await seconds(0);
    expect(sent()).toEqual(["a", "b", "c"]);
    expect(alerts()).toEqual([]);
    expect(last()).toMatch(/^Approved 3 values/);
  });

  it("AC-46: a refusal does not stop the others", async () => {
    const sent = await approveThree((key) => (key === "b" ? Promise.resolve(new Response(JSON.stringify({ detail: "Somebody else decided." }), { status: 409, headers: { "Content-Type": "application/json" } })) : decided()));
    vi.useRealTimers();
    expect((await screen.findByRole("alert")).textContent).toBe("1 of 3 could not be approved: Somebody else decided.");
    expect(sent()).toEqual(["a", "b", "c"]);
    expect(ticks()).toEqual(["Field b"]);
  });

  it("AC-47: Undo stops at the value without an answer and can be pressed again for the rest", async () => {
    await approveThree(async (key) => json({ state: "final", snapshot_id: "s", second_reasons: [], decided_at: `2026-12-31T10:00:00Z/${key}` }));
    vi.useRealTimers();
    await waitFor(() => expect(last()).toBe("Approved 3 values."));
    const sent = answerWrites(/reopen$/, () => (sent.length === 1 ? Promise.resolve(new Response(null, { status: 204 })) : never()));
    stopClock();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await seconds(0);
    await seconds(30);
    expect(sent).toHaveLength(2);
    expect(document.body.textContent).toContain("2 of 3 could not be taken back: ARP did not answer.");
    expect(screen.getByRole("button", { name: "Undo" })).toBeTruthy();
    for (const name of ["Approve", "Change", "Reject"]) expect((screen.getByRole("button", { name }) as HTMLButtonElement).disabled).toBe(false);
  });
});
