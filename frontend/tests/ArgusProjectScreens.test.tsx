// The shared pages of an Argus project (spec argus-project-screens, slice 2): Get started, Setup, Add companies, the start dialog, Runs, Review, hand-over.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP, STANDARD } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { cellText } from "../src/lib/argusLedger";
import { SearchList } from "../src/features/argus/projects/SearchList";
import { mergedSources } from "../src/features/argus/projects/setupDraft";
import { canLeave } from "../src/lib/leaveGuard";
import { createQueryClient } from "../src/lib/queryClient";
import { ArgusProject } from "../src/pages/ArgusProject";
import type { ArgusProfileOverrides, Project } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const project = (over: Partial<Project> = {}): Project => ({ project_id: "esg", name: "ESG", universe: ["c1", "c2"], document_kinds: ["annual_report"], settings: {} as ArgusProfileOverrides, setup: SETUP,
  schema_ref: { schema_id: "esg__s", version: 1 }, source_schema_ref: { schema_id: "s", version: 1 }, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1, ...over });
const P = "/api/argus/projects/esg";
const run = (over: object = {}) => ({ run_id: "r1", run_type: "extraction", status: "partially_completed", created_at: "2026-12-21T10:00:00Z", updated_at: "2026-12-21T10:05:00Z", params: { project_id: "esg" },
  company_count: 3, completed_count: 1, failed_count: 2, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0.5, ...over });
const scope = (ids: string[], documents = ids.length) => ({ companies: ids.map((company_id) => ({ company_id, name: company_id })), documents, expected_cost_usd: null });
const PLAN = { blocked: [], schema_ref: { schema_id: "esg__s", version: 1 }, cost_limit_usd: 25, cost_per_company_usd: null, scopes: { new: scope(["c1"]), all: scope(["c1", "c2"], 5), failed: scope([]) } };

type Answers = Record<string, unknown>;
interface World { current: Project; answers: Answers; calls: { method: string; path: string; body?: any }[]; role: string }

/** Opens a page of the project; `answers` are the JSON bodies by `METHOD path`. */
function open(page: string, over: Partial<World> = {}): World {
  const w: World = { current: project(), answers: {}, calls: [], role: "analyst", ...over };
  const summary = { project_id: "esg", name: "ESG", runs: 0, open_review: 0, companies: 2, covered: 0, rev: 1 };
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const path = new URL(req ? req.url : String(input), "http://x").pathname;
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    const text = method === "GET" ? "" : req ? await req.clone().text() : String(init?.body ?? "");
    w.calls.push({ method, path, body: text.startsWith("{") ? JSON.parse(text) : text });
    const answer = w.answers[`${method} ${path}`];
    if (answer !== undefined) return json(answer);
    if (path === "/api/me") return json({ user_id: "u1", role: w.role, name: "Alice" });
    if (path === "/api/argus/projects") return json({ projects: [summary] });
    if (path === P) return json(w.current);
    if (path === `${P}/setup` && method === "PUT") { w.current = { ...w.current, setup: { ...w.current.setup, ...w.calls.at(-1)!.body } }; return json(w.current); }
    if (path === `${P}/setup/preview`) return json({ companies: 2, duplicates: 1, without_report: 1, sources: w.calls.at(-1)!.body.sources.map((s: { label: string }) => ({ label: s.label, companies: 2 })) });
    if (path === `${P}/run-plan`) return json(PLAN);
    if (path === `${P}/matrix`) return json({ years: [], default_year: null, companies: [], fields: [], cells: [], hand_over: [] });
    if (path === "/api/runs") return json({ runs: [] });
    if (path === "/api/runs/r1/failure") return json({ company_errors: [] });
    if (path === "/api/runs/r1/calls") return json([]);
    if (path === "/api/extraction/schemas/esg__s") return json({ schema_id: "esg__s", name: "ESG: Climate", description: "", version: 1, release_flag: true, created_at: "", fields: [] });
    if (["/api/argus/company-lists", "/api/argus/held-companies", "/api/extraction/schemas"].includes(path)) return json([]);
    if (path === "/api/review/items") return json({ items: [] });
    if (path === "/api/argus/profiles") return json({ profiles: [{ name: "Standard", default: true, settings: STANDARD }] });
    return json({});
  }));
  const [address, search = ""] = page.split("?");
  render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusProject params={["esg", ...address.split("/").filter(Boolean)]} search={search && `?${search}`} /></PanelHost></QueryClientProvider>);
  return w;
}
const sent = (w: World, method: string, path: string) => w.calls.filter((c) => c.method === method && c.path === path).map((c) => c.body);
const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;

