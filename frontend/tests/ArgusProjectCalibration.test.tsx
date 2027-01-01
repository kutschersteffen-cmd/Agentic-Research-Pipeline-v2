// Argus projects extras, slice 10 (spec argus-projects-extras): the Calibration page and the workbench started from a proposal.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import type { DryRun } from "../src/lib/argusProjects";
import { ArgusProject } from "../src/pages/ArgusProject";
import type { ArgusProfileOverrides, ArgusProfileSettings, Calibration, FinalCheck, FindingsBook, Gain, Project, Proposal, Try } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const NONE = { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null } as ArgusProfileOverrides;
const STANDARD = { mode: "normal", passages_per_field: 12, batch_size: 0, send_below_score: 0.6, model: null, ocr: "auto", cost_limit_usd: 25, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null } as ArgusProfileSettings;
const NAMES: Record<string, string> = { c1: "Acme", c2: "Beta", c3: "Gamma" };
const project = (over: Partial<Project> = {}): Project => ({ project_id: "esg", name: "ESG", universe: ["c1", "c2", "c3"], document_kinds: [], settings: NONE, setup: SETUP, schema_ref: { schema_id: "esg__s", version: 1 }, source_schema_ref: null, review: { sample_pct: 5, always_review_fields: [] }, rev: 1, ...over });

const WIDEN: Proposal = { proposal_id: "cal_1.p1", kind: "widen_check", field_id: "esg__f1", sentence: "Raise the maximum from 100 to 130", evidence: ["6 failed, 5 approved"], change: { rules: { fields: { esg__f1: { check_config: { max_value: 130 } } } } } };
const ALWAYS: Proposal = { proposal_id: "cal_1.p2", kind: "always_review", field_id: "esg__f2", sentence: "Always send this field to review", evidence: ["10 decided, 4 corrected or rejected", "5 decided, 2 corrected"], change: { review: { sample_pct: 5, always_review_fields: ["esg__f2"] } } };
const calibration = (proposals: Proposal[]): Calibration => ({ calibration_id: "cal_1", status: "done", proposals, runs_read: 3 });
const SCHEMA = { schema_id: "esg__s", name: "ESG: Climate", description: "", version: 1, release_flag: true, created_at: "2026-12-21T10:00:00Z", fields: [{ field_id: "esg__f1", name: "Scope 1", unit: "t", description: "", type: "number", check_config: { max_value: 100 }, rules: [] }] };
const doneRun: DryRun = {
  workbench_id: "wb_1", status: "done",
  variants: { A: { run_id: "ra", cost_usd: 0.5, counts: { values: 3, review: 0, failed: 0 } }, B: { run_id: "rb", cost_usd: 0.75, counts: { values: 3, review: 1, failed: 0 } } },
  rows: [],
};

const OPENING: FinalCheck["openings"][number] = { opened_at: "2026-12-27T14:00:00Z", opened_by: "u1", run_id: "r1", project_rev: 1, values: 4, companies: 2, result: { found: 3, missed: 1, right: 3, wrong: 1, unchecked: 0, sure_right: 0, sure_wrong: 0, sure_unchecked: 0 } };
const GAIN: Gain = { verdict: "maybe_chance", values: 40, gained: 3, lost: 1, gained_companies: 2, more_sure_wrong: 0, chance: 0.3125, limit: 0.025, nth: 2 };

