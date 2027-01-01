// Argus View, the run page, Run History and the list panes (spec research-workbench, slice 5: AC-36 to AC-39, AC-41, AC-42, AC-44).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ArgusRunPage } from "../src/pages/ArgusRunPage";
import { ArgusView } from "../src/pages/ArgusView";
import { RunHistory } from "../src/pages/RunHistory";
import { extractionPages } from "../src/components/workbench/flowSteps";
import { listedRuns } from "../src/lib/runTrace";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelHost } from "./PanelHost";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const run = (id: string, over: Record<string, unknown> = {}) => ({ run_id: id, run_type: "extraction", status: "completed", created_at: `2026-12-1${id.length}T10:00:00Z`, updated_at: "2026-12-14T10:05:00Z",
  params: { schema_name: "S" }, company_count: 3, completed_count: 3, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, cache_read_tokens: 0, estimated_cost_usd: 0, ...over });
const field = (id: string, value: number | null) => ({ field_id: id, field_name: `Field ${id}`, value, citations: value === null ? [] : [{ doc_id: "d", page: 4, quote: "q" }], confidence: 0.9, grounded: true, conflicting_sources: false });
const record = (id: string, values: (number | null)[]) => ({ company_id: id, name: `Company ${id}`, schema_id: "s", run_id: "rA", fields: values.map((v, i) => field(`f${i}`, v)), overall_confidence: 0.9, needs_review: id === "c1", generated_at: "" });

const posts: string[] = [];
function stub(runs: unknown[], extra: Record<string, unknown> = {}) {
  posts.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (init?.method === "POST") posts.push(`POST ${url.pathname}`);
    const key = `${init?.method ?? "GET"} ${url.pathname}`;
    if (key in extra) return json(extra[key]);
    if (url.pathname === "/api/runs") return json({ runs });
    if (url.pathname === "/api/argus/flows") return json({ flows: [] });
    if (/^\/api\/runs\/[^/]+\/progress$/.test(url.pathname)) return json({ companies: [] });
    if (/^\/api\/runs\/[^/]+\/calls$/.test(url.pathname)) return json([]);
    return json({});
  }));
}
const mount = (ui: React.ReactElement) => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost>{ui}</PanelHost></MemoryRouter></QueryClientProvider>);
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.location.hash = ""; });

