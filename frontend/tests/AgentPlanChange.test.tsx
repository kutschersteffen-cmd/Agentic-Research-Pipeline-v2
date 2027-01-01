// Agent ARP: a person changes a draft plan in the chat box, in words. The stored steps can still be edited by hand.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen } from "./AgentScreen";
import { answerWrites, never, pressUnanswered } from "./noAnswer";

const PLAN = {
  id: "p1", brief: "Scope 1 for RWE and E.ON", script: '{"steps": []}', dry_run: [{ seq: 1, kind: "extraction", params: { companies: ["RWE", "E.ON"] }, depends_on: null }],
  status: "draft", approved_by: null, approved_at: null, error: null, version: 1, previous_scripts: [], calls: [], created_at: "2026-12-23T10:00:00Z",
  source_ask_id: null, source_ask: null, source_exploration_id: null, source_exploration: null,
};
const changed = (instruction: string) => ({ ...PLAN, version: 2, dry_run: [{ ...PLAN.dry_run[0], params: { companies: ["RWE", "E.ON", "BASF"] } }],
  previous_scripts: [{ version: 1, script: PLAN.script, error: null, instruction, replanned_at: "2026-12-23T10:01:00Z", replanned_by: "ada" }] });

let plan: unknown;
let refuse: boolean;
let sent: { path: string; body: unknown }[];

beforeEach(() => {
  plan = PLAN;
  refuse = false;
  sent = [];
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollTo = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const req = input instanceof Request ? input : null;
    const path = new URL(req ? req.url : String(input), "http://x").pathname;
    const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (path === "/api/plans/p1/revise") {
      const body = JSON.parse(String(init.body)) as { instruction: string };
      sent.push({ path, body });
      if (refuse) return answer({ detail: "The steps stayed the same. Describe the change in other words." }, 422);
      plan = changed(body.instruction);
      return answer(plan);
    }
    return answer(path === "/api/plans/p1" ? plan : []);
  }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const type = (text: string) => fireEvent.change(screen.getByRole("textbox", { name: "Change to the plan" }), { target: { value: text } });
async function startChange() {
  render(<AgentScreen initial={{ kind: "plan", id: "p1" }} />);
  fireEvent.click(await screen.findByRole("button", { name: "Change steps" }));
}

it("sends the change from the chat box, shows the new steps and asks for the approval again", async () => {
  await startChange();
  expect(screen.queryByRole("button", { name: "Approve and run" })).toBeNull();
  expect(within(screen.getByRole("tabpanel", { name: "Steps" })).getByText("You are changing the steps")).toBeTruthy();
  type("also include BASF");
  fireEvent.click(screen.getByRole("button", { name: "Change plan" }));
  await screen.findByText("ARP changed the steps as you asked: “also include BASF”. Please check them again.");
  expect(sent).toEqual([{ path: "/api/plans/p1/revise", body: { instruction: "also include BASF" } }]);
  expect(screen.getByText(/RWE, E\.ON, BASF/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Approve and run" })).toBeTruthy();
  expect(screen.getByRole("textbox", { name: "Research brief" })).toHaveProperty("value", "");
});

it("keeps the words and the steps when the change does not work", async () => {
  refuse = true;
  await startChange();
  type("make it nicer");
  fireEvent.click(screen.getByRole("button", { name: "Change plan" }));
  expect((await screen.findByRole("alert")).textContent).toContain("The steps stayed the same.");
  await waitFor(() => expect(screen.getByRole("textbox", { name: "Change to the plan" })).toHaveProperty("value", "make it nicer"));
  expect(screen.getByText("What should be different?")).toBeTruthy();
});

it("offers the stored steps for editing, and Cancel returns to the approval", async () => {
  await startChange();
  fireEvent.click(screen.getByRole("button", { name: "Edit the stored steps" }));
  const editor = screen.getByRole("textbox", { name: "Steps as ARP stores them" });
  expect(editor).toHaveProperty("value", PLAN.script);
  expect(document.activeElement).toBe(editor);
  expect(screen.getByRole("textbox", { name: "Change to the plan" })).toHaveProperty("disabled", true); // saving the steps would undo a change made in words
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Change to the plan" }));
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("button", { name: "Approve and run" })).toBeTruthy();
});

it("says so when a change fails after the person opened a new chat", async () => {
  refuse = true;
  await startChange();
  type("make it nicer");
  fireEvent.click(screen.getByRole("button", { name: "Change plan" }));
  fireEvent.click(screen.getByRole("link", { name: "New chat" }));
  expect((await screen.findByRole("alert")).textContent).toContain("The plan was not changed as “make it nicer”: The steps stayed the same.");
  expect(screen.getByRole("textbox", { name: "Question" })).toHaveProperty("value", "");
});

it("says after 30 s that the approval of a plan got no answer (spec recheck-findings, AC-13)", async () => {
  render(<AgentScreen initial={{ kind: "plan", id: "p1" }} />);
  await screen.findByRole("button", { name: "Approve and run" });
  answerWrites(/approve$/, never);
  await pressUnanswered(() => screen.getByRole("button", { name: "Approve and run" }));
});
