// Agent ARP: task files and what a plan drafted from one shows (spec task-files, slice 2).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { gapText, reviewHref, type CompanyGap, type PlanCall } from "../src/lib/plans";
import { AgentScreen } from "./AgentScreen";
import { renderWithQuery as render } from "./withQuery";

const TASK = { task_id: "task_1", name: "Collect climate data", version: 1, steps: 4, uploaded_by: "ana", uploaded_at: "2027-01-01T10:00:00Z", plan_id: null, plan_status: null };
const call = (seq: number, kind: string, more: object) => ({ seq, kind, params: { project_id: "esg" }, status: "done", run_id: null, result_ref: null, ...more });
const PLAN = {
  id: "p1", brief: TASK.name, script: '{"steps": []}', version: 1, previous_scripts: [], calls: [], created_at: "2027-01-01T10:00:00Z", status: "draft",
  dry_run: [{ seq: 1, kind: "read_reports", params: { project_id: "esg", scope: "new" }, depends_on: null }, { seq: 2, kind: "list_gaps", params: { project_id: "esg" }, depends_on: null }],
  approved_by: null, approved_at: null, error: null, source_ask_id: null, source_ask: null, source_exploration_id: null, source_exploration: null,
  task: { task_id: "task_1", name: TASK.name, version: 2, file_steps: [
    { number: 1, text: "Read the new reports.", who: "arp", plan_steps: ["r"], note: "Reads ESG." }, { number: 2, text: "Decide.", who: "person", plan_steps: [], note: "Your review." },
    { number: 3, text: "List what is missing.", who: "arp", plan_steps: ["g"], note: "Per company." }, { number: 4, text: "Ask colleagues.", who: "missing", plan_steps: [], note: "No requests." }] },
};
const gap = (more: Partial<CompanyGap>): CompanyGap => ({ company_id: "c", company: "Alpha", state: "read", waiting: 0, not_approved: 0, nothing_found: 0, not_disclosed: 0, ...more });
const scope = (n: number, cost: number | null) => ({ companies: Array.from({ length: n }, (_, i) => ({ company_id: `${i}`, name: `C${i}` })), documents: n, expected_cost_usd: cost });

let tasks: object[];
let plan: object;
let refuse: boolean;
let sent: [string, unknown][];