describe("Argus View (AC-36, AC-37, AC-38)", () => {
  const runs = [run("rA", { status: "running", completed_count: 1 }), run("rB", { params: { schema_name: "Board facts" } }), run("rCC", { status: "failed", failed_count: 1 })];

  it("AC-36: one Start extraction, and the running run is open in the panel's Run tab", async () => {
    stub(runs);
    mount(<ArgusView search="" />);
    await screen.findByRole("tabpanel", { name: "Run" });
    expect(screen.getAllByRole("link", { name: "Start extraction" })).toHaveLength(1);
    expect(within(screen.getByRole("tabpanel", { name: "Run" })).getAllByText("rA").length).toBeGreaterThan(0);
    expect(screen.getAllByRole("row")).toHaveLength(4); // head + 3 runs
    expect(screen.getAllByRole("progressbar").map((b) => [b.getAttribute("aria-valuenow"), b.closest("td")?.textContent])[0]).toEqual(["33", "1/3"]);
  });

  it("a run without companies shows a dash and no bar", async () => {
    stub([run("rA", { company_count: 0, completed_count: 0 })]);
    mount(<ArgusView search="" />);
    expect(await screen.findByRole("cell", { name: "—" })).toBeTruthy();
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  it("AC-37: a run chosen with ?run= shows in the Run tab with its steps", async () => {
    stub(runs);
    mount(<ArgusView search="?run=rB" />);
    const tab = await screen.findByRole("tabpanel", { name: "Run" });
    expect(within(tab).getAllByText("rB").length).toBeGreaterThan(0);
    expect(tab.querySelector("ol.dot-stepper")).toBeTruthy();
    expect(screen.getByRole("row", { name: /Board facts/ }).getAttribute("aria-selected")).toBe("true");
  });

  it("lists a draft with a company and leads back to it; an empty one stays out", async () => {
    const draft = (id: string, names: string[], run_id: string | null = null) => ({ flow_id: id, run_id, created_at: "2026-12-14T10:00:00Z", companies: names.map((name) => ({ company_id: name, name })) });
    stub(runs, { "GET /api/argus/flows": { flows: [draft("d1", ["RWE AG", "SAP SE"]), draft("empty", []), draft("done", ["BASF SE"], "rA")] } });
    mount(<ArgusView search="" />);
    fireEvent.click(await screen.findByRole("button", { name: "Drafts 1" }));
    const counts = screen.getAllByRole("button", { name: / \d+$/ }).map((b) => Number(/ (\d+)$/.exec(b.textContent ?? "")![1]));
    expect(counts[0]).toBe(runs.length + 1); // All lists the drafts, so it counts them
    expect(screen.getAllByRole("row")).toHaveLength(2); // head + the draft
    expect(screen.getByRole("link", { name: /Continue RWE AG/ }).getAttribute("href")).toBe("#/argus/d1/1");
    fireEvent.click(screen.getByRole("row", { name: /RWE AG/ }));
    expect(window.location.hash).toBe("#/argus/d1/1");
  });

  it("a click on a row picks the run through the address", async () => {
    stub(runs);
    mount(<ArgusView search="" />);
    fireEvent.click(await screen.findByRole("row", { name: /Board facts/ }));
    expect(window.location.hash).toBe("#/argus?run=rB");
  });

  it("AC-38: Retry on a failed run posts one resume", async () => {
    stub(runs);
    mount(<ArgusView search="?run=rCC" />);
    const tab = await screen.findByRole("tabpanel", { name: "Run" });
    fireEvent.click(await within(tab).findByRole("button", { name: "Retry" }));
    await waitFor(() => expect(posts).toEqual(["POST /api/runs/rCC/resume"]));
  });

  it("Retry is offered only where the backend can resume the run; Skip always", async () => {
    stub([run("rT", { run_type: "transition_barrier_derivation", status: "failed" })]);
    mount(<ArgusView search="?run=rT" />);
    const tab = await screen.findByRole("tabpanel", { name: "Run" });
    expect(await within(tab).findByRole("button", { name: "Skip" })).toBeTruthy();
    expect(within(tab).queryByRole("button", { name: "Retry" })).toBeNull();
  });

  it("a stopped run that can resume offers Resume", async () => {
    stub([run("rS", { status: "cancelled" })]);
    mount(<ArgusView search="?run=rS" />);
    const tab = await screen.findByRole("tabpanel", { name: "Run" });
    fireEvent.click(await within(tab).findByRole("button", { name: "Resume" }));
    await waitFor(() => expect(posts).toEqual(["POST /api/runs/rS/resume"]));
  });

  it("the panel stays closed until a run is picked, then opens (Steffen 2026-12-15)", async () => {
    stub(runs);
    const show = vi.fn();
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost show={show}><ArgusView search="" /></PanelHost></MemoryRouter></QueryClientProvider>);
    await waitFor(() => expect(screen.getAllByRole("row").length).toBeGreaterThan(1));
    expect(show).not.toHaveBeenCalled();
    fireEvent.click(screen.getAllByRole("row").at(-1)!);
    expect(show).toHaveBeenCalledTimes(1);
  });

  it("Skip dismisses the box of a failed run", async () => {
    stub(runs);
    mount(<ArgusView search="?run=rCC" />);
    const tab = await screen.findByRole("tabpanel", { name: "Run" });
    fireEvent.click(await within(tab).findByRole("button", { name: "Skip" }));
    expect(tab.querySelector('[data-box="decision"]')).toBeNull();
    expect(posts).toEqual([]);
  });
});

describe("the run page (AC-41, AC-42)", () => {
  const results = { total: 3, results: [record("c1", [1, 2, 3, null]), record("c2", [1, 2, null, null]), record("c3", [1, null, null, null])] };

  it("many fields get a search that leaves only the matching columns", async () => {
    const wide = { total: 1, results: [record("c1", Array.from({ length: 12 }, (_, i) => i))] };
    stub([run("rA", { status: "completed" })], { "GET /api/extraction/runs/rA/results": wide });
    mount(<ArgusRunPage runId="rA" />);
    expect(await screen.findByText("12 fields, scroll sideways")).toBeTruthy();
    const name = within(screen.getByRole("table")).getAllByRole("columnheader")[12].textContent!;
    fireEvent.change(screen.getByRole("searchbox", { name: "Find a field" }), { target: { value: name } });
    expect(within(screen.getByRole("table")).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Company", name]);
    expect(screen.getByText("1 of 12 fields")).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox", { name: "Find a field" }), { target: { value: "zzz" } });
    expect(screen.getByText("No field matches.")).toBeTruthy();
  });

  it("AC-41: counts the values found, one row per company, one column per field, no cell fill", async () => {
    stub([run("rA", { status: "running" })], { "GET /api/extraction/runs/rA/results": results });
    mount(<ArgusRunPage runId="rA" />);
    expect(await screen.findByText(/6 of 12 values/)).toBeTruthy();
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("columnheader")).toHaveLength(5);
    expect(table.querySelectorAll("tbody tr")).toHaveLength(3);
    expect(document.querySelector("aside.wb-list")).toBeNull();
  });
  it("S1-02: only a value that waits has a mark, a settled one says its state in the tooltip, a rejected one shows as no value", async () => {
    const marked = { total: 2, results: [
      { ...record("c1", [1100]), fields: [{ ...field("f0", 1100), review_status: "correct" }] },
      { ...record("c2", [5]), fields: [{ ...field("f0", null), review_status: "reject" }] },
      { ...record("c3", [7]), fields: [{ ...field("f0", 7), route: "review", review_status: null }] },
    ] };
    stub([run("rA")], { "GET /api/extraction/runs/rA/results": marked });
    mount(<ArgusRunPage runId="rA" />);
    const cell = await screen.findByRole("button", { name: "Company c1, Field f0" });
    expect([cell.textContent, cell.title, cell.querySelector(".run-waits")]).toEqual(["1,100", "Corrected", null]);
    expect(screen.getByRole("button", { name: "Company c2, Field f0" }).textContent).toBe("— rejected");
    const open = screen.getByRole("button", { name: "Company c3, Field f0" });
    expect([open.textContent, open.title, !!open.querySelector(".run-waits")]).toEqual(["7", "Needs review", true]);
    expect(open.closest("td")!.className).toBe("r");
  });
  it("S1-03: a run that stopped or failed says why under its header", async () => {
    stub([run("rA", { status: "cancelled", params: { stop_reason: "Cost limit reached" } })], { "GET /api/extraction/runs/rA/results": { total: 0, results: [] } });
    mount(<ArgusRunPage runId="rA" />);
    expect(await screen.findByText("Stopped: Cost limit reached")).toBeTruthy();
    cleanup();
    stub([run("rB", { status: "failed", error: "No documents found" })], { "GET /api/extraction/runs/rB/results": { total: 0, results: [] } });
    mount(<ArgusRunPage runId="rB" />);
    expect(await screen.findByText("Failed: No documents found")).toBeTruthy();
  });
  it("a running run shows its companies and their stage before any value is stored", async () => {
    const stage = (status: string, done = 0, total: number | null = null) => ({ status, done_fields: done, total_fields: total, started_at: null, ended_at: null, error: null });
    const company = (id: string, name: string, read: string, find: string, extract: ReturnType<typeof stage>) => ({ company_id: id, name, percent: null,
      stages: { read: stage(read), find: stage(find), extract, check: stage("not_reached"), combine: stage("not_reached") } });
    stub([run("rA", { status: "running", completed_count: 0 })], {
      "GET /api/extraction/runs/rA/results": { total: 0, results: [] },
      "GET /api/runs/rA/progress": { companies: [company("c1", "Nucor Corp", "done", "done", stage("running", 3, 16)), company("c2", "RWE AG", "not_reached", "not_reached", stage("not_reached"))] },
    });
    mount(<ArgusRunPage runId="rA" />);
    expect(await screen.findByText("2 companies in progress")).toBeTruthy();
    const rows = [...screen.getByRole("table").querySelectorAll("tbody tr")].map((tr) => tr.textContent);
    expect(rows).toEqual(["Nucor Corp Extract\u20033 of 16 fields", "RWE AG Queued"]);
    expect(screen.queryByText("No values yet.")).toBeNull();
  });

  it("a value shows only the value; its click opens how it is stored in the panel's Value tab", async () => {
    stub([run("rA")], { "GET /api/extraction/runs/rA/results": results });
    mount(<ArgusRunPage runId="rA" />);
    await screen.findByText(/6 of 12 values/);
    expect(document.querySelector(".run-fields")).toBeNull();
    const cellButton = screen.getAllByRole("button", { name: /^Company c1, Field f0$/ })[0];
    expect(cellButton.textContent).not.toMatch(/p\./);
    fireEvent.click(cellButton);
    const tab = await screen.findByRole("tabpanel", { name: "Value" });
    expect(tab.textContent).toContain("Confidence");
    expect(tab.textContent).toContain("Field id");
  });

  it("a cell moves into view for keyboard focus only: a mouse press that scrolls the table would lose its click", async () => {
    stub([run("rA")], { "GET /api/extraction/runs/rA/results": results });
    mount(<ArgusRunPage runId="rA" />);
    await screen.findByText(/6 of 12 values/);
    const button = screen.getAllByRole("button", { name: /^Company c1, Field f0$/ })[0];
    const scroll = vi.fn();
    button.closest("td")!.scrollIntoView = scroll;
    const matches = vi.spyOn(button, "matches").mockReturnValue(false);
    fireEvent.focus(button);
    expect(scroll).not.toHaveBeenCalled();
    matches.mockReturnValue(true);
    fireEvent.focus(button);
    expect(scroll).toHaveBeenCalledTimes(1);
  });

  it("the run page opens on the first cited value with its Value tab; a click moves it", async () => {
    stub([run("rA")], { "GET /api/extraction/runs/rA/results": results });
    mount(<ArgusRunPage runId="rA" />);
    const tab = await screen.findByRole("tabpanel", { name: "Value" });
    expect(tab.textContent).toContain("Field id");
    const first = screen.getAllByRole("button", { pressed: true });
    expect(first.map((b) => b.getAttribute("aria-label"))).toEqual(["Company c1, Field f0"]);
    fireEvent.click(screen.getAllByRole("button", { name: "Company c1, Field f1" })[0]);
    await waitFor(() => expect(screen.getAllByRole("button", { pressed: true }).map((b) => b.getAttribute("aria-label"))).toEqual(["Company c1, Field f1"]));
  });

  it("the Value tab lists every stored attribute and opens the cited document; a not-found value says no source is cited", async () => {
    const full = { ...field("f0", 5), raw_value_text: "5,0", unit: "EUR m", canonical_value: 5000000, canonical_unit: "EUR", period_start: "2025-01-01", period_end: "2025-12-31",
      basis: "group", qualifiers: ["restated", "fiscal_year_end_assumed"], conflicting_sources: true, grounded: false, value_state: "found", route: "review", review_reasons: ["verifier_disagrees"],
      checks: [{ check_id: "range", layer: 1, outcome: "fail", severity: "warn", detail: "too high" }, { check_id: "unit", layer: 1, outcome: "pass", severity: "info", detail: "" }],
      citations: [{ doc_id: "d", page: 7, quote: "q", company_id: "c1", doc_type: "annual_report", source_filename: "ar.pdf" }] };
    const missing = { ...field("f1", null), value_state: "not_found", not_found_reason: "no_passage" };
    const one = { total: 1, results: [{ ...record("c1", []), fields: [full, missing] }] };
    stub([run("rA")], { "GET /api/extraction/runs/rA/results": one });
    mount(<ArgusRunPage runId="rA" />);
    fireEvent.click(await screen.findByRole("button", { name: "Company c1, Field f0" }));
    const tab = await screen.findByRole("tabpanel", { name: "Value" });
    for (const word of ["As written", "5,0", "Normalised", "5,000,000 EUR", "2025-01-01 to 2025-12-31", "restated, fiscal year end assumed", "Sent to a reviewer", "Sources disagree", "too high", "no"]) expect(tab.textContent).toContain(word);
    expect(tab.textContent).not.toContain("unit:");
    expect(tab.textContent).toContain("ar.pdf");
    fireEvent.click(screen.getByRole("button", { name: "Company c1, Field f1" }));
    await waitFor(() => expect(screen.getByRole("tabpanel", { name: "Value" }).textContent).toContain("No source document is cited"));
    expect(screen.getByRole("tabpanel", { name: "Value" }).textContent).toContain("No passage in the reports matches this field");
  });

  it("the Value tab starts with the figure, why it waits and the quoted sentence; only the whole figure is marked in it", async () => {
    const waiting = { ...field("f0", 5), raw_value_text: "5", unit: "EUR m", value_state: "found", period_end: "2025-12-31", route: "review", review_reasons: ["verifier_disagrees"],
      citations: [{ doc_id: "d", page: 7, quote: "In 2025 we spent 5 million.", company_id: "c1", doc_type: "annual_report", source_filename: "ACME_report.pdf" }] };
    stub([run("rA")], { "GET /api/extraction/runs/rA/results": { total: 1, results: [{ ...record("c1", []), fields: [waiting] }] } });
    mount(<ArgusRunPage runId="rA" />);
    const tab = await screen.findByRole("tabpanel", { name: "Value" });
    expect(tab.querySelector(".ev")?.textContent).toBe("5 EUR m2025The verifier disagrees with the extracted value.In 2025 we spent 5 million.ACME report, page 7");
    expect(tab.querySelector("mark")?.previousSibling?.textContent).toBe("In 2025 we spent ");
    expect(within(tab).getByText("Details for checking").closest("details")?.open).toBe(false);
  });

  it("a stored empty text opens as not found; a text value is marked in the quote whatever its capitals", async () => {
    const cited = (field_id: string, value: string, quote: string) => ({ ...field(field_id, null), value, raw_value_text: value, value_state: "found",
      citations: [{ doc_id: "d", page: 7, quote, company_id: "c1", doc_type: "annual_report", source_filename: "ar.pdf" }] });
    stub([run("rA")], { "GET /api/extraction/runs/rA/results": { total: 1, results: [{ ...record("c1", []), fields: [cited("f0", "", "No plan is given."), cited("f1", "hydrogen", "Hydrogen is our first choice.")] }] } });
    mount(<ArgusRunPage runId="rA" />);
    const tab = await screen.findByRole("tabpanel", { name: "Value" });
    expect(tab.querySelector(".ev-value")?.textContent).toBe("Not found");
    fireEvent.click(screen.getAllByRole("button", { name: "Company c1, Field f1" })[0]);
    await waitFor(() => expect(document.querySelector(".ev-quote mark")?.textContent).toBe("Hydrogen"));
  });

  it("the Value tab shows a broken rule that only leaves a note as a note, not as a failed check", async () => { // spec rule-formulas, AC-59c
    const check = (check_id: string, severity: string, detail: string) => ({ check_id, layer: 0, outcome: "fail", severity, detail });
    const noted = { ...field("f0", 5), checks: [check("rule.r1", "info", "A is not larger than B. Failed. Found A = 6."), check("rule.r2", "warn", "Too high.")] };
    stub([run("rA")], { "GET /api/extraction/runs/rA/results": { total: 1, results: [{ ...record("c1", []), fields: [noted] }] } });
    mount(<ArgusRunPage runId="rA" />);
    const tab = await screen.findByRole("tabpanel", { name: "Value" });
    expect(within(tab).getAllByText(/^Note:/).map((e) => e.textContent)).toEqual(["Note: A is not larger than B."]);
    expect(within(tab).getByText(/^Note:/).closest("details")).toBeNull(); // readable as soon as the panel opens (AC-59b)
    expect(within(tab).getByText("Checks failed").nextSibling?.textContent).toBe("Too high.");
    expect(within(tab).getByTitle("Too high.")).toBeTruthy(); // the check's stored detail, on hover
  });

  it("a company still running sits under the stored ones; one failed company reads in the singular; an empty run says so", async () => {
    const stage = (status: string) => ({ status, done_fields: 0, total_fields: null, started_at: null, ended_at: null, error: null });
    const st = (a: string[]) => Object.fromEntries(["read", "find", "extract", "check", "combine"].map((k, i) => [k, stage(a[i] ?? "not_reached")]));
    stub([run("rA", { status: "running" })], {
      "GET /api/extraction/runs/rA/results": { total: 1, results: [record("c1", [1, null])] },
      "GET /api/runs/rA/progress": { companies: [{ company_id: "c2", name: "Late Co", percent: null, stages: st(["done", "running"]) }] },
    });
    mount(<ArgusRunPage runId="rA" />);
    expect(await screen.findByText(/1 of 4 values/)).toBeTruthy();
    const late = [...screen.getByRole("table").querySelectorAll("tbody tr")].at(-1)!;
    expect(late.textContent).toBe("Late Co Find……");
    cleanup();
    stub([run("rB", { status: "running" })], {
      "GET /api/extraction/runs/rB/results": { total: 0, results: [] },
      "GET /api/runs/rB/progress": { companies: [{ company_id: "c3", name: "Bad Co", percent: null, stages: st(["done", "failed"]) }] },
    });
    mount(<ArgusRunPage runId="rB" />);
    expect(await screen.findByText("1 company in progress")).toBeTruthy();
    expect(screen.getByRole("table").textContent).toContain("Failed in Find");
    cleanup();
    stub([run("rC")], { "GET /api/extraction/runs/rC/results": { total: 0, results: [] } });
    mount(<ArgusRunPage runId="rC" />);
    expect(await screen.findByText("No values yet.")).toBeTruthy();
  });

  it("the filter chips narrow the rows: the server cuts them, the page asks again", async () => {
    stub([run("rA")], { "GET /api/extraction/runs/rA/results": results });
    const plain = globalThis.fetch;
    const asked: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
      if (url.pathname === "/api/extraction/runs/rA/results") asked.push(url.search);
      return url.pathname === "/api/extraction/runs/rA/results" && url.searchParams.get("needs_review") === "true" ? json({ total: 1, results: [results.results[0]] }) : plain(input, init);
    }));
    mount(<ArgusRunPage runId="rA" />);
    await screen.findByText(/6 of 12 values/);
    fireEvent.click(screen.getByRole("button", { name: "Needs review" }));
    await waitFor(() => expect(screen.getByRole("table").querySelectorAll("tbody tr")).toHaveLength(1));
    expect(screen.getByRole("button", { name: "Needs review" }).getAttribute("aria-pressed")).toBe("true");
    expect(asked[0]).toBe("?offset=0&limit=50&slim=true");
    expect(asked.at(-1)).toBe("?offset=0&limit=50&slim=true&needs_review=true");
  });

  it("B5-01: one page of 50 companies is read, Next reads the next, and the totals are the run's (summary), not the page's", async () => {
    const many = (from: number, n: number) => Array.from({ length: n }, (_, i) => record(`c${from + i}`, [1, null]));
    stub([run("rA")], { "GET /api/extraction/runs/rA/results/summary": { companies: 120, fields: [{ field_id: "f0", field_name: "Field f0", found: 100 }, { field_id: "f1", field_name: "Field f1", found: 20 }] } });
    const plain = globalThis.fetch;
    const asked: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
      if (url.pathname !== "/api/extraction/runs/rA/results") return plain(input, init);
      asked.push(url.search);
      const offset = Number(url.searchParams.get("offset"));
      return json({ total: 120, results: many(offset, Math.min(50, 120 - offset)) });
    }));
    mount(<ArgusRunPage runId="rA" />);
    expect(await screen.findByText(/1–50 of 120 companies/)).toBeTruthy();
    expect(screen.getByText(/120 of 240 values/)).toBeTruthy(); // 100 + 20 found of 120 companies x 2 fields
    expect(screen.getByRole("table").querySelectorAll("tbody tr")).toHaveLength(50);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(asked).toContain("?offset=50&limit=50&slim=true"));
    expect(await screen.findByText(/51–100 of 120 companies/)).toBeTruthy();
  });

  it("a cell opens the row it shows: last year's value says its year and brings its own source", async () => {
    const row = (value: number | null, period_end: string, quote: string) => ({ ...field("f0", value), period_end, citations: [{ doc_id: "d", page: 4, quote }], value_state: value === null ? "not_found" : "found" });
    const two = { ...record("c1", []), fields: [row(null, "2025-12-31", "quote of 2025"), row(1596, "2024-12-31", "quote of 2024")] };
    const current = { ...record("c2", []), fields: [row(7, "2025-12-31", "quote of c2")] };
    stub([run("rA")]);
    const plain = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input), "http://x");
      if (url.pathname !== "/api/extraction/runs/rA/results") return plain(input, init);
      if (url.searchParams.get("slim") === "true") return json({ total: 2, results: [two, current] });
      return json({ total: 1, results: [{ ...two, fields: two.fields.map((f) => ({ ...f, basis: "as reported" })) }] }); // only the full row has the basis
    }));
    mount(<ArgusRunPage runId="rA" />);
    const cell = await screen.findByRole("button", { name: "Company c1, Field f0" });
    expect(cell.textContent).toBe("1,596 2024");
    expect(screen.getByRole("button", { name: "Company c2, Field f0" }).textContent).toBe("7");
    const panel = await screen.findByRole("tabpanel", { name: "Value" }); // the first cited value, before any click
    expect(within(panel).getByText("to 2024-12-31")).toBeTruthy();
    fireEvent.click(cell);
    expect(within(await screen.findByRole("tabpanel", { name: "Value" })).getByText("to 2024-12-31")).toBeTruthy();
  });

  describe("the action buttons while the open values are counted", () => {
    const hidden = () => [...document.querySelectorAll(".run-count-room")].map((e) => e.textContent);
    const open = (summary: unknown, items: Promise<Response>) => {
      stub([run("rA")], { "GET /api/review/items/summary": summary });
      const answer = vi.mocked(fetch).getMockImplementation()!;
      vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) => (/\/api\/review\/items\?/.test(String(input instanceof Request ? input.url : input)) ? items : answer(input, init))));
      mount(<ArgusRunPage runId="rA" />);
    };
    const summary = (value_runs: string[]) => ({ total: value_runs.length, by_kind: { value: value_runs.length }, value_runs });

    it("a run with open values keeps the room of the review button; the inspector is there at once", async () => {
      let count = (_: Response) => {};
      open(summary(["rA"]), new Promise((done) => { count = done; }));
      await waitFor(() => expect(hidden()).toEqual(["Review 000 values"]));
      expect(screen.getByRole("link", { name: "Continue to inspector" }).className).toBe("button-link secondary");
      count(json({ items: [{ key: "k", run_id: "rA", item: {} }] }));
      const review = await screen.findByRole("link", { name: "Review 1 value" });
      expect(review.nextElementSibling).toBe(screen.getByRole("link", { name: "Continue to inspector" }));
      expect(hidden()).toEqual([]);
    });

    it("a run without open values shows the inspector as its first button, before and after the count", async () => {
      let count = (_: Response) => {};
      open(summary(["rB"]), new Promise((done) => { count = done; }));
      await waitFor(() => expect(hidden()).toEqual([]));
      const inspector = screen.getByRole("link", { name: "Continue to inspector" });
      expect(inspector.className).toBe("button-link");
      count(json({ items: [] }));
      await waitFor(() => expect(inspector.className).toBe("button-link"));
      expect(screen.queryByText(/^Review /)).toBeNull();
    });

    it("the way to the inspector shows when the open values cannot be read", async () => {
      open(summary(["rA"]), Promise.resolve(json({ detail: "no" }, 500)));
      await waitFor(() => expect(screen.getByText("Continue to inspector").className).toBe("button-link"));
      expect(screen.queryByText(/^Review /)).toBeNull();
    });
  });

  it("AC-42: the Log tab lists the run's model calls", async () => {
    const call = (id: number) => ({ call_id: id, attempt_no: 1, company_id: "c1", field_id: "f0", field_ids: ["f0"], stage: "extract", role: "extractor", provider: "p", model: "m", prompt_version: "v", input_tokens: 1,
      output_tokens: 1, cache_read_tokens: 0, cache_creation_tokens: 0, cost_usd: 0, seconds: 1, error: null, fallback_from: null, retry_no: 0, created_at: `2026-12-14T10:0${id}:00Z`, chunks: [] });
    stub([run("rA")], { "GET /api/extraction/runs/rA/results": results, "GET /api/runs/rA/calls": [1, 2, 3, 4, 5].map(call) });
    mount(<ArgusRunPage runId="rA" />);
    const log = await screen.findByRole("tabpanel", { name: "Log" });
    await waitFor(() => expect(log.querySelectorAll("ol.ctx-trace > li")).toHaveLength(5));
    expect(log.textContent).toContain("Field f0"); // the field's name, not its id
  });

  it("Stop run says when the run could not be stopped", async () => {
    stub([run("rA", { status: "running" })], { "GET /api/extraction/runs/rA/results": results });
    const plain = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) =>
      String(input).includes("/cancel") ? json({ detail: "Run already ended" }, 409) : plain(input, init)));
    mount(<ArgusRunPage runId="rA" />);
    fireEvent.click(await screen.findByRole("button", { name: "Stop run" }));
    expect((await screen.findByRole("alert")).textContent).toContain("could not be stopped");
  });
});