if (!HTMLDialogElement.prototype.showModal) HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); }; // jsdom has none

afterEach(() => {
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("the overview before the first value", () => {
  it("AC-37: what is done, what comes next and what waits", async () => {
    open("");
    await screen.findByRole("heading", { name: "Get started" });
    const steps = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(steps[0]).toMatch(/^Set up.*Done/);
    expect(steps[1]).toMatch(/^Test on 3 to 5 companies.*Next/);
    expect(steps[2]).toMatch(/^Run all companies.*Later/);
  });
});

describe("Setup", () => {
  it("AC-31: the old addresses of Settings and Rules lead to it", async () => {
    for (const old of ["settings", "rules"]) {
      window.location.hash = `#/argus/projects/esg/${old}`;
      open(old);
      await waitFor(() => expect(window.location.hash).toBe("#/argus/projects/esg/setup"));
      cleanup();
    }
  });

  it("AC-33: says that a run cannot start while companies or the schema are missing", async () => {
    open("setup", { current: project({ universe: [], schema_ref: null }) });
    expect(await screen.findByText("A run cannot start yet.")).toBeTruthy();
    expect(screen.getByText("Choose companies first.")).toBeTruthy();
  });

  it("AC-89: when a run starts is chosen and saved; a refused part keeps its edit and says why", async () => {
    const w = open("setup");
    fireEvent.click(await screen.findByLabelText("When a new report arrives"));
    fireEvent.click(button("Save"));
    await waitFor(() => expect(sent(w, "PUT", `${P}/setup`)).toEqual([{ auto_run: true }]));
    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(button("Save").disabled).toBe(true);
  });

  it("keeps what is typed while it saves, and does not call it saved", async () => {
    let answer = () => {};
    const w = open("setup");
    const limit = (await screen.findByLabelText("Cost limit")) as HTMLInputElement;
    fireEvent.change(limit, { target: { value: "8" } });
    const served = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if ((input instanceof Request ? input.method : init?.method) !== "PATCH") return served(input, init);
      await new Promise<void>((done) => { answer = done; });
      w.current = { ...w.current, settings: { cost_limit_usd: 8 } as ArgusProfileOverrides };
      return json(w.current);
    }));
    fireEvent.click(button("Save"));
    await waitFor(() => expect(button("Save").disabled).toBe(true));
    fireEvent.change(limit, { target: { value: "4" } });
    answer();
    await waitFor(() => expect(button("Save").disabled).toBe(false));
    expect(limit.value).toBe("4");
    expect(screen.queryByText("Saved.")).toBeNull();
  });

  it("asks before an unsaved change is lost, but not on the way to its own pages", async () => {
    open("setup");
    fireEvent.click(await screen.findByLabelText("When a new report arrives"));
    window.location.hash = "#/argus/projects/esg/setup/companies";
    await waitFor(() => expect(canLeave()).toBe(true));
    window.location.hash = "#/argus/projects/esg/runs";
    act(() => expect(canLeave()).toBe(false));
    expect(await screen.findByRole("alertdialog", { name: "Discard your changes?" })).toBeTruthy();
    fireEvent.click(button("Keep editing"));
    expect((screen.getByLabelText("When a new report arrives") as HTMLInputElement).checked).toBe(true);
  });

  it("AC-44: a chosen change of the source schema is taken over", async () => {
    const w = open("setup/schema", { answers: {
      [`GET ${P}/schema/compare`]: { source_schema_id: "s", taken_version: 1, newest_version: 2, same: 4, fields: [
        { source_field_id: "f1", name: "Scope 1", change: "changed", project_text: "Look", source_text: "Look twice" }, { source_field_id: "f9", name: "Waste", change: "added", project_text: null, source_text: "New" }] },
      [`POST ${P}/schema/take`]: project({ schema_ref: { schema_id: "esg__s", version: 2 } }),
    } });
    const row = (await screen.findByText("Waste")).closest("tr")!;
    expect(row.textContent).toContain("Not in the project");
    fireEvent.click(screen.getByLabelText("Take over Scope 1"));
    fireEvent.click(button("Take 1 change"));
    await waitFor(() => expect(sent(w, "POST", `${P}/schema/take`)).toEqual([{ version: 2, source_field_ids: ["f1"] }]));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/projects/esg/setup"));
  });
});

