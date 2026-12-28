// Every output of the agent can be exported (spec agent-exports): a plan, a result nobody has accepted, a chat a viewer reads, and a run.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen } from "./AgentScreen";
import { planFile } from "../src/features/agent/PlanView";
import { RunTab } from "../src/components/argus/RunPanel";
import type { Plan } from "../src/lib/plans";
import { TurnCard } from "../src/components/TurnCard";
import { buildTurnHtmlDocument, calculationFile } from "../src/lib/turnExport";
import { turn as turnOf } from "./agentTurn";
import type { Exploration, RunManifest } from "../src/types";

const PLAN = {
  id: "p1", brief: "Scope 1 for RWE and E.ON", script: "{}", dry_run: [{ seq: 1, kind: "extraction", params: { companies: ["RWE", "E.ON"] }, depends_on: null }],
  status: "draft", approved_by: null, approved_at: null, error: null, version: 1, previous_scripts: [], calls: [], created_at: "2026-12-23T10:00:00Z",
  source_ask_id: null, source_ask: null, source_exploration_id: null, source_exploration: null,
} as unknown as Plan;
const CALC = {
  id: "e1", question: "Average weight", status: "done", accepted_at: null, accepted_by: null, error: null, narrative: "The average is 4.2.", narrative_unverified: [],
  result: { average: 4.2 }, script: "x", tool_calls: [], created_at: "2026-12-23T10:00:00Z", seconds: 1,
};
const TURN = { turn_id: "u1", thread_id: "t1", route: "read", status: "done", question: "Average weight", standalone_question: "Average weight", reason: null, capability: "query_facts",
  result: { rows: [{ name: "SAP", value: 1 }] }, narrative: "SAP has 1.", narrative_unverified: [], error: null, exploration_id: null, plan_id: null, desk_chat_id: null, desk_turn_id: null,
  refine_turn_id: null, skill: null, steps: [], earlier_reads: [] };

let calculation: Record<string, unknown>;
let turn: Record<string, unknown>;
let files: { path: string; body: Record<string, unknown> }[];