describe("Run History (AC-44)", () => {
  it("the panel opens with a run in the address", async () => {
    stub([run("rA")]);
    const show = vi.fn();
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost show={show}><RunHistory search="?run=rA" /></PanelHost></MemoryRouter></QueryClientProvider>);
    await waitFor(() => expect(show).toHaveBeenCalledWith("run"));
  });

  it("lists every run, with the Run type select on All and the chosen run open in the panel", async () => {
    const many = Array.from({ length: 14 }, (_, i) => run(i === 0 ? "rA" : `r${String(i).padStart(2, "0")}`));
    stub(many);
    mount(<RunHistory search="?run=rA" />);
    const tab = await screen.findByRole("tabpanel", { name: "Run" });
    expect(within(tab).getAllByText("rA").length).toBeGreaterThan(0);
    expect((screen.getByLabelText("Run type") as HTMLSelectElement).selectedOptions[0].textContent).toBe("All");
    const table = screen.getByRole("table");
    expect(table.querySelectorAll("tbody tr")).toHaveLength(14);
    expect(table.querySelectorAll("tbody tr")[0].getAttribute("aria-selected")).toBe("true");
  });

  it("Awaiting decision counts what is still open, not every value the run ever sent to review", async () => {
    stub([run("rA", { review_count: 188 }), run("rB", { review_count: 5 })], { "GET /api/review/items/summary": { total: 66, by_kind: { value: 66 }, by_run: { rA: 66 }, value_runs: ["rA"] } });
    mount(<RunHistory search="?run=rA" />);
    const waiting = () => [...document.querySelectorAll('td[data-label="Awaiting decision"]')].map((c) => c.textContent);
    await waitFor(() => expect(waiting()).toEqual(["66", "0"]));
    expect(await screen.findByRole("link", { name: "66 to review" })).toBeTruthy();
  });

  it("Awaiting decision is — while the open items are not counted", async () => {
    stub([run("rA", { review_count: 188 })]);
    mount(<RunHistory search="" />);
    await screen.findByText("Completed");
    expect(document.querySelector('td[data-label="Awaiting decision"]')!.textContent).toBe("—");
  });
});

