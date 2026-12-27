// The Data Library (spec data-hub, slice 4): the search over four kinds, the pages of a document and a value, hiding, adding; stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { Library } from "../src/features/data_hub/library/Library";
import { bestSentence, hrefOf, listHref, markedParts, markedWords, plain, shownValue } from "../src/features/data_hub/library/format";
import { PanelHost } from "./PanelHost";

const json = (body: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const doc = (n: number) => ({ doc_id: `d${n}`, title: `Report ${n}`, company_id: "RWE", company: "RWE AG", kind: "annual_report", format: "HTML", published_at: "2025-03-20", added_at: "2025-04-01T08:00:00Z", values: n, hidden: false, read: true });
const value = { fact_id: 7, company_id: "RWE", company: "RWE AG", field: "Scope 3 emissions", value: 41, unit: "Mt", year: 2024, status: "To review", source: null, doc_id: "d1", page: 2, basis: "", updated_at: "2025-04-01T08:00:00Z" };
const answer = (over: object = {}) => ({
  passages: null,
  documents: { total: 12, rows: Array.from({ length: 10 }, (_, i) => doc(i + 1)) },
  values: { total: 1, by_status: { "Checked by a person": 3, "Taken over by ARP": 2, "To review": 1 }, rows: [value] },
  results: { total: 1, rows: [{ run_id: "r1", name: "Capex run", kind: "Extraction", companies: 10, created_at: "2025-04-01T08:00:00Z", status: "Never finished", used_by: [] }] },
  lists: { total: 1, rows: [{ id: "p1:3", kind: "Argus dataset", name: "Capex 2024", size: "5 approved values", updated_at: null, used_by: [{ kind: "run", id: "r1", label: "Capex run" }] }] },
  ...over,
});
const nothing = { passages: [], documents: { total: 0, rows: [] }, values: { total: 0, by_status: {}, rows: [] }, results: { total: 0, rows: [] }, lists: { total: 0, rows: [] } };
const TEXT = "We report below.\nScope 3 emissions\nwere reduced by 10.6%. More follows.";
const QUOTE = "Scope 3 emissions were reduced by 10.6%.";

let calls: { method: string; path: string; search: URLSearchParams; form: Record<string, unknown> }[] = [];
let library: (q: URLSearchParams) => unknown;
let check: unknown;
let readings: unknown[];
let hiddenDoc = false;
let pageOne = "First page.";
let sentForm: Record<string, unknown> = {};

beforeEach(() => {
  calls = [];
  sentForm = {};
  // jsdom's FormData does not survive Node's Request: what the page puts into it is recorded instead.
  const append = FormData.prototype.append;
  vi.spyOn(FormData.prototype, "append").mockImplementation(function (this: FormData, name: string, v: string | Blob) { sentForm[name] = v; append.call(this, name, v as string); });
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.open = true; };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.open = false; this.dispatchEvent(new Event("close")); };
  library = () => answer();
  hiddenDoc = false;
  pageOne = "First page.";
  readings = [{ doc_id: "new", status: "ready", pages_read: 3, pages: 3, error: null }];
  check = { name: "report.pdf", company_id: "RWE", company: "RWE AG", kind: "annual_report", year: 2024, existing: null, problem: null };
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(req?.url ?? String(input), "http://localhost");
    const method = req?.method ?? init?.method ?? "GET";
    const path = url.pathname.replace("/api/data-hub/library", "");
    calls.push({ method, path, search: url.searchParams, form: sentForm });
    if (url.pathname === "/api/companies/c-1") return json({ id: "c-1", name: "RWE AG" });
    if (url.pathname === "/api/company-list") return json({ total: 1, rows: [{ id: "EON", name: "E.ON SE" }], countries: [] });
    if (path === "") return json(library(url.searchParams));
    if (path === "/documents/d1/hide") { hiddenDoc = true; return json(null, 204); }
    if (path === "/documents/d1") return json({ ...doc(1), hidden: hiddenDoc, pages: 3, source_url: null, file_url: null, value_rows: [value], used_by: [{ kind: "run", id: "r1", label: "Capex run" }, { kind: "company", id: "c-1", label: "RWE AG" }] });
    if (path === "/documents/d1/text") return json({ page: Number(url.searchParams.get("page")), text: url.searchParams.get("page") === "2" ? TEXT : pageOne });
    if (path === "/documents/d1/find") return json({ matches: [{ page: 2, text: "Scope 3 emissions were reduced" }] });
    if (path === "/values/7") return json({ ...value, document: "Report 1", quote: QUOTE, withdrawn: false, current_fact_id: null, review: { run_id: "r1", item_key: "a b" }, used_by: [{ kind: "company", id: "c-1", label: "RWE AG" }] });
    if (path === "/documents/check") return json(check);
    if (path === "/documents" && method === "POST") return json({ doc_id: "new", status: "reading", pages_read: 0, pages: 3, error: null }, 202);
    if (path === "/documents/new/reading") return json(readings.length > 1 ? readings.shift() : readings[0]);
    return json({ detail: "unexpected " + url.pathname }, 500);
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

function Where() { const l = useLocation(); return <output data-testid="where">{l.pathname + l.search}</output>; }
const open = (path: string) => render(
  <QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[path]}><PanelHost><Library params={path.split("?")[0].split("/").slice(2)} /><Where /></PanelHost></MemoryRouter></QueryClientProvider>,
);
const where = () => new URL(screen.getByTestId("where").textContent!, "http://x").searchParams;