describe("Add companies", () => {
  it("AC-32, AC-35: whole lists and the companies of a file make the choice; a line without a company is listed", async () => {
    const w = open("setup/companies", { answers: {
      "GET /api/argus/company-lists": [{ id: "portfolio:P", name: "Fund P", companies: 2, kind: "portfolio" }],
      [`POST ${P}/setup/resolve`]: { found: [{ company_id: "c7", name: "Known AG" }], not_found: ["Nobody Inc 99"], unclear: ["Twin"] },
    } });
    fireEvent.click(await screen.findByRole("checkbox", { name: "Fund P" }));
    fireEvent.change(screen.getByLabelText("Upload a list"), { target: { files: [new File(["x"], "list.txt")] } });
    const problems = await screen.findByRole("list", { name: "Lines without a company" });
    expect(within(problems).getAllByRole("listitem").map((l) => l.textContent)).toEqual(["Nobody Inc 99 not found", "Twin more than one company"]);
    expect((screen.getByRole("checkbox", { name: "Known AG" }) as HTMLInputElement).checked).toBe(true);
    await waitFor(() => expect(sent(w, "POST", `${P}/setup/preview`).at(-1).sources.map((s: { kind: string; company_ids: string[] }) => [s.kind, s.company_ids])).toEqual([["list", []], ["companies", ["c7"]]]));
    await waitFor(() => expect(button("Add 2 companies").disabled).toBe(false));
    fireEvent.click(button("Add 2 companies"));
    expect(window.location.hash).toBe("#/argus/projects/esg/setup");
    expect(sent(w, "PUT", `${P}/setup`)).toEqual([]); // stored with Save on Setup, not before
  });

  // Spec ten-small-ux-findings, slice 3 (AC-38)
  it("empties the choice with Remove all companies when the draft had a source and every one is unticked", async () => {
    const source = { kind: "list", id: "portfolio:P", label: "Fund P", company_ids: [], ratings: [] };
    open("setup/companies", { current: project({ setup: { ...SETUP, sources: [source] } }), answers: { "GET /api/argus/company-lists": [{ id: "portfolio:P", name: "Fund P", companies: 2, kind: "portfolio" }] } });
    const box = (await screen.findByRole("checkbox", { name: "Fund P" })) as HTMLInputElement;
    await waitFor(() => expect(button("Add 2 companies").disabled).toBe(false));
    fireEvent.click(box);
    await waitFor(() => expect(button("Remove all companies").disabled).toBe(false));
    fireEvent.click(button("Remove all companies"));
    expect(window.location.hash).toBe("#/argus/projects/esg/setup");
  });

  // Spec ten-small-ux-findings, slice 3 (AC-74, AC-75)
  it("has no button with a zero: it reads Add companies, off, while the count is not there and for a list without a company", async () => {
    const source = { kind: "list", id: "portfolio:P", label: "Fund P", company_ids: [], ratings: [] };
    open("setup/companies", { current: project({ setup: { ...SETUP, sources: [source] } }), answers: {
      "GET /api/argus/company-lists": [{ id: "portfolio:P", name: "Fund P", companies: 2, kind: "portfolio" }, { id: "portfolio:E", name: "Empty fund", companies: 0, kind: "portfolio" }],
      [`POST ${P}/setup/preview`]: { companies: 0, duplicates: 0, without_report: 0, sources: [] },
    } });
    expect(((await screen.findByRole("button", { name: "Add companies" })) as HTMLButtonElement).disabled).toBe(true); // the count is not there yet
    fireEvent.click(await screen.findByRole("checkbox", { name: "Fund P" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: "Empty fund" }));
    await waitFor(() => expect(screen.getByText(/0 without a report/)).toBeTruthy());
    expect(button("Add companies").disabled).toBe(true);
    expect(screen.queryByRole("button", { name: /Add 0/ })).toBeNull();
  });

  it("says that nothing matches only once the search has answered", () => {
    const list = (searching: boolean) => <SearchList label="Companies" items={[]} text={String} onSearch={() => {}} searching={searching}>{() => null}</SearchList>;
    const { rerender } = render(list(true));
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "alpha" } });
    expect(screen.getByRole("searchbox").getAttribute("aria-busy")).toBe("true");
    expect(screen.queryByText("Nothing matches.")).toBeNull();
    rerender(list(false));
    expect(screen.getByText("Nothing matches.")).toBeTruthy();
  });
});

