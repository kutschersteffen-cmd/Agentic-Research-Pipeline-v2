// Every output of the agent can be exported (spec agent-exports): a plan, a result nobody has accepted, a chat a viewer reads, and a run.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen } from "./AgentScreen";
import { planFile } from "../src/features/agent/PlanView";
import { RunTab } from "../src/components/argus/RunPanel";
import type { Plan } from "../src/lib/plans";
import type { RunManifest } from "../src/types";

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

let turn: Record<string, unknown>;
let files: { path: string; body: Record<string, unknown> }[];

beforeEach(() => {
  turn = TURN;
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
    if (path.endsWith("/explorations/e1")) return json(CALC);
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