describe("the list panes (AC-39)", () => {
  it("extractionPages: three setup pages with links, then Progress, Review, Results and Inspector once the extraction has a run", () => {
    const before = extractionPages("F1", null);
    expect(before.map((s) => s.label)).toEqual(["Companies", "Extraction Profile", "Check", "Progress", "Review", "Results", "Inspector"]);
    expect(before.map((s) => s.href)).toEqual(["#/argus/F1/1", "#/argus/F1/3", "#/argus/F1/check", null, null, null, null]);
    const after = extractionPages("F1", "rA");
    expect(after.slice(0, 3).map((s) => s.href)).toEqual(before.slice(0, 3).map((s) => s.href));
    expect(after.slice(3).map((s) => s.href)).toEqual(["#/argus/glasbox/rA", "#/argus/review/rA", "#/argus/run/rA", "#/argus/inspector/rA"]); // four entries, four pages
    expect(extractionPages(null, "r/1")[3].href).toBe("#/argus/glasbox/r%2F1"); // a run without an extraction: no setup pages, its id escaped
    expect(extractionPages(null, null).every((s) => s.href === null)).toBe(true);
  });

  it("listedRuns puts what is running first, then the newest", () => {
    const sorted = listedRuns([run("a", { created_at: "2026-12-01T00:00:00Z" }), run("b", { created_at: "2026-12-03T00:00:00Z" }), run("c", { status: "running", created_at: "2026-12-02T00:00:00Z" })] as never);
    expect(sorted.map((r) => r.run_id)).toEqual(["c", "b", "a"]);
  });
});