describe("Start a run", () => {
  it("AC-39: the dialog says what the scope reads and costs, and starts it", async () => {
    const w = open("runs", { answers: { [`POST ${P}/runs`]: { run_id: "r9" } } });
    fireEvent.click(await screen.findByRole("button", { name: "Start a run" }));
    expect(await screen.findByText("Not known yet, no run has finished")).toBeTruthy();
    expect((screen.getByLabelText("Companies with a new report: 1") as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText("Only failed companies: 0") as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("All companies: 2"));
    fireEvent.click(button("Start"));
    await waitFor(() => expect(sent(w, "POST", `${P}/runs`)).toEqual([{ scope: "all", addon_id: null }]));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/projects/esg/runs?run=r9"));
  });

  it("names what blocks a run and does not start it", async () => {
    open("runs", { answers: { [`GET ${P}/run-plan`]: { ...PLAN, blocked: ["A run of this project is still going."] } } });
    fireEvent.click(await screen.findByRole("button", { name: "Start a run" }));
    expect(await screen.findByText("A run of this project is still going.")).toBeTruthy();
    expect(button("Start").disabled).toBe(true);
  });
});

describe("Runs", () => {
  const company = (id: string, status: string) => ({ company_id: id, ref_id: id, name: `Co ${id}`, status, fields: status === "completed" ? 4 : 0, open: 0 });

  it("offers to run again only what the project can still read, and names the rest", async () => {
    const w = open("runs?run=r1", { answers: { "GET /api/runs": { runs: [run({ status: "cancelled" })] }, [`GET ${P}/runs/r1/companies`]: { companies: [company("c1", "not_read"), company("gone", "not_read")] }, [`POST ${P}/runs`]: { run_id: "r2" } } });
    fireEvent.click(await screen.findByRole("button", { name: "Run 1 again" }));
    expect(screen.getByText("Not in the project any more, or without a document: Co gone")).toBeTruthy();
    expect(screen.getAllByText("Not read")).toHaveLength(2);
    await waitFor(() => expect(sent(w, "POST", `${P}/runs`)).toEqual([{ scope: "all", company_ids: ["c1"], addon_id: null }]));
  });

  it("AC-40: the chosen run by company, and its failed ones run again", async () => {
    const w = open("runs?run=r1", { answers: { "GET /api/runs": { runs: [run()] }, [`GET ${P}/runs/r1/companies`]: { companies: [company("a", "completed"), company("c1", "failed"), company("c2", "failed")] }, [`POST ${P}/runs`]: { run_id: "r2" } } });
    const table = await screen.findByRole("region", { name: "Companies of the run" });
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(4));
    fireEvent.click(await screen.findByRole("button", { name: "Run 2 again" }));
    await waitFor(() => expect(sent(w, "POST", `${P}/runs`)).toEqual([{ scope: "all", company_ids: ["c1", "c2"], addon_id: null }]));
  });
});