beforeEach(() => {
  [tasks, plan, refuse, sent] = [[TASK], PLAN, false, []];
  window.location.hash = "";
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollTo = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(req ? req.url : String(input), "http://x");
    const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (req?.method === "POST") {
      sent.push([url.pathname, await req.clone().json().catch(() => null)]);
      if (refuse) return answer({ detail: 'The file needs a heading "Steps".' }, 422);
      if (url.pathname.endsWith("/plan")) return answer(PLAN, 201);
      tasks = url.pathname.endsWith("/versions") ? [{ ...TASK, version: 2, steps: 5 }] : [{ ...TASK, task_id: "task_2", name: "Collect pay data" }, ...tasks];
      return answer({}, 201);
    }
    if (url.pathname === "/api/tasks") return answer(tasks);
    if (url.pathname === "/api/tasks/task_1") return answer({ ...TASK, version: Number(url.searchParams.get("version") ?? 3), steps: [], text: "# Collect climate data" });
    if (url.pathname === "/api/plans/p1") return answer(plan);
    if (url.pathname === "/api/argus/projects") return answer({ projects: [{ project_id: "esg", name: "ESG" }] });
    if (url.pathname === "/api/argus/projects/esg/run-plan") return answer({ blocked: [], scopes: { new: scope(2, null), all: scope(1, 4.2), failed: scope(0, 0) } });
    return answer([]);
  }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const page = (search = "?mode=tasks", canAsk = true) => render(<AgentScreen search={search} canAsk={canAsk} />);
const file = new File(["# Collect pay data"], "task.md");
const choose = (label: string) => fireEvent.change(screen.getByLabelText(label, { selector: "input" }), { target: { files: [file] } });
const row = async (name: string) => within((await screen.findByRole("link", { name })).closest("tr")!);

it("lists the tasks, takes a new file and a new version, and has no chat box", async () => {
  page();
  expect((await row(TASK.name)).getAllByRole("cell").slice(1, 5).map((c) => c.textContent)).toEqual(["1", "4", "1 Jan 2027, ana", "–"]);
  expect(screen.getByRole("link", { name: "Tasks" }).getAttribute("aria-current")).toBe("page");
  expect(screen.queryByRole("textbox")).toBeNull();
  choose("Upload a task file");
  await row("Collect pay data");
  fireEvent.change((await row(TASK.name)).getByLabelText("New version", { selector: "input" }), { target: { files: [file] } });
  await waitFor(async () => expect((await row(TASK.name)).getAllByRole("cell").slice(1, 3).map((c) => c.textContent)).toEqual(["2", "5"]));
  expect(sent).toEqual([["/api/tasks", { text: "# Collect pay data" }], ["/api/tasks/task_1/versions", { text: "# Collect pay data" }]]);
});

it("drafts a plan from a task and opens it", async () => {
  page();
  fireEvent.click((await row(TASK.name)).getByRole("button", { name: "Draft a plan" }));
  await waitFor(() => expect(window.location.hash).toBe("#/agent/p1"));
  expect(sent[0][0]).toBe("/api/tasks/task_1/plan");
});

it("says why a file was refused and keeps the list", async () => {  // AC-48
  refuse = true;
  page();
  await row(TASK.name);
  choose("Upload a task file");
  expect((await screen.findByRole("alert")).textContent).toContain('The file needs a heading "Steps"');
  expect(screen.getAllByRole("row")).toHaveLength(2);
});

it("refuses a file that is not UTF-8 and sends nothing", async () => {
  page();
  await row(TASK.name);
  const windows = new File([new Uint8Array([0x23, 0x20, 0x66, 0xfc, 0x72])], "task.txt"); // "# für" in Windows-1252
  fireEvent.change(screen.getByLabelText("Upload a task file", { selector: "input" }), { target: { files: [windows] } });
  expect((await screen.findByRole("alert")).textContent).toContain("not saved as UTF-8");
  expect(sent).toEqual([]);
});

it("says what to do without a task, and a viewer only reads", async () => {  // AC-46, AC-47
  tasks = [];
  const empty = page();
  await screen.findByText("No task yet. Upload a file that describes one.");
  empty.unmount();
  tasks = [TASK];
  page("?mode=tasks", false);
  await row(TASK.name);
  for (const name of ["Upload a task file", "Draft a plan", "New version"]) expect(screen.queryByRole("button", { name })).toBeNull();
});

it("shows the text of the version in the address", async () => {
  page("?mode=tasks&id=task_1&version=2");
  expect((await screen.findByText(/^Version 2, uploaded/)).textContent).toBe("Version 2, uploaded 1 Jan 2027 by ana");
  expect(screen.getByText("# Collect climate data")).toBeTruthy();
});

it("a draft from a task says who does each step and what it will read", async () => {  // AC-45
  render(<AgentScreen initial={{ kind: "plan", id: "p1" }} />);
  const table = within(await screen.findByRole("region", { name: "Steps of the file" }));
  expect(table.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell")[2].textContent)).toEqual(["ARP", "You", "ARP", "Not possible yet"]);
  expect(table.getByRole("cell", { name: "You" }).className).toBe("ag-who-person");
  expect(screen.getByRole("link", { name: "From the task: Collect climate data, version 2" }).getAttribute("href")).toBe("#/agent?mode=tasks&id=task_1&version=2");
  await screen.findByText(/ESG: 2 companies, 2 documents, cost unknown/);
});

it("says the cost of reading everything again", async () => {
  plan = { ...PLAN, task: null, dry_run: [{ ...PLAN.dry_run[0], params: { project_id: "esg", scope: "all" } }] };
  render(<AgentScreen initial={{ kind: "plan", id: "p1" }} />);
  await screen.findByText(/ESG, all companies again: 1 company, 1 document, about \$4\.20/);
  expect(screen.queryByText("Steps of the file")).toBeNull();
});

it("a finished plan shows what is ready and what is missing", async () => {
  const result = { project_id: "esg", year: 2025, ready: 1, gaps: [gap({ not_approved: 1 }), gap({ company_id: "d", company: "Gamma", state: "no_report" })] };
  plan = { ...PLAN, status: "done", calls: [call(1, "read_reports", {}), call(2, "list_gaps", { result })] };
  const done = render(<AgentScreen initial={{ kind: "plan", id: "p1" }} />);
  await screen.findByText("1 value ready to hand over");
  expect(screen.getByRole("link", { name: "Open the hand-over" }).getAttribute("href")).toBe("#/argus/projects/esg/results/handover");
  const rows = within(screen.getByRole("region", { name: "What is missing" })).getAllByRole("row").slice(1);
  expect(rows.map((r) => r.textContent)).toEqual(["Alpha1 value accepted by ARP, not yet approved by a person", "GammaNo report found"]);
  expect(screen.getByRole("cell", { name: "You" }).className).toBe(""); // nothing waits for the person any more
  expect(screen.queryByText(/cost unknown/)).toBeNull();
  done.unmount();
  plan = { ...PLAN, status: "done", calls: [call(2, "list_gaps", { result: { ...result, gaps: [] } })] };
  render(<AgentScreen initial={{ kind: "plan", id: "p1" }} />);
  await screen.findByText("Nothing is missing.");
});

it("says in words why a company is on the list", () => {
  expect(gapText(gap({ state: "not_read" }))).toBe("Report not read yet");
  expect(gapText(gap({ waiting: 2, not_disclosed: 2, nothing_found: 1 }))).toBe("2 values waiting for a decision. 2 fields not in the report, confirmed. 1 field: nothing found");
});

it("a step that waits links to the review of its run", () => {
  expect(reviewHref(call(1, "read_reports", { status: "awaiting_review", run_id: "extraction_1" }) as PlanCall)).toBe("#/review/extraction/extraction_1");
});