interface World { tries?: Try[]; check?: FinalCheck; book?: FindingsBook; reviewed?: number; checked?: number; dry?: DryRun; current: Project; latest: Calibration | null; started?: Calibration; job?: "failed"; me?: string; calls: { method: string; path: string; body?: any }[] }
function stub(w: World) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(req ? req.url : String(input), "http://x");
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    const raw = req && method !== "GET" ? await req.clone().text() : init?.body;
    const body = raw ? JSON.parse(String(raw)) : undefined;
    const path = url.pathname;
    w.calls.push({ method, path, body });
    if (path === "/api/me") return json({ user_id: "u1", role: w.me ?? "analyst", name: "Alice" });
    if (path === "/api/argus/projects") return json({ projects: [] });
    if (path === "/api/argus/projects/esg") return json(w.current);
    if (path === "/api/argus/projects/esg/results") return json({ year: 2025, fields: [{ field_id: "esg__f1", name: "Scope 1", unit: "t" }, { field_id: "esg__f2", name: "Scope 2", unit: "t" }], rows: Object.entries(NAMES).map(([company_id, name]) => ({ company_id, name, values: {} })) });
    if (path === "/api/argus/projects/esg/calibration" && method === "POST") return json({ calibration_id: "cal_2", status: "running" }, 202);
    if (path === "/api/argus/projects/esg/calibration/status") return json({ reviewed: w.reviewed ?? 20, needed: 20, checked: w.checked ?? 0, runs: [{ run_id: "r1", created_at: "2026-12-21T10:00:00Z", values: 40, review: 10, share_pct: 25 }] });
    if (path === "/api/argus/projects/esg/calibration/latest") return w.latest ? json(w.latest) : json({ detail: "No analysis yet." }, 404);
    if (path === "/api/argus/projects/esg/calibration/cal_2") {
      if (w.job === "failed") return json({ calibration_id: "cal_2", status: "failed", proposals: [], runs_read: 0 });
      w.latest = w.started ?? calibration([]);
      return json({ ...w.latest, calibration_id: "cal_2" });
    }
    if (path === "/api/argus/projects/esg/tries") return json({ tries: w.tries ?? [] });
    if (path === "/api/argus/projects/esg/final-check") {
      if (method === "POST") w.check = { ...w.check!, waits_for: "The newest run was checked already.", openings: [OPENING] };
      return json(w.check ?? { values: 0, companies: 0, project_rev: 1, openings: [], waits_for: "No checked value is set aside." });
    }
    if (path === "/api/argus/projects/esg/findings") return json(w.book ?? { entries: [], rules: [], updated_at: null });
    if (path === "/api/argus/projects/esg/findings/rules/rule_1") {
      w.book = { ...w.book!, rules: w.book!.rules.map((r) => ({ ...r, active: body.active })) };
      return json(w.book);
    }
    if (path === "/api/extraction/schemas/esg__s") return json(SCHEMA);
    if (path === "/api/argus/profiles") return json({ profiles: [{ name: "Standard", default: true, settings: STANDARD }] });
    if (path === "/api/argus/projects/esg/workbench" && method === "POST") return json({ workbench_id: "wb_1", status: "running" }, 202);
    if (path === "/api/argus/projects/esg/workbench/wb_1/adopt") {
      w.current = project({ rev: 2 });
      return json(w.current);
    }
    if (path === "/api/argus/projects/esg/workbench/wb_1") return json(w.dry ?? doneRun);
    return json({});
  }));
}
const world = (over: Partial<World> = {}): World => ({ current: project(), latest: null, calls: [], ...over });
const mount = (w: World, tab = "calibration", search = "") => {
  stub(w);
  return render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusProject params={["esg", tab]} search={search} /></PanelHost></QueryClientProvider>);
};

afterEach(() => {
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
  sessionStorage.clear();
});