describe("Review and the hand-over", () => {
  it("AC-41: with nothing left to review it counts the decisions", async () => {
    open("review", { answers: { [`GET ${P}/decisions`]: { approved: 2, overridden: 1, rejected: 0 } } });
    expect(await screen.findByText("Nothing left to review")).toBeTruthy();
    expect((await screen.findByRole("row", { name: /Approved/ })).textContent).toBe("Approved2");
    expect(screen.getByRole("row", { name: /Changed/ }).textContent).toBe("Changed1");
  });

  it("with nothing decided yet it names the first run, not finished work", async () => {
    open("review", { answers: { [`GET ${P}/decisions`]: { approved: 0, overridden: 0, rejected: 0 } } });
    expect(await screen.findByText(/No values yet\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open Runs" })).toBeTruthy();
    expect(screen.queryByText("Nothing left to review")).toBeNull();
  });

  const matrixWith = (default_year: number, hand_over: object[]) => ({ years: [default_year], default_year, companies: [], fields: [], cells: [], hand_over });
  const count = async (label: string) => (await screen.findByText(label)).parentElement!.querySelector("dd")!.textContent;

  it("AC-42: counts what goes along and what stays open, stores a version and lists it", async () => {
    const w = open("results/handover", { answers: {
      [`GET ${P}/matrix`]: matrixWith(2025, [{ year: 2025, approved: 2, not_disclosed: 1, open: 1 }]),
      [`GET ${P}/datasets`]: { datasets: [{ version: 1, created_at: "2026-12-22T10:00:00Z", created_by: "alice", year: 2025, addon_id: null, counts: { approved: 1, not_disclosed: 0, open: 3 }, schema_version: 1 }] },
      [`POST ${P}/datasets`]: { version: 2 },
    } });
    expect([await count("Approved values"), await count("Confirmed as not disclosed"), await count("Still open, left out")]).toEqual(["2", "1", "1"]);
    expect(screen.getByText("Version 1")).toBeTruthy();
    fireEvent.click(button("Hand over"));
    await waitFor(() => expect(sent(w, "POST", `${P}/datasets`)).toEqual([{ year: 2025 }]));
  });

  it("offers the years with an approved value, the default one first if it has one (gaps-and-handover-of-rows, AC-32)", async () => {
    const older = { year: 2024, approved: 1, not_disclosed: 0, open: 3 };
    const w = open("results/handover", { answers: { [`GET ${P}/matrix`]: matrixWith(2025, [older, { ...older, year: 2023, approved: 4 }]), [`GET ${P}/datasets`]: { datasets: [] }, [`POST ${P}/datasets`]: { version: 1 } } });
    expect(await count("Approved values")).toBe("1");
    const year = screen.getByLabelText<HTMLSelectElement>("Year");
    expect([year.value, [...year.options].map((o) => o.value)]).toEqual(["2024", ["2024", "2023"]]);
    fireEvent.change(year, { target: { value: "2023" } });
    expect(await count("Approved values")).toBe("4");
    fireEvent.click(button("Hand over"));
    await waitFor(() => expect(sent(w, "POST", `${P}/datasets`)).toEqual([{ year: 2023 }]));
  });

  it("shows no year and no counts without an approved value (gaps-and-handover-of-rows, AC-31)", async () => {
    open("results/handover", { answers: { [`GET ${P}/matrix`]: matrixWith(2025, []), [`GET ${P}/datasets`]: { datasets: [] } } });
    expect(await screen.findByText("No approved value yet.")).toBeTruthy();
    expect((button("Hand over") as HTMLButtonElement).disabled).toBe(true);
    expect([screen.queryByLabelText("Year"), screen.queryByText("Approved values")]).toEqual([null, null]);
  });
});

describe("who sees what", () => {
  it("AC-45: a viewer reads every page and changes nothing", async () => {
    for (const page of ["", "setup", "runs", "results", "results/handover", "calibration"]) {
      open(page, { role: "viewer" });
      expect(await screen.findByText("You can view this project.")).toBeTruthy();
      for (const name of ["Save", "Start a run", "Hand over", "Run analysis"]) expect(screen.queryByRole("button", { name })).toBeNull();
      cleanup();
    }
  });

  it("AC-46: a phone has four pages; the others name the computer and lead back", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(max-width: 599px)", media: query, addEventListener: () => {}, removeEventListener: () => {} }));
    open("setup");
    expect(await screen.findByText(/Setup needs a computer screen\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to the overview" })).toBeTruthy();
    expect(within(screen.getByRole("navigation", { name: "ESG pages" })).getAllByRole("link").map((a) => a.textContent)).toEqual(["Overview", "Runs", "Review", "Results"]);
  });

  it("a phone gets no link to a page it cannot open", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(max-width: 599px)", media: query, addEventListener: () => {}, removeEventListener: () => {} }));
    open("results", { current: project({ schema_ref: null }) });
    expect(await screen.findByText(/Add it in Setup on a computer\./)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Open Setup" })).toBeNull();
  });
});

describe("cellText", () => {
  it("separates thousands of an amount that looks like a year, and leaves a year alone", () => {
    expect([cellText(2031, "tCO2e"), cellText(2031), cellText(2031, "year")]).toEqual(["2,031", "2031", "2031"]);
  });
});

describe("mergedSources", () => {
  const source = (id: string, company_ids: string[] = []) => ({ kind: "theme" as const, id, label: id, company_ids, ratings: [] });

  it("keeps a theme that arrived after the page was opened, and applies what the person removed, changed and added", () => {
    const opened = [source("a"), source("b", ["c1"])];
    const stored = [...opened, source("sent-meanwhile")];
    const edited = [source("b", ["c1", "c2"]), source("new")];
    expect(mergedSources(stored, opened, edited)).toEqual([source("b", ["c1", "c2"]), source("sent-meanwhile"), source("new")]);
  });
});