describe("the search (AC-60, AC-61, AC-63)", () => {
  it("shows the four kinds below each other, newest first, each with its total", async () => {
    open("/library");
    const box = await screen.findByRole("region", { name: "Data Library" });
    expect(within(box).getAllByRole("table").map((t) => t.querySelector("caption")!.textContent)).toEqual(["Documents", "Values", "Results", "Lists"]);
    expect(within(box).getByRole("button", { name: "All 12 documents" })).toBeTruthy();
    expect(within(box).getByRole("link", { name: "Report 1" }).getAttribute("href")).toBe("#/library/document/d1");
    expect(within(box).getByRole("link", { name: "Scope 3 emissions" }).getAttribute("href")).toBe("#/library/value/7");
    expect(within(box).getByText("Never finished")).toBeTruthy();
  });

  it("keeps the search in the address and links a passage to its page with the sentence", async () => {
    library = (q) => (q.get("q") ? answer({ passages: [{ text: `## We say this. ${QUOTE} And more.`, doc_id: "d1", document: "Report 1", company: "RWE AG", page: 2 }] }) : answer());
    open("/library");
    fireEvent.change(await screen.findByRole("searchbox"), { target: { value: "scope 3 reduced" } });
    const link = await screen.findByRole("link", { name: "Report 1, p. 2" });
    expect(where().get("q")).toBe("scope 3 reduced");
    expect(link.getAttribute("href")).toBe(`#/library/document/d1?${new URLSearchParams({ page: "2", mark: QUOTE })}`);
    expect(link.closest("li")!.querySelectorAll("mark")).toHaveLength(3);
  });

  it("one kind alone asks for that kind and offers its statuses", async () => {
    open("/library?kind=values");
    expect(await screen.findByText(/Checked by a person: 3 · Taken over by ARP: 2 · To review: 1/)).toBeTruthy();
    expect(calls.some((c) => c.search.get("kind") === "values")).toBe(true);
    expect(screen.getAllByRole("table")).toHaveLength(1);
    fireEvent.click(screen.getByRole("radio", { name: /^Results/ }));
    await waitFor(() => expect(calls.at(-1)!.search.get("kind")).toBe("results"));
    expect(where().get("kind")).toBe("results");
  });

  it("filters by company and by result, keeps both in the address and asks the server for them (new-screens AC-40)", async () => {
    open("/library?kind=documents&company=c-1&run=r1");
    expect(await screen.findByText("Company: RWE AG")).toBeTruthy();
    const asked = calls.find((c) => c.search.get("kind") === "documents")!;
    expect([asked.search.get("company"), asked.search.get("run")]).toEqual(["c-1", "r1"]);
    fireEvent.click(screen.getByRole("button", { name: "Remove Company: RWE AG" }));
    await waitFor(() => expect(where().get("company")).toBeNull());
    expect(where().get("run")).toBe("r1");
  });

  it("says how much was searched when nothing is found, and clears the search", async () => {
    library = (q) => (q.get("q") ? nothing : answer());
    open("/library?q=zzz");
    expect(await screen.findByText("Nothing found")).toBeTruthy();
    expect(await screen.findByText("Searched 12 documents, 1 value, 1 result and 1 list for “zzz”.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
    expect(await screen.findByRole("link", { name: "Report 1" })).toBeTruthy();
    expect(where().get("q")).toBeNull();
  });

  it("an empty library says where documents come from", async () => {
    library = () => nothing;
    open("/library");
    expect(await screen.findByText("Nothing here yet")).toBeTruthy();
  });
});

describe("a document and a value (AC-62, AC-66)", () => {
  it("opens the page of the address with the passage marked, and names values and users beside it", async () => {
    open(`/library/document/d1?${new URLSearchParams({ page: "2", mark: QUOTE })}`);
    await waitFor(() => expect(document.querySelector(".lib-text mark")?.textContent).toBe("Scope 3 emissions\nwere reduced by 10.6%."));
    const pane = screen.getByRole("tabpanel", { name: "Document" });
    expect(within(pane).getByRole("link", { name: "Value page: Scope 3 emissions, 2024" }).getAttribute("href")).toBe("#/library/value/7");
    expect(within(pane).getByRole("link", { name: "Capex run" }).getAttribute("href")).toBe("#/argus/runs?run=r1");
    fireEvent.click(screen.getByRole("button", { name: "Previous page" }));
    expect(await screen.findByText("First page.")).toBeTruthy();
    expect(where().get("page")).toBe("1");
  });

  it("a value in the panel shows its place in the text (new-screens AC-38)", async () => {
    open("/library/document/d1");
    fireEvent.click(await screen.findByRole("button", { name: /Scope 3 emissions/ }));
    await waitFor(() => expect(where().get("page")).toBe("2"));
    expect(where().get("mark")).toBe(QUOTE);
    await waitFor(() => expect(document.querySelector(".lib-text mark")?.textContent).toBe("Scope 3 emissions\nwere reduced by 10.6%."));
  });

  it("closes the file header of a filing and starts the text with the cover (new-screens AC-37)", async () => {
    pageOne = "0001234567 ACCESSION 2026\nUNITED STATES SECURITIES AND EXCHANGE COMMISSION\nWashington, D.C.";
    open("/library/document/d1");
    const fold = (await screen.findByText("File header")).closest("details")!;
    expect(fold.open).toBe(false);
    expect(fold.textContent).toContain("0001234567 ACCESSION 2026");
    expect(document.querySelector(".lib-text")!.textContent!.startsWith("UNITED STATES SECURITIES AND EXCHANGE COMMISSION")).toBe(true);
  });

  it("a value row shows the value in bold with its field and entry below, marks the pressed row and says when the quote is not on the page (new-screens AC-54)", async () => {
    const row = { ...value, field: "severance_cap", value: "cash" };
    const rows = [{ ...row, fact_id: 7, basis: "Base Salary" }, { ...row, fact_id: 8, basis: "Bonus" }, { ...row, fact_id: 9, field: "Paid in", value: "short_term", basis: "object:pay_component:base-salary" }, { ...row, fact_id: 10, field: "Risk factor", value: "eu_taxonomy", basis: "r10" }, { ...row, fact_id: 11, field: "Target", value: 25, basis: "Absolute Scope 1 and 2 target: 25% reduction by 2030" }];
    const base = vi.mocked(fetch).getMockImplementation()!;
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const url = new URL((input instanceof Request ? input.url : String(input)), "http://localhost");
      if (url.pathname === "/api/data-hub/library/documents/d1") return json({ ...doc(1), pages: 3, source_url: null, file_url: null, value_rows: rows, used_by: [] });
      if (url.pathname === "/api/data-hub/library/values/8") return json({ ...rows[1], document: "Report 1", quote: "This sentence is not on the page.", withdrawn: false, current_fact_id: null, review: null, used_by: [] });
      return base(input, init);
    });
    open("/library/document/d1");
    const pane = within(await screen.findByRole("tabpanel", { name: "Document" }));
    const first = await pane.findByRole("button", { name: /Base Salary/ });
    expect(first.querySelector("strong")?.textContent).toBe("cash");
    expect(first.textContent).toContain("Severance cap, Base Salary"); // words, not the code
    expect(first.getAttribute("aria-pressed")).toBe("false");
    expect(pane.getByRole("button", { name: /Paid in, Base salary/ }).querySelector("strong")?.textContent).toBe("Short term"); // the object's name and the value as words, no keys
    expect(pane.getByRole("button", { name: /Risk factor/ }).textContent).toContain("EU taxonomyRisk factor"); // a bare key such as r10 is left out
    expect(pane.getByRole("button", { name: /Absolute Scope 1 and 2 target/ }).querySelector(".lib-entry")?.textContent).toBe("Target, Absolute Scope 1 and 2 target: 25% reduction by 2030"); // a sentence with a colon keeps its beginning
    const second = pane.getByRole("button", { name: /Bonus/ });
    fireEvent.click(second);
    await waitFor(() => expect(second.getAttribute("aria-pressed")).toBe("true"));
    expect(first.getAttribute("aria-pressed")).toBe("false");
    expect(await screen.findByText("The passage was not found word for word on this page.")).toBeTruthy();
  });

  it("opens the file header when the marked passage is inside it, and shows all text without the cover words", async () => {
    pageOne = "0001234567 ACCESSION 2026\nUNITED STATES SECURITIES AND EXCHANGE COMMISSION";
    open(`/library/document/d1?${new URLSearchParams({ page: "1", mark: "ACCESSION 2026" })}`);
    expect(((await screen.findByText("File header")).closest("details"))!.open).toBe(true);
    cleanup();
    pageOne = "Just a letter.";
    open("/library/document/d1");
    await screen.findByText("Just a letter.");
    expect(screen.queryByText("File header")).toBeNull();
  });

  it("searches in the document and goes to the hit", async () => {
    open("/library/document/d1");
    fireEvent.change(await screen.findByRole("searchbox", { name: "Search in this document" }), { target: { value: "scope 3" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    fireEvent.click(await screen.findByRole("button", { name: /^p\. 2/ }));
    await waitFor(() => expect(document.querySelector(".lib-text mark")?.textContent).toBe("Scope 3"));
  });

  it("asks before it hides a document", async () => {
    open("/library/document/d1");
    fireEvent.click(await screen.findByRole("button", { name: "Hide from search" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog.textContent).toContain("1 value and 2 places use it.");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    fireEvent.click(within(dialog).getByText("Hide from search"));
    expect(await screen.findByRole("button", { name: "Show in search" })).toBeTruthy();
    expect(calls.some((c) => c.method === "POST" && c.path === "/documents/d1/hide")).toBe(true);
  });

  it("a value opens its page with the quote marked, its source and what uses it", async () => {
    open("/library/value/7");
    await waitFor(() => expect(document.querySelector(".lib-text mark")).toBeTruthy());
    const pane = screen.getByRole("tabpanel", { name: "Value" });
    expect(within(pane).getByRole("link", { name: "Report 1, p. 2" })).toBeTruthy();
    expect(within(pane).getByRole("link", { name: "Company page: RWE AG" }).getAttribute("href")).toBe("#/companies/c-1");
    expect(within(pane).getByRole("link", { name: "Correct in Argus View" }).getAttribute("href")).toBe("#/argus/review/r1/a%20b");
  });
});

describe("adding (AC-64, AC-65, AC-67)", () => {
  const pick = async () => {
    open("/library/add");
    fireEvent.change(screen.getByLabelText("Choose files"), { target: { files: [new File(["x"], "report.pdf", { type: "application/pdf" })] } });
  };

  it("proposes company, kind and year, adds the file and shows it read", async () => {
    await pick();
    expect(await screen.findByText("RWE AG")).toBeTruthy();
    expect((screen.getByLabelText("Kind") as HTMLSelectElement).value).toBe("annual_report");
    fireEvent.click(screen.getByRole("button", { name: "Add document" }));
    expect((await screen.findByRole("link", { name: "Open document" })).getAttribute("href")).toBe("#/library/document/new");
    const sent = calls.find((c) => c.method === "POST" && c.path === "/documents")!.form;
    expect([sent.company_id, sent.kind, sent.year, (sent.file as File).name]).toEqual(["RWE", "annual_report", "2024", "report.pdf"]);
  });

  it("asks which company when it recognised none", async () => {
    check = { ...(check as object), company_id: null, company: null };
    await pick();
    expect(await screen.findByText("Which company?")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add document" })).toBeNull();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "E.ON" } });
    fireEvent.click(await screen.findByRole("button", { name: "E.ON SE" }));
    expect(screen.getByRole("button", { name: "Add document" })).toBeTruthy();
  });

  it("does not add a file that is already here or cannot be read", async () => {
    check = { ...(check as object), problem: "Same file is already here", existing: { doc_id: "d1", title: "Report 1" } };
    await pick();
    expect((await screen.findByRole("link", { name: "Open existing" })).getAttribute("href")).toBe("#/library/document/d1");
    expect(screen.queryByRole("button", { name: "Add document" })).toBeNull();
  });

  it("says in one sentence why reading stopped", async () => {
    readings = [{ doc_id: "new", status: "failed", pages_read: 0, pages: null, error: "This file has no text." }];
    await pick();
    fireEvent.click(await screen.findByRole("button", { name: "Add document" }));
    expect(await screen.findByText("This file has no text.")).toBeTruthy();
  });
});

describe("the words", () => {
  it("marks across line breaks, picks the sentence, and names a value that is a list", () => {
    expect(markedParts("a (b\n c) d", "(B c)").map((p) => p.text)).toEqual(["a ", "(b\n c)", " d"]);
    expect(markedParts("abc", "x")).toEqual([{ text: "abc", marked: false }]);
    expect(markedWords("Scope 3 (scope)", "scope (").filter((p) => p.marked).map((p) => p.text)).toEqual(["Scope", "(", "scope"]);
    expect(markedWords("Scope 3 fell by 13% to 98.3% by 2030, and 3, too", "scope 3").filter((p) => p.marked).map((p) => p.text)).toEqual(["Scope", "3", "3"]);
    expect(bestSentence("We cut 13% by 2030 in scope. Scope 3 fell.", "scope 3")).toBe("Scope 3 fell.");
    expect(plain("## Metrics\n| a | b |\nx")).toBe("Metrics a b x");
    expect(bestSentence("One thing. Two things here. Three.", "two here")).toBe("Two things here.");
    expect([shownValue(null, null), shownValue([1, 2], null), shownValue({ a: 1 }, null), shownValue("severance_cap", null), shownValue("2025-12-31", null)]).toEqual(["Not found", "2 entries", "Several details", "Severance cap", "2025-12-31"]);
    expect(listHref({ id: "p1:3", kind: "Argus dataset", name: "", size: null, updated_at: null, used_by: [] })).toBe("#/argus/projects/p1");
    expect(hrefOf({ kind: "report", id: "rep 1" })).toBe("#/agent?mode=presentation&id=rep%201"); // a report opens itself in the report builder
  });
});