beforeEach(() => {
  turn = TURN;
  calculation = CALC;
  files = [];
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollTo = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "http://x").pathname;
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    if (path.startsWith("/api/agent/turns/export/")) {
      files.push({ path, body: JSON.parse(String(init.body)) as Record<string, unknown> });
      return new Response("file");
    }
    if (path === "/api/plans/p1") return json(PLAN);
    if (path === "/api/agent/turn-threads/t1") return json([turn]);
    if (path.endsWith("/explorations/e1")) return json(calculation);
    return json([]);
  }));
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function exportWord() {
  fireEvent.click(await screen.findByRole("button", { name: "Export" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Word" }));
  await waitFor(() => expect(files).toHaveLength(1));
  expect(files[0].path).toBe("/api/agent/turns/export/docx");
  return files[0].body;
}

describe("export of the agent's outputs", () => {
  it("a draft plan: its steps, and that nobody has approved it", async () => {
    render(<AgentScreen initial={{ kind: "plan", id: "p1" }} />);
    const body = await exportWord();
    expect(body).toMatchObject({ question: PLAN.brief, checked: false, result: { steps: [{ step: 1, settings: "Companies: RWE, E.ON", state: "Planned" }] } });
    expect(body.narrative).toContain("Nobody has approved this plan yet.");
  });

  it("a plan that ran names who approved it and the run of each step", () => {
    const ran = { ...PLAN, status: "done", approved_by: "ada", calls: [{ seq: 1, status: "done", run_id: "extraction_1" }] } as unknown as Plan;
    const file = planFile(ran);
    expect(file.narrative).toContain("Approved by ada.");
    expect((file.result as unknown as { steps: { run: string }[] }).steps[0].run).toBe("extraction_1");
  });

  it("a calculation nobody has accepted says so in the file", async () => {
    turn = { ...TURN, route: "code", capability: null, result: null, narrative: null, exploration_id: "e1" };
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    const body = await exportWord();
    expect(body).toMatchObject({ checked: false, result: { average: 4.2 } });
    expect(body.narrative).toMatch(/^\*\*Not accepted\.\*\*[\s\S]*The average is 4\.2\.$/);
  });

  it("a viewer exports an answer without being able to ask", async () => {
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} canAsk={false} />);
    expect(await exportWord()).toMatchObject({ question: "Average weight", checked: true });
  });
});

describe("a calculation in the side chat", () => {
  const SIDE = turnOf({ turn_id: "u2", route: "code", capability: null, question: "Average weight", exploration_id: "e1", narrative: "The average is 4.2.", narrative_unverified: [], result: [{ name: "SAP", weight: 4.2 }] });
  const copy = () => { const writeText = vi.fn().mockResolvedValue(undefined); vi.stubGlobal("navigator", { clipboard: { writeText } }); return writeText; };

  it("says in the file and in the copy that nobody has accepted it", async () => {
    const writeText = copy();
    render(<TurnCard turn={SIDE} />);
    fireEvent.click(screen.getByRole("button", { name: "Word (.docx)" }));
    await waitFor(() => expect(files).toHaveLength(1));
    expect(files[0].body).toMatchObject({ checked: false, narrative: expect.stringMatching(/^\*\*Not accepted\.\*\*[\s\S]*4\.2\.$/) });
    fireEvent.click(screen.getByRole("button", { name: "Copy brief" }));
    await waitFor(() => expect(writeText.mock.calls[0]?.[0]).toContain("**Not accepted.**"));
  });

  it("says that a person discarded it, in the file and in the CSV", async () => {
    calculation = { ...CALC, status: "stopped", error: "Discarded by ada" };
    let name = "";
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { name = this.download; });
    render(<TurnCard turn={SIDE} />);
    fireEvent.click(screen.getByRole("button", { name: "Word (.docx)" }));
    await waitFor(() => expect(files).toHaveLength(1));
    expect(files[0].body).toMatchObject({ checked: false, narrative: "**Not accepted.** A person discarded this result.\n\nThe average is 4.2." });
    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(name).toBe("not-accepted-exploration-u2.csv"));
  });

  it("says so when the browser refuses the copy", async () => {
    vi.stubGlobal("navigator", { clipboard: { writeText: vi.fn().mockRejectedValue(new Error("NotAllowedError")) } });
    render(<TurnCard turn={SIDE} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy brief" }));
    expect((await screen.findByRole("alert")).textContent).toBe("The browser did not allow the copy. Please try again.");
    expect(screen.queryByRole("button", { name: "Copied" })).toBeNull();
  });

  it("carries no note once a person accepted it", async () => {
    calculation = { ...CALC, accepted_at: "2026-12-24T10:00:00Z", accepted_by: "ada" };
    render(<TurnCard turn={SIDE} />);
    fireEvent.click(screen.getByRole("button", { name: "Word (.docx)" }));
    await waitFor(() => expect(files).toHaveLength(1));
    expect(files[0].body).toMatchObject({ checked: true, narrative: "The average is 4.2." });
  });

  it("a copy never says that the numbers are verified before a person accepted it", () => {
    expect(buildTurnHtmlDocument(calculationFile(SIDE, null))).not.toContain("Numbers Verified");
    expect(buildTurnHtmlDocument(calculationFile(SIDE, { ...CALC, accepted_at: "2026-12-24T10:00:00Z" } as unknown as Exploration))).toContain("Numbers Verified");
    expect(buildTurnHtmlDocument(planFile(PLAN))).not.toContain("Numbers Verified");
  });

  it.each([[null, "not-accepted-exploration-u2.csv", "name,weight,accepted", "SAP,4.2,no"], ["2026-12-24T10:00:00Z", "exploration-u2.csv", "name,weight", "SAP,4.2"]])("its CSV, accepted at %s", async (accepted_at, name, head, row) => {
    calculation = { ...CALC, accepted_at };
    const saved: { name: string; blob?: Blob } = { name: "" };
    URL.createObjectURL = vi.fn((b: Blob) => { saved.blob = b; return "blob:x"; }) as typeof URL.createObjectURL;
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.name = this.download; });
    render(<TurnCard turn={SIDE} />);
    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(saved.name).toBe(name));
    const text = await new Promise<string>((done) => { const r = new FileReader(); r.onload = () => done(String(r.result)); r.readAsText(saved.blob!); });
    const lines = text.trim().split(/\r?\n/);
    expect(lines).toEqual([head, row]);
  });
});

describe("files of a run", () => {
  const run = (over: Partial<RunManifest>) => ({ run_id: "r1", run_type: "extraction", status: "completed", company_count: 2, completed_count: 2, failed_count: 0, created_at: "2026-12-23T10:00:00Z", updated_at: "2026-12-23T10:00:00Z", params: {}, ...over }) as unknown as RunManifest;

  it("offers Excel, Word, PDF and CSV for a run with a table", () => {
    render(<RunTab full skipped={false} onSkip={() => {}} run={run({})} />);
    for (const [name, url] of [["Excel", "export/xlsx"], ["Word", "export/docx"], ["PDF", "export/pdf"], ["CSV", "export.csv"]])
      expect(screen.getByRole("link", { name }).getAttribute("href")).toContain(`/api/runs/r1/${url}`);
  });

  it("offers no file for a run whose results are on a page of their own", () => {
    render(<RunTab full skipped={false} onSkip={() => {}} run={run({ run_type: "emerging_themes" } as Partial<RunManifest>)} />);
    expect(screen.queryByRole("link", { name: "Word" })).toBeNull();
    expect(screen.queryByRole("link", { name: "CSV" })).toBeNull();
  });
});