describe("the Calibration page", () => {
  it("AC-28: a row per proposal with the field name, the sentence, the evidence and Try in workbench; nothing is posted", async () => {
    const w = world({ latest: calibration([WIDEN, ALWAYS]) });
    mount(w);
    const table = await screen.findByRole("region", { name: "Proposed rule changes" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(rows[0].textContent).toContain("Scope 1: Raise the maximum from 100 to 130");
    expect(rows[0].textContent).toContain("6 failed, 5 approved");
    expect(rows[1].textContent).toContain("Scope 2: Always send this field to review");
    expect(rows[1].textContent).toContain("10 decided, 4 corrected or rejected");
    expect(rows[1].textContent).toContain("5 decided, 2 corrected");
    expect(within(table).getAllByRole("button").map((b) => b.textContent)).toEqual(["Try in workbench", "Try in workbench"]);
    expect(screen.getByText("Read 3 runs.")).toBeTruthy();
    expect(w.calls.filter((c) => c.method !== "GET")).toHaveLength(0);
  });

  it("AC-29: Try in workbench opens the workbench with the proposal in the address", async () => {
    mount(world({ latest: calibration([WIDEN, ALWAYS]) }));
    const table = await screen.findByRole("region", { name: "Proposed rule changes" });
    fireEvent.click(within(table).getAllByRole("button", { name: "Try in workbench" })[0]);
    expect(window.location.hash).toBe("#/argus/projects/esg/workbench?proposal=cal_1.p1");
  });

  it("AC-30: without an analysis the page says so and offers Run analysis", async () => {
    mount(world());
    expect(await screen.findByText("No analysis yet.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Run analysis" }) as HTMLButtonElement).disabled).toBe(false);
    expect(within(screen.getByRole("region", { name: "Values sent to review per run" })).getByText("25 %")).toBeTruthy();
  });

  it("argus-project-screens AC-43, AC-90: below 20 reviewed values it counts them and offers no analysis; an analysis already made still shows", async () => {
    mount(world({ reviewed: 12 }));
    expect(await screen.findByText("Not enough decisions yet")).toBeTruthy();
    expect(screen.getByText("12 of 20 reviewed values")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Run analysis" })).toBeNull();
    cleanup();
    mount(world({ reviewed: 6, latest: calibration([WIDEN, ALWAYS]) }));
    expect(await screen.findAllByRole("button", { name: "Try in workbench" })).toHaveLength(2);
    expect(screen.queryByText("Not enough decisions yet")).toBeNull();
  });

  it("Run analysis starts the job, waits for it and then shows its proposals", async () => {
    const w = world({ started: calibration([WIDEN]) });
    mount(w);
    await screen.findByText("No analysis yet.");
    fireEvent.click(screen.getByRole("button", { name: "Run analysis" }));
    expect(await screen.findByText("Scope 1:")).toBeTruthy();
    expect(screen.queryByText("No analysis yet.")).toBeNull();
    expect(w.calls.filter((c) => c.method === "POST" && c.path === "/api/argus/projects/esg/calibration")).toHaveLength(1);
  });

  it("an analysis without proposals says the reviewed values give no reason", async () => {
    mount(world({ latest: calibration([]) }));
    expect(await screen.findByText(/No proposals\./)).toBeTruthy();
  });

  it("a failed job shows that it failed", async () => {
    mount(world({ job: "failed" }));
    await screen.findByText("No analysis yet.");
    fireEvent.click(screen.getByRole("button", { name: "Run analysis" }));
    expect((await screen.findByRole("alert")).textContent).toContain("The analysis failed.");
  });

  it("a viewer can read the analysis but not run it", async () => {
    mount(world({ me: "viewer", latest: calibration([WIDEN]) }));
    await screen.findByRole("region", { name: "Proposed rule changes" });
    expect(await screen.findByText("You can view this project.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Run analysis" })).toBeNull();
  });

  it("without a schema the page says so and links to Setup", async () => {
    mount(world({ current: project({ schema_ref: null }) }));
    expect(await screen.findByText(/This project has no schema yet\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open Setup" })).toBeTruthy();
  });

  it("argus-project-screens AC-30: the tabs in their order", async () => {
    mount(world({ latest: calibration([]) }));
    const nav = await screen.findByRole("navigation", { name: "ESG pages" });
    const labels = within(nav).getAllByRole("link").map((a) => a.textContent);
    expect(labels).toEqual(["Overview", "Setup", "Workbench", "Runs", "Review", "Calculations", "Results", "Calibration"]);
  });
});

describe("the workbench started from a proposal", () => {
  const choose = async (...names: string[]) => { for (const n of names) fireEvent.click(await screen.findByRole("button", { name: n })); };

  it("AC-29: the candidate shows the proposal's sentence, evidence and change in place of the own controls", async () => {
    mount(world({ latest: calibration([WIDEN, ALWAYS]) }), "workbench", "?proposal=cal_1.p1");
    expect(await screen.findByText(/Scope 1: Raise the maximum from 100 to 130/)).toBeTruthy();
    expect(screen.getByText("6 failed, 5 approved")).toBeTruthy();
    expect(screen.getByText("Scope 1: Maximum 130")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Candidate settings" })).toBeNull();
    expect(screen.getByRole("link", { name: "Use my own changes instead" }).getAttribute("href")).toBe("#/argus/projects/esg/workbench");
  });

  it("a review proposal shows the sample and the always-reviewed fields it sets", async () => {
    mount(world({ latest: calibration([WIDEN, ALWAYS]) }), "workbench", "?proposal=cal_1.p2");
    expect(await screen.findByText("Always reviewed: Scope 2")).toBeTruthy();
    expect(screen.getByText("Sample of automatically accepted values 5 %")).toBeTruthy();
  });

  it("AC-44: the dry run starts with from_proposal and no variant, and Adopt candidate adopts it", async () => {
    const w = world({ latest: calibration([WIDEN]) });
    mount(w, "workbench", "?proposal=cal_1.p1");
    await screen.findByText(/Raise the maximum from 100 to 130/);
    await choose("Acme", "Beta", "Gamma");
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    await waitFor(() => expect(w.calls.find((c) => c.method === "POST" && c.path === "/api/argus/projects/esg/workbench")?.body).toEqual({ companies: ["c1", "c2", "c3"], from_proposal: "cal_1.p1" }));
    fireEvent.click(await screen.findByRole("button", { name: "Adopt candidate" }));
    await screen.findByText(/Adopted\./);
    expect(w.calls.some((c) => c.method === "POST" && c.path === "/api/argus/projects/esg/workbench/wb_1/adopt")).toBe(true);
  });

  it("a proposal that is not in the latest analysis says so, offers the own changes and does not start a dry run", async () => {
    mount(world({ latest: calibration([WIDEN]) }), "workbench", "?proposal=cal_1.p9");
    expect((await screen.findByRole("alert")).textContent).toContain("This proposal is not in the latest analysis.");
    expect(screen.getByRole("link", { name: "use your own changes" }).getAttribute("href")).toBe("#/argus/projects/esg/workbench");
    expect(screen.queryByRole("region", { name: "Candidate settings" })).toBeNull();
    await choose("Acme", "Beta", "Gamma");
    expect((screen.getByRole("button", { name: "Run dry run" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("a dry run kept from the own controls cannot be adopted while the page shows a proposal", async () => {
    sessionStorage.setItem("arp.workbench.esg", JSON.stringify({ wid: "wb_1", chosen: ["c1", "c2", "c3"], change: {}, samplePct: "", always: [], draft: SCHEMA }));
    mount(world({ latest: calibration([WIDEN]) }), "workbench", "?proposal=cal_1.p1");
    await screen.findByText(/Raise the maximum from 100 to 130/);
    await waitFor(() => expect((screen.getByRole("button", { name: "Adopt candidate" }) as HTMLButtonElement).disabled).toBe(true));
    expect(screen.getByText("The candidate changed since this dry run. Run it again to adopt it.")).toBeTruthy();
    sessionStorage.clear();
  });

  it("without a proposal the dry run starts with its own variant as before", async () => {
    const w = world();
    mount(w, "workbench");
    await choose("Acme", "Beta", "Gamma");
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    await waitFor(() => expect(w.calls.find((c) => c.method === "POST" && c.path === "/api/argus/projects/esg/workbench")?.body).toMatchObject({ companies: ["c1", "c2", "c3"], variant: { settings: null, review: null, rules: null } }));
    expect(w.calls.some((c) => c.path.endsWith("/calibration/latest"))).toBe(false);
  });
});

describe("the project's checked values", () => {
  const tally = (over = {}) => ({ found: 0, missed: 0, right: 0, wrong: 0, unchecked: 0, sure_right: 0, sure_wrong: 0, sure_unchecked: 0, ...over });
  const measured = { run_id: "r1", companies: 2, learning: tally({ found: 9, missed: 1, right: 9, wrong: 0 }), fields: {}, causes: { unit: 1 }, cost_usd: 1, seconds: 60 };
  const UNIT: Proposal = { proposal_id: "cal_1.p1", kind: "unit_text", field_id: "esg__f1", sentence: 'Read "m" as million', evidence: ['"m": 1 checked value fits'], change: { rules: { fields: { esg__f1: { check_config: { unit_texts: { m: "million" } } } } } } };
  const WORDS: Proposal = { proposal_id: "cal_1.p2", kind: "instruction", field_id: "esg__f1", sentence: "Rows were left out.", evidence: [], change: { rules: { fields: { esg__f1: { extraction_instructions: "Every row counts." } }, object_types: { use: { search_queries: ["allocation report", "use of proceeds"] } } } } };
  const TOOLS: Proposal = { proposal_id: "cal_1.p3", kind: "tools", field_id: "", sentence: "Use PDF reader hybrid.", evidence: ["Now: found 80.0%"], change: { settings: { parser: "hybrid" } } };
  const latest: Calibration = { ...calibration([UNIT, WORDS, TOOLS]), measured, errors: [{ company: "Acme", field_id: "esg__f1", cause: "unit", expected: "5,000,000 EUR", read: "5 EURm", detail: "EURm", fix: "proposal" }] };

  it("shows what was learned from, and every error with its cause and next step", async () => {
    mount(world({ latest }));
    const table = await screen.findByRole("region", { name: "Accuracy" });
    const rows = within(table).getAllByRole("row").slice(1).map((r) => r.textContent);
    expect(rows).toEqual(["Learned from1090.0 %100.0 %0"]);
    const errors = within(screen.getByRole("region", { name: "Errors" }));
    expect(errors.getByRole("row", { name: /Acme.*5,000,000 EUR.*5 EURm.*The unit was not understood.*Proposal below/ })).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Proposed rule changes" })).getByText("Tools:")).toBeTruthy();
  });

  it("opens the source of an error that a review decision checked", async () => {
    const w = world({ latest: { ...latest, errors: [{ ...latest.errors![0], item_key: "c1:esg__f1:2024-12-31" }] } });
    mount(w);
    fireEvent.click(await screen.findByRole("button", { name: "5,000,000 EUR" }));
    await waitFor(() => expect(w.calls.some((c) => c.path.startsWith("/api/review/runs/r1/items/") && decodeURIComponent(c.path).includes("c1:esg__f1:2024-12-31"))).toBe(true));
  });

  it("allows an analysis without reviewed values and asks a model only when ticked", async () => {
    const w = world({ reviewed: 0, checked: 12 });
    mount(w);
    const box = await screen.findByRole("checkbox", { name: /ask a model/ });
    fireEvent.click(box);
    fireEvent.click(screen.getByRole("button", { name: "Run analysis" }));
    await waitFor(() => expect(w.calls.find((c) => c.method === "POST")?.body).toEqual({ wording: true }));
  });

  it("the workbench says in words what each kind of proposal changes", async () => {
    for (const [p, lines] of [[UNIT, ['"m" means million: Scope 1']], [WORDS, ["Scope 1, instruction: Every row counts.", "Search for: allocation report; use of proceeds"]], [TOOLS, [/^PDF reader: /]]] as const) {
      mount(world({ latest }), "workbench", `proposal=${p.proposal_id}`);
      for (const line of lines) expect(await screen.findByText(line)).toBeTruthy();
      cleanup();
    }
  });

  it("a dry run shows what each variant found and got right", async () => {
    const v = doneRun.variants;
    const dry: DryRun = { ...doneRun, variants: { A: { ...v.A, measured }, B: { ...v.B, measured: { ...measured, learning: tally({ found: 10, right: 10 }) } } } };
    sessionStorage.setItem("arp.workbench.esg", JSON.stringify({ wid: "wb_1", chosen: ["c1", "c2", "c3"], change: {}, samplePct: "", always: [], draft: null }));
    mount(world({ dry }), "workbench");
    const table = await screen.findByRole("region", { name: "Cost and counts" });
    expect(within(table).getAllByRole("row").map((r) => r.textContent).slice(1)).toEqual(["Current$0.5030090.0 %100.0 %", "Candidate$0.75310100.0 %100.0 %"]);
  });
});

describe("the memory of the calibration", () => {
  const TRY: Try = { workbench_id: "wb_9", started_at: "2026-12-26T10:00:00Z", started_by: "u1", status: "done", kind: "instruction", field_id: "esg__f1", expected: "Rows were left out.", change: { rules: { fields: { esg__f1: { extraction_instructions: "Every row counts." } } } }, companies: 3, gain: GAIN, review_only: false, adopted_at: null, adopted_by: null };

  it("lists every try with its result and opens what it changed in the panel", async () => {
    mount(world({ tries: [TRY, { ...TRY, workbench_id: "wb_8", kind: null, field_id: null, expected: null, change: {}, gain: null, status: "failed" }] }));
    const table = await screen.findByRole("region", { name: "Tries" });
    expect(await within(table).findByRole("row", { name: /Scope 1: new instruction.*Rows were left out\..*Could be chance.*3 more right, 1 fewer.*No/ })).toBeTruthy();
    expect(within(table).getByRole("row", { name: /Own change, not recorded.*Failed/ })).toBeTruthy();
    fireEvent.click(within(table).getByRole("button", { name: "Scope 1: new instruction" }));
    expect(await screen.findByText("Scope 1, instruction: Every row counts.")).toBeTruthy();
    expect(screen.getByText(/in 31\.3 % of cases\. The limit is 2\.5 %, because this is try 2/)).toBeTruthy();
  });

  it("a try that only changed the review rules says so instead of a verdict", async () => {
    mount(world({ tries: [{ ...TRY, kind: "always_review", change: ALWAYS.change, gain: null, review_only: true }] }));
    expect(within(await screen.findByRole("region", { name: "Tries" })).getByRole("row", { name: /always reviewed.*Review rules only/ })).toBeTruthy();
  });

  it.each([[3, 0, "Adopt candidate"], [0, 3, "Adopt anyway"]])("a dry run of review rules alone says what reaches a person (%i to %i wrong values unseen)", async (now, next, button) => {
    sessionStorage.setItem("arp.workbench.esg", JSON.stringify({ wid: "wb_1", chosen: ["c1", "c2", "c3"], change: {}, samplePct: "", always: [], draft: null }));
    const measured = (sure_wrong: number) => ({ run_id: "r", companies: 3, learning: { ...OPENING.result, sure_wrong }, fields: {}, causes: {}, cost_usd: 0, seconds: 0, reused_answers: false });
    const { A, B } = doneRun.variants;
    mount(world({ dry: { ...doneRun, gain: null, review_only: true, variants: { A: { ...A, measured: measured(now) }, B: { ...B, measured: measured(next) } } } }), "workbench");
    expect(await screen.findByRole("heading", { name: "What changes in the review?" })).toBeTruthy();
    expect(screen.getByText(`Values that go to a person: 1, now 0. Wrong values no person would see: ${next}, now ${now}.`)).toBeTruthy();
    expect(screen.queryByText("Is it really better?")).toBeNull();
    expect(screen.getByRole("button", { name: button })).toBeTruthy();
  });

  it("keeps the final check closed until a person confirms", async () => {
    const w = world({ check: { values: 4, companies: 2, project_rev: 1, openings: [], waits_for: null } });
    mount(w);
    fireEvent.click(await screen.findByRole("button", { name: "Open final check" }));
    expect(w.calls.some((c) => c.method === "POST")).toBe(false);
    expect(screen.queryByText("75.0 %")).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Open" }));
    const table = await screen.findByRole("region", { name: "Openings of the final check" });
    expect(within(table).getAllByText("75.0 %")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: /final check|Open again/ })).toBeNull();
  });

  it("a dry run whose lead may be luck says so and offers Adopt anyway", async () => {
    sessionStorage.setItem("arp.workbench.esg", JSON.stringify({ wid: "wb_1", chosen: ["c1", "c2", "c3"], change: {}, samplePct: "", always: [], draft: null }));
    mount(world({ dry: { ...doneRun, gain: GAIN } }), "workbench");
    expect(await screen.findByRole("heading", { name: "Is it really better?" })).toBeTruthy();
    expect(screen.getByText("Could be chance.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Adopt anyway" })).toBeTruthy();
  });
});

describe("the findings book", () => {
  const kind = (over: Partial<FindingsBook["entries"][number]>): FindingsBook["entries"][number] =>
    ({ field_id: "esg__f1", cause: "wrong_value", strategy: "Find a word", state: "learned", cases: [], open: 1, settled: 0, first_seen: "2026-12-26T00:00:00Z", ...over });
  const BOOK: FindingsBook = {
    entries: [kind({}), kind({ field_id: "esg__f2", cause: "value_missed", state: "person", open: 2, settled: 3 })],
    rules: [{ rule_id: "rule_1", kind: "stop_word", word: "cumulative", on: "esg__f1", source: "f1", cases: [], active: true, learned_at: "2026-12-26T00:00:00Z", helped: 4, fired_wrongly: 1 }],
    open_cases: 3, settled_cases: 3, open_figures: 2, late_figures: 1,
    special_cases: [{ kind: "unknown", name: "unknown", by_rule: 0, to_person: 2 }, { kind: "unit", name: "a unit or currency to convert", by_rule: 5, to_person: 1 }], updated_at: "2026-12-26T00:00:00Z",
  };

  it("lists what the critical review found open in the schema, and nothing without it", async () => {
    mount(world({ latest: calibration([]), book: { ...BOOK, schema_notes: [{ field_id: "esg__f1", text: "Gross or net is not said.", values: 3 }] } }));
    const [, row] = within(await screen.findByRole("region", { name: "Open in the schema" })).getAllByRole("row");
    await waitFor(() => expect(row.textContent).toBe("Scope 13Gross or net is not said."));
    cleanup();
    mount(world({ latest: calibration([]), book: BOOK }));
    await screen.findByRole("region", { name: "Findings book" });
    expect(screen.queryByText("Open in the schema")).toBeNull();
  });

  it("says what is open, marks what needs a person and lets one turn a learned rule off", async () => {
    const w = world({ latest: calibration([]), book: BOOK });
    mount(w);
    const book = await screen.findByRole("region", { name: "Findings book" });
    expect(book.textContent).toContain("3 checked values are open, 3 settled. 2 printed figures have no agreed explanation yet. 1 value was found only when ARP asked again.");
    expect(book.textContent).toContain("Special cases: 5 settled by a rule, 3 for a person, 2 of these of an unknown kind.");
    const kinds = within(within(book).getByRole("region", { name: "Kinds of error" })).getAllByRole("row");
    expect(kinds[1].textContent).toContain("Rule learned, holds from the next run");
    expect(within(kinds[1]).getByText(/Rule learned/).closest("[data-need]")).toBeNull();
    expect(within(kinds[2]).getByText("A person has to decide").closest("[data-need]")).not.toBeNull();
    expect(kinds[2].textContent).toContain("2 of 5");
    await within(book).findByText('Scope 1: a value beside "cumulative" waits for a person');
    fireEvent.click(within(book).getByRole("button", { name: "Turn off" }));
    await within(book).findByRole("button", { name: "Turn on" });
    expect(w.calls.find((c) => c.method === "PUT")?.body).toEqual({ active: false });
  });

  it("is not shown before an analysis wrote it", async () => {
    mount(world({ latest: calibration([]) }));
    await screen.findByText(/No proposals/);
    expect(screen.queryByRole("region", { name: "Findings book" })).toBeNull();
  });
});
