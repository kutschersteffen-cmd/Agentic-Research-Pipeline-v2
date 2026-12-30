// Calculations in the chat (spec calculation-workbench, slice 7): the cards of a suggestion and a run, their button, the Steps and the Ask tab.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen } from "./AgentScreen";
import { TurnCard } from "../src/components/TurnCard";
import { stepsOf } from "../src/features/agent/answer";
import { askContext, suggestionsFor } from "../src/lib/askContext";
import type { AgentTurn } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const card = (over: Record<string, unknown>) => ({
  kind: "suggestion", title: "Suggest a formula", subject: "ESG: Renewable share", request: null, action_id: null, state: null, decided_by: null, note: null, link: null,
  changes: [{ label: "Formula", before: "[A] / [B] * 100", after: "Total = [A] + [C]\n[A] / Total * 100\n* 2" }], ...over,
});
const turn = (proposal: Record<string, unknown>) => ({
  turn_id: "u1", thread_id: "t1", route: "act", status: "done", question: "Use 50", standalone_question: "Use 50", reason: "r", capability: null, result: null, narrative: null,
  narrative_unverified: [], error: null, exploration_id: null, plan_id: null, desk_chat_id: null, desk_turn_id: null, refine_turn_id: null, skill: null, steps: [], earlier_reads: [],
  proposal,
}) as unknown as AgentTurn;

let stored: AgentTurn[];
let pressed: Response | (() => Response);
let calls: string[];

beforeEach(() => {
  stored = [];
  calls = [];
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollTo = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const req = input instanceof Request ? input : null;
    const key = `${req?.method ?? init.method ?? "GET"} ${new URL(req ? req.url : String(input), "http://x").pathname}`;
    calls.push(key);
    if (key === "POST /api/agent/turns/u1/propose") return typeof pressed === "function" ? pressed() : pressed;
    if (key === "GET /api/agent/turn-threads/t1") return json(stored);
    return json([]);
  }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const open = async () => {
  render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
  return screen.findByRole("table");
};

describe("a suggestion in the chat", () => {
  it("shows the formula before and after and waits for its button", async () => {
    stored = [turn(card({}))];
    await open();
    expect(screen.getByText("ESG: Renewable share")).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Now" })).toBeTruthy();
    expect(screen.getByRole("cell", { name: /Total = \[A\] \+ \[C\]/ }).textContent).toBe("Total = [A] + [C]\n[A] / Total * 100\n* 2");
    expect(screen.getByText("Save this suggestion?")).toBeTruthy();
    expect(screen.getByText(/It changes no result until a person takes it in the tab Calculations/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send for approval" })).toBeNull();
    expect(calls).not.toContain("POST /api/agent/turns/u1/propose");
  });

  it("saves on the button and then says so with a link to the calculation", async () => {
    stored = [turn(card({}))];
    pressed = json(turn(card({ state: "SAVED", link: "#/argus/projects/esg/calculations/c1" })));
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Save suggestion" }));
    const link = await screen.findByRole("link", { name: "Open in Calculations" });
    expect(link.getAttribute("href")).toBe("#/argus/projects/esg/calculations/c1");
    expect(link.parentElement!.textContent).toBe("Saved as a suggestion. Open in Calculations");
    expect(screen.queryByRole("button", { name: "Save suggestion" })).toBeNull();
  });

  it("answers an error of the calculation and keeps its button", async () => {
    stored = [turn(card({}))];
    pressed = json({ detail: "No field “Fossil energy” in this schema." }, 422);
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Save suggestion" }));
    expect((await screen.findByRole("alert")).textContent).toContain("No field “Fossil energy” in this schema.");
    expect(screen.getByRole("button", { name: "Save suggestion" })).toBeTruthy();
  });

  it("reads a run's card and what its button did, also after a reload", async () => {
    const run = card({ kind: "run", title: "Run the calculations", subject: "ESG", changes: [{ label: "Released calculations", before: null, after: "1" }] });
    stored = [turn(run)];
    await open();
    expect(screen.getByText("Run them now?")).toBeTruthy();
    expect(screen.getByText("Nothing has started yet.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Run calculations" })).toBeTruthy();
    cleanup();
    stored = [turn({ ...run, state: "ALREADY_WAITING", link: "#/argus/projects/esg/calculations" })];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    const link = await screen.findByRole("link", { name: "Open in Calculations" });
    expect(link.parentElement!.textContent).toBe("A run is already waiting. Open in Calculations");
    expect(screen.queryByRole("button", { name: "Run calculations" })).toBeNull();
  });
});

describe("a calculation described in words (slice 8)", () => {
  const line = "x".repeat(100);
  const described = (over: Record<string, unknown> = {}) => card({
    changes: [{ label: "Formula", before: null, after: "[Fossil energy] / [Total energy use] * 100" },
      { label: "Understood as", before: null, after: [1, 2, 3, 4].map((n) => `“${line}${n}” = Total energy use`).join("\n") },
      { label: "Gives", before: null, after: "0 of 3 companies in 2025" }], ...over,
  });
  const fossil = (over: Record<string, unknown> = {}) => described({
    kind: "new_field", title: "Suggest a new calculated value", subject: "ESG: Fossil share",
    changes: [{ label: "New field", before: null, after: "Fossil share, %" }, { label: "Formula", before: null, after: "[Fossil energy] / [Total energy use] * 100" }], ...over,
  });

  it("keeps the four lines of 'Understood as' as lines", async () => {
    stored = [turn(described())];
    await open();
    const cell = screen.getByRole("cell", { name: new RegExp(`“${line}1”`) });
    expect(cell.textContent!.split("\n")).toHaveLength(4);
    expect(screen.getByRole("cell", { name: "0 of 3 companies in 2025" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Save suggestion" })).toBeTruthy();
  });

  it("adds a field with its own button and says so afterwards, also in the Steps and the Ask tab", async () => {
    stored = [turn(fossil())];
    pressed = json(turn(fossil({ state: "SAVED", link: "#/argus/projects/esg/calculations/c9" })));
    await open();
    expect(screen.getByText("Add the field and save this suggestion?")).toBeTruthy();
    expect(screen.getByText("Nothing is saved yet. The next extraction also looks for this value in the reports.")).toBeTruthy();
    expect(screen.getByRole("cell", { name: "Fossil share, %" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add field and save" }));
    const link = await screen.findByRole("link", { name: "Open in Calculations" });
    expect(link.parentElement!.textContent).toBe("Field added, saved as a suggestion. Open in Calculations");
    const saved = turn(fossil({ state: "SAVED" }));
    expect(stepsOf(saved).map((x) => x.text)).toEqual(["Prepared a suggestion", "Field added, saved as a suggestion."]);
    expect(render(<TurnCard turn={saved} />).container.textContent).toContain("Field added, saved as a suggestion.");
  });

  it("leads the Ask tab to the chat for a choice between inputs", () => {
    const asked = { ...turn(card({})), status: "failed", proposal: null, error: "Which one do you mean by “the energy”? Total energy use, Grid power",
      choice: { typed: "the energy", names: ["Total energy use", "Grid power"] } } as unknown as AgentTurn;
    const { container } = render(<TurnCard turn={asked} />);
    expect(container.textContent).toContain("Which one do you mean by “the energy”? Total energy use, Grid power");
    expect(screen.getByRole("link", { name: "Choose in the chat" }).getAttribute("href")).toBe("#/agent/chat/t1");
  });
});

describe("the Steps and the Ask tab of a prepared change", () => {
  const texts = (t: AgentTurn) => stepsOf(t).map((s) => [s.text, s.detail ?? null]);

  it("names what was prepared and what the button did, with no empty step", () => {
    expect(texts(turn(card({})))).toEqual([["Prepared a suggestion", "Nothing is saved yet"]]);
    expect(texts(turn(card({ state: "SAVED" })))).toEqual([["Prepared a suggestion", null], ["Saved as a suggestion.", null]]);
    const run = card({ kind: "run", title: "Run the calculations" });
    expect(texts(turn(run))).toEqual([["Prepared a run", "Nothing has started yet"]]);
    expect(texts(turn({ ...run, state: "STARTED" }))[1]).toEqual(["The calculations are running.", null]);
    expect(texts(turn({ ...run, state: "ALREADY_WAITING" }))[1]).toEqual(["A run is already waiting.", null]);
  });

  it("shows the short form with the review link, and what the button did", () => {
    const { container, rerender } = render(<TurnCard turn={turn(card({}))} />);
    expect(container.textContent).toContain("Suggest a formula for ESG: Renewable share. Nothing is changed yet.");
    expect(screen.getByRole("link", { name: "Review the change" })).toBeTruthy();
    rerender(<TurnCard turn={turn(card({ state: "SAVED" }))} />);
    expect(container.textContent).toContain("Saved as a suggestion.");
  });

  it("keeps today's words for a change that goes to the Inbox", () => {
    const next = card({ kind: "approval", title: "Set the next step", subject: "RWE AG: Coal", request: {}, action_id: null });
    const { container, rerender } = render(<TurnCard turn={turn(next)} />);
    expect(container.textContent).toContain("Nothing is changed yet.");
    rerender(<TurnCard turn={turn({ ...next, action_id: "a1", state: "PENDING_APPROVAL" })} />);
    expect(container.textContent).toContain("It was sent for approval.");
    expect(texts(turn(next))[0]).toEqual(["Prepared the change", null]);
  });
});

describe("what the Ask tab sends from a project", () => {
  const P = "#/argus/projects/esg";
  it("holds the project on its pages and the address of the tab Calculations as far as it goes", () => {
    expect(askContext(P, "Argus").context).toEqual({ workspace: "argus", project_id: "esg" });
    expect(askContext(`${P}/calculations`, "Argus").context).toEqual({ workspace: "argus", project_id: "esg" });
    expect(askContext(`${P}/calculations/c1/co1?year=2024`, "ESG")).toMatchObject({ kind: "Project", context: { workspace: "argus", project_id: "esg", calculation_id: "c1", company_id: "co1", year: 2024 } });
    expect(askContext(`${P}/results?year=2024`, "Argus").context).toEqual({ workspace: "argus", project_id: "esg" });
  });

  it("sends no project from the list of projects and from New project", () => {
    for (const hash of ["#/argus/projects", "#/argus/projects/new"]) expect(askContext(hash, "Argus").context).toEqual({ workspace: "argus" });
  });

  it("offers two questions about calculations", () => {
    expect(suggestionsFor(askContext(P, "Argus"))).toEqual(["Which calculations are still open?", "Run the calculations"]);
  });
});
