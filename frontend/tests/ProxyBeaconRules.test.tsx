// voting-rules-engine slice 2: the Rules view of the policy screen, against a mocked API.
import { cloneElement, type ReactElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import { checkedByRules, conditionText, usedParameters } from "../src/features/stewardiq/proxybeacon/guidelines";
import { policiesApi } from "../src/features/stewardiq/proxybeacon/policies";
import { votesApi, type Guidelines, type Rule } from "../src/features/stewardiq/proxybeacon/votes";
import { canLeave } from "../src/lib/leaveGuard";
import { PanelShowContext, PanelShownContext } from "../src/lib/contextPanel";
import { WithPanel } from "./panelHarness";

HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); }; // jsdom has none

const ATTENDANCE: Rule = {
  rule_id: "board.attendance", issue_id: "board.attendance", level: "house", kinds: ["director_election"], roles: [],
  fires_if: { fact: "attendance_pct", op: "<", value: { param: "min_attendance_pct" } }, result: "against", on_missing: "refer", rationale: "Attend.",
};
const STARTER: Guidelines = {
  positions: [
    { issue_id: "board.attendance", action: "against", vote_target: "director_election", parameters: { min_attendance_pct: 75 }, rationale: "Attend." },
    { issue_id: "board.overboarding", action: "against", vote_target: "director_election", parameters: { max_mandates_non_executive: 5 }, rationale: "Seats." },
  ],
  rules: [
    ATTENDANCE,
    { rule_id: "board.overboarding", issue_id: "board.overboarding", level: "house", kinds: ["director_election"], roles: [], markets: ["US"], result: "against",
      when: { fact: "is_executive", op: "is_not_true" }, fires_if: { all: [{ fact: "mandates", op: ">", value: 5 }, { any: [{ fact: "attendance_pct", op: "<", value: 80 }] }] } },
  ],
  tests: [
    { rule_id: "board.attendance", name: "fires", facts: { attendance_pct: 74 }, expect: "fired" },
    { rule_id: "board.attendance", name: "passes", facts: { attendance_pct: 75 }, expect: "passed" },
    { rule_id: "board.attendance", name: "missing", facts: {}, expect: "missing" },
  ],
};
const FACTS = [
  { key: "attendance_pct", type: "number", level: "director", unit: "%", period_field: null, sources: ["DEF 14A"] },
  { key: "mandates", type: "number", level: "director", unit: null, period_field: null, sources: ["DEF 14A"] },
  { key: "is_executive", type: "bool", level: "director", unit: null, period_field: null, sources: ["DEF 14A"] },
  { key: "item_text", type: "text", level: "company", unit: null, period_field: null, sources: ["ballot"] },
];
const VERSIONS = [{ version: 0, note: "", created_by: "system", created_at: null }, { version: 1, note: "", created_by: "analyst1", created_at: "2025-05-01T00:00:00Z" }];
const NONE = { active_version: 0, active: { positions: STARTER.positions }, versions: [VERSIONS[0]], activations: [] };
const WITH = { active_version: 1, active: STARTER, versions: VERSIONS, activations: [{ version: 1, approved_by: "approver1", approved_at: "2025-05-02T00:00:00Z" }] };
const ME = { user_id: "analyst1", name: "analyst1", role: "analyst" as const };
const CHECK = {
  errors: [], warnings: [], untested: [],
  tests: STARTER.tests!.map((t) => ({ rule_id: t.rule_id, name: t.name, expect: t.expect, got: t.expect, ok: true })),
};

function mount(stored: object = NONE, as: { user_id: string; name: string; role: "viewer" | "analyst" | "approver" } = ME, withRules = false, shell?: ReactElement, tab = "tests") {
  vi.spyOn(reviewer, "useMe").mockReturnValue(as);
  vi.spyOn(votesApi, "meetings").mockResolvedValue([]);
  vi.spyOn(votesApi, "providers").mockResolvedValue([]);
  vi.spyOn(votesApi, "policy").mockResolvedValue(stored as never);
  vi.spyOn(votesApi, "catalogue").mockResolvedValue({ categories: ["board"], issues: [
    { issue_id: "board.attendance", category: "board", title: "Attendance" }, { issue_id: "board.overboarding", category: "board", title: "Overboarding" }] });
  vi.spyOn(votesApi, "rulesFacts").mockResolvedValue(FACTS as never);
  vi.spyOn(votesApi, "newestWithRules").mockResolvedValue(withRules ? { version: 1, content: STARTER } : null);
  vi.spyOn(votesApi, "version").mockResolvedValue(STARTER);
  vi.spyOn(votesApi, "rulesStarter").mockResolvedValue(STARTER);
  vi.spyOn(votesApi, "rulesCheck").mockResolvedValue(CHECK as never);
  const page = <WithPanel><ProxyBeacon sub="policy" search={`?tab=${tab}`} /></WithPanel>;
  return render(<QueryClientProvider client={createQueryClient()}><MemoryRouter>{shell ? cloneElement(shell, {}, page) : page}</MemoryRouter></QueryClientProvider>);
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
const open = async () => { await screen.findByRole("navigation", { name: "Voting Policy Engine" }); };
const panel = () => screen.getByLabelText("Panel");
const pickRule = async (id: string) => { fireEvent.click(await screen.findByRole("button", { name: id })); };

describe("rule helpers", () => {
  it("words a condition, lists the parameters rules read and the positions they check", () => {
    expect(conditionText(ATTENDANCE.fires_if)).toBe("attendance_pct is below parameter min_attendance_pct");
    expect(conditionText(STARTER.rules![1].fires_if)).toBe("mandates is above 5 and (attendance_pct is below 80)");
    expect(conditionText({ fact: "item_text", op: "contains_any", value: ["a", "b"] })).toBe("item_text contains any of a, b");
    expect(conditionText(null)).toBe("always");
    expect([...usedParameters(STARTER.rules!)]).toEqual(["board.attendance.min_attendance_pct"]);
    expect([...checkedByRules([...STARTER.rules!, { ...ATTENDANCE, issue_id: "x", level: "constraint" }])]).toEqual(["board.attendance", "board.overboarding"]);
  });
});

describe("Rules view", () => {
  it("starts from the draft rules, edits one rule, runs its tests and saves a version", async () => {
    const saveVersion = vi.spyOn(votesApi, "saveVersion").mockResolvedValue({ version: 1 });
    mount();
    await open();
    expect(await screen.findByText("No version has rules yet.", { exact: false })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Start from the draft rules" }));
    await pickRule("board.attendance");
    expect(screen.getByText("attendance_pct is below parameter min_attendance_pct", { selector: "td" })).toBeTruthy();
    fireEvent.change(within(panel()).getByLabelText("On missing"), { target: { value: "against" } });
    fireEvent.click(within(panel()).getByRole("button", { name: "Run tests" }));
    expect(await within(panel()).findByText("3 of 3 tests pass")).toBeTruthy();
    expect(screen.getAllByText("3/3").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Save as version" }));
    await waitFor(() => expect(saveVersion).toHaveBeenCalled());
    expect(saveVersion.mock.calls[0][0].rules![0].on_missing).toBe("against");
  });

  it("saves the rules of an own policy from the version that is open, so that the server can refuse an outdated one", async () => {
    const save = vi.spyOn(policiesApi, "save").mockRejectedValue(new Error("409: Version 3 of this policy was saved after you opened version 1"));
    mount(NONE, ME, true);
    vi.spyOn(votesApi, "newestWithRules").mockResolvedValue({ version: 1, content: { ...STARTER, name: "Strict board" } });
    await open();
    await pickRule("board.attendance");
    fireEvent.change(within(panel()).getByLabelText("On missing"), { target: { value: "against" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as version" }));
    expect(await screen.findByText(/Version 3 of this policy was saved/)).toBeTruthy();
    expect(save.mock.calls[0][0]).toMatchObject({ name: "Strict board", from_version: 1, limits: {} });
  });

  it("shows a viewer the newest version with rules, read-only", async () => {
    mount(WITH, { user_id: "viewer1", name: "viewer1", role: "viewer" }, true);
    await open();
    await pickRule("board.attendance");
    expect((within(panel()).getByLabelText("On missing") as HTMLSelectElement).closest("fieldset")!.disabled).toBe(true);
    for (const name of ["Save as version", "New rule", "Copy rule", "Delete rule", "Add test"]) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("creates, copies, renames and deletes a rule, with its tests following", async () => {
    mount(WITH, ME, true);
    await open();
    await pickRule("board.attendance");
    fireEvent.click(within(panel()).getByRole("button", { name: "Copy rule" }));
    expect(await screen.findByRole("button", { name: "board.attendance.copy" })).toBeTruthy();
    fireEvent.change(within(panel()).getByLabelText("Rule id"), { target: { value: "board.attendance.two" } });
    fireEvent.blur(within(panel()).getByLabelText("Rule id"));
    expect(await screen.findByRole("button", { name: "board.attendance.two" })).toBeTruthy();
    expect(within(panel()).getAllByLabelText("Test name")).toHaveLength(3);
    fireEvent.click(within(panel()).getByRole("button", { name: "Delete rule" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "board.attendance.two" })).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "New rule" }));
    expect(await screen.findByRole("button", { name: "new.rule" })).toBeTruthy();
    expect(within(panel()).getByText("Always fires")).toBeTruthy();
  });

  it("edits conditions: fact, operator, parameter, groups and a test", async () => {
    mount(WITH, ME, true);
    await open();
    await pickRule("board.overboarding");
    const fires = within(panel()).getByLabelText("Fires when");
    fireEvent.change(within(fires).getAllByLabelText("Operator")[0], { target: { value: ">=" } });
    expect(await screen.findByText("mandates is at least 5 and (attendance_pct is below 80)", { selector: "td", exact: false })).toBeTruthy();
    fireEvent.change(within(fires).getAllByLabelText("Value from")[0], { target: { value: "param" } });
    fireEvent.change(within(fires).getAllByLabelText("Parameter")[0], { target: { value: "max_mandates_non_executive" } });
    expect(await screen.findByText("mandates is at least parameter max_mandates_non_executive and (attendance_pct is below 80)", { selector: "td", exact: false })).toBeTruthy();
    fireEvent.change(within(fires).getAllByLabelText("Fact")[0], { target: { value: "is_executive" } });
    fireEvent.change(within(fires).getAllByLabelText("Operator")[0], { target: { value: "is_not_true" } });
    fireEvent.click(within(fires).getAllByRole("button", { name: "Remove condition" })[1]);
    fireEvent.click(within(fires).getByRole("button", { name: "Remove group" }));
    fireEvent.click(within(fires).getByRole("button", { name: "Add condition" }));
    fireEvent.click(within(fires).getByRole("button", { name: "Remove all conditions" }));
    expect(await within(panel()).findByText("Always fires")).toBeTruthy();
    fireEvent.click(within(panel()).getByRole("button", { name: "Add test" }));
    fireEvent.change(within(panel()).getByLabelText("Test facts (JSON)"), { target: { value: "{\"mandates\": 9}" } });
    fireEvent.change(within(panel()).getByLabelText("Expected outcome"), { target: { value: "fired" } });
    fireEvent.change(within(panel()).getByLabelText("Test name"), { target: { value: "many seats" } });
    fireEvent.change(within(panel()).getByLabelText("Test facts (JSON)"), { target: { value: "{" } });
    expect((within(panel()).getByLabelText("Test facts (JSON)") as HTMLInputElement).getAttribute("aria-invalid")).toBe("true");
    fireEvent.click(within(panel()).getByRole("button", { name: "Remove test" }));
    expect(within(panel()).queryByLabelText("Test name")).toBeNull();
  });

  it("shows conditions nested too deep as read-only JSON and the errors of a check", async () => {
    const deep = { all: [{ all: [{ all: [{ fact: "mandates", op: ">", value: 1 }] }] }] };
    vi.spyOn(votesApi, "newestWithRules").mockResolvedValue({ version: 1, content: { ...STARTER, rules: [{ ...ATTENDANCE, fires_if: deep as never }] } });
    mount(WITH, ME, true);
    vi.spyOn(votesApi, "newestWithRules").mockResolvedValue({ version: 1, content: { ...STARTER, rules: [{ ...ATTENDANCE, fires_if: deep as never }] } });
    vi.spyOn(votesApi, "rulesCheck").mockResolvedValue({ errors: ["Rule board.attendance: unknown fact key 'x'"], warnings: [], tests: [], untested: [] });
    await open();
    await pickRule("board.attendance");
    expect(await within(panel()).findByText("Nested deeper than the form edits; shown as JSON, read-only.")).toBeTruthy();
    fireEvent.click(within(panel()).getByRole("button", { name: "Run tests" }));
    expect(await within(panel()).findByText("Rule board.attendance: unknown fact key 'x'")).toBeTruthy();
  });

  it("asks before leaving unsaved changes", async () => {
    mount(WITH, ME, true);
    await open();
    fireEvent.click(await screen.findByRole("button", { name: "New rule" }));
    window.location.hash = "#/proxybeacon/policy?tab=positions"; // a tab of the policy is another address, which the app checks with canLeave
    act(() => { expect(canLeave()).toBe(false); });
    expect(screen.getByRole("alertdialog", { name: "Discard your changes?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    act(() => { canLeave(); });
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(window.location.hash).toBe("#/proxybeacon/policy?tab=positions");
    expect(canLeave()).toBe(true);
  });
});

describe("Rules view, editing", () => {
  it("opens the form of a picked rule when the panel is closed, also for a new rule", async () => {
    const show = vi.fn();
    mount(WITH, ME, true, <PanelShowContext.Provider value={show}><PanelShownContext.Provider value={false} /></PanelShowContext.Provider>);
    await open();
    await pickRule("board.attendance");
    expect(show).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "New rule" }));
    expect(show).toHaveBeenCalledTimes(2);
  });

  it("keeps what is typed: lists with spaces, a minus sign, text in the middle", async () => {
    mount(WITH, ME, true);
    await open();
    await pickRule("board.overboarding");
    const markets = within(panel()).getByLabelText("Markets (ISO codes or EU)") as HTMLInputElement;
    fireEvent.change(markets, { target: { value: "DE," } });
    expect(markets.value).toBe("DE,");
    fireEvent.change(markets, { target: { value: "DE, FR" } });
    expect(markets.value).toBe("DE, FR");
    expect(await screen.findByText("markets DE, FR", { exact: false })).toBeTruthy();
    const sectors = within(panel()).getByLabelText("Sectors") as HTMLInputElement;
    fireEvent.change(sectors, { target: { value: "Consumer Staples" } });
    expect(sectors.value).toBe("Consumer Staples");
    const why = within(panel()).getByLabelText("Rationale") as HTMLTextAreaElement;
    fireEvent.change(why, { target: { value: "ABC Directors must attend" } });
    expect(why.value).toBe("ABC Directors must attend");
    const fires = within(panel()).getByLabelText("Fires when");
    const value = within(fires).getAllByLabelText("Value")[0] as HTMLInputElement;
    fireEvent.change(value, { target: { value: "" } });
    expect(value.value).toBe("");
    fireEvent.change(value, { target: { value: "-15.5" } });
    expect(value.value).toBe("-15.5");
    expect(await screen.findByText("mandates is above -15.5", { selector: "td", exact: false })).toBeTruthy();
  });

  it("takes a free id as it is typed and refuses one that another rule has", async () => {
    mount(WITH, ME, true);
    await open();
    await pickRule("board.attendance");
    const id = within(panel()).getByLabelText("Rule id") as HTMLInputElement;
    fireEvent.change(id, { target: { value: "board.overboarding" } });
    expect(await within(panel()).findByText("A rule with the id board.overboarding exists already.")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "board.overboarding" })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "board.attendance" })).toBeTruthy();
    fireEvent.change(id, { target: { value: "  " } });
    expect(await within(panel()).findByText("A rule needs an id.")).toBeTruthy();
    fireEvent.blur(id);
    expect(id.value).toBe("board.attendance");
    expect(within(panel()).queryByRole("alert")).toBeNull();
  });

  it("goes back to the id the rule had at the focus when the typing ends on another rule's id", async () => {
    mount(WITH, ME, true);
    await open();
    await pickRule("board.attendance");
    const id = within(panel()).getByLabelText("Rule id") as HTMLInputElement;
    fireEvent.focus(id);
    fireEvent.change(id, { target: { value: "board.overboardin" } });
    expect(await screen.findByRole("button", { name: "board.overboardin" })).toBeTruthy();
    fireEvent.change(id, { target: { value: "board.overboarding" } });
    expect(await within(panel()).findByText("A rule with the id board.overboarding exists already.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "board.attendance" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "board.overboardin" })).toBeNull();
    expect(id.value).toBe("board.overboarding");
    fireEvent.blur(id);
    expect(id.value).toBe("board.attendance");
  });

  it("shows the id of the rule that is opened while the field still has the focus", async () => {
    mount(WITH, ME, true);
    await open();
    await pickRule("board.attendance");
    const id = within(panel()).getByLabelText("Rule id") as HTMLInputElement;
    fireEvent.focus(id);
    await pickRule("board.overboarding");
    expect((within(panel()).getByLabelText("Rule id") as HTMLInputElement).value).toBe("board.overboarding");
    fireEvent.click(within(panel()).getByRole("button", { name: "Copy rule" }));
    await screen.findByRole("button", { name: "board.overboarding.copy" });
    expect((within(panel()).getByLabelText("Rule id") as HTMLInputElement).value).toBe("board.overboarding.copy");
    fireEvent.change(within(panel()).getByLabelText("Rule id"), { target: { value: "board.attendance" } });
    expect(await within(panel()).findByText("A rule with the id board.attendance exists already.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "board.overboarding.copy" })).toBeTruthy();
  });

  it("keeps a typed id when Copy rule or Add test is tapped right after, without the field being left", async () => {
    mount(WITH, ME, true);
    await open();
    await pickRule("board.attendance");
    fireEvent.change(within(panel()).getByLabelText("Rule id"), { target: { value: "board.mine" } });
    fireEvent.click(within(panel()).getByRole("button", { name: "Add test" }));
    expect(within(panel()).getAllByLabelText("Test name")).toHaveLength(4);
    fireEvent.click(within(panel()).getByRole("button", { name: "Copy rule" }));
    expect(await screen.findByRole("button", { name: "board.mine.copy" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "board.mine" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "board.attendance" })).toBeNull();
  });

  it("does not carry a message or unfinished test facts to the next rule, and an emptied number is not the old one", async () => {
    const check = vi.spyOn(votesApi, "rulesCheck");
    mount(WITH, ME, true);
    await open();
    await pickRule("board.overboarding");
    const value = within(within(panel()).getByLabelText("Fires when")).getAllByLabelText("Value")[0] as HTMLInputElement;
    fireEvent.change(value, { target: { value: "" } });
    expect(value.getAttribute("aria-invalid")).toBe("true");
    fireEvent.click(within(panel()).getByRole("button", { name: "Run tests" }));
    await waitFor(() => expect(check).toHaveBeenCalled());
    expect((check.mock.calls[0][0].rules![1].fires_if as { all: { value: unknown }[] }).all[0].value).toBeNull();
    await pickRule("board.attendance");
    fireEvent.click(within(panel()).getByRole("button", { name: "Copy rule" }));
    await screen.findByRole("button", { name: "board.attendance.copy" });
    fireEvent.change(within(panel()).getByLabelText("Rule id"), { target: { value: "board.overboarding" } });
    expect(await within(panel()).findByRole("alert")).toBeTruthy();
    fireEvent.change(within(panel()).getAllByLabelText("Test facts (JSON)")[0], { target: { value: "{\"attendance_pct\":" } });
    expect(within(panel()).getAllByLabelText("Test facts (JSON)")[0].getAttribute("aria-invalid")).toBe("true");
    await pickRule("board.attendance");
    expect(within(panel()).queryByRole("alert")).toBeNull();
    expect((within(panel()).getByLabelText("Rule id") as HTMLInputElement).value).toBe("board.attendance");
    expect(within(panel()).getAllByLabelText("Test facts (JSON)").every((f) => f.getAttribute("aria-invalid") === "false")).toBe(true);
  });

  it("writes market, sector and roles into a test, names new tests apart and offers no excepted outcome", async () => {
    const check = vi.spyOn(votesApi, "rulesCheck");
    mount(WITH, ME, true);
    await open();
    await pickRule("board.attendance");
    fireEvent.click(within(panel()).getByRole("button", { name: "Add test" }));
    fireEvent.click(within(panel()).getByRole("button", { name: "Add test" }));
    const names = within(panel()).getAllByLabelText("Test name").map((n) => (n as HTMLInputElement).value);
    expect(names.slice(-2)).toEqual(["new test", "new test 2"]);
    const last = (label: string) => within(panel()).getAllByLabelText(label).at(-1)!;
    fireEvent.change(last("Test market"), { target: { value: "DE" } });
    fireEvent.change(last("Test sector"), { target: { value: "Financials" } });
    fireEvent.change(last("Test roles"), { target: { value: "audit_committee_chair, chair" } });
    fireEvent.change(last("Test facts (JSON)"), { target: { value: "5" } });
    expect(last("Test facts (JSON)").getAttribute("aria-invalid")).toBe("true");
    fireEvent.change(last("Test facts (JSON)"), { target: { value: "{\"attendance_pct\": 70}" } });
    expect(last("Test facts (JSON)").getAttribute("aria-invalid")).toBe("false");
    expect([...(last("Expected outcome") as HTMLSelectElement).options].map((o) => o.value)).not.toContain("excepted");
    fireEvent.click(within(panel()).getByRole("button", { name: "Run tests" }));
    await waitFor(() => expect(check).toHaveBeenCalled());
    expect(check.mock.calls[0][0].tests!.at(-1)).toMatchObject({ market: "DE", sector: "Financials", roles: ["audit_committee_chair", "chair"], facts: { attendance_pct: 70 } });
    fireEvent.change(last("Test market"), { target: { value: "" } });
    fireEvent.click(within(panel()).getByRole("button", { name: "Run tests" }));
    await waitFor(() => expect(check).toHaveBeenCalledTimes(2));
    expect(check.mock.calls[1][0].tests!.at(-1)!.market).toBeUndefined();
  });

  it("starts a condition and changes an operator to suit the fact", async () => {
    mount(WITH, ME, true);
    await open();
    await pickRule("board.attendance");
    const fires = within(panel()).getByLabelText("Fires when");
    fireEvent.click(within(fires).getByRole("button", { name: "Add condition" }));
    fireEvent.change(within(fires).getAllByLabelText("Fact")[1], { target: { value: "item_text" } });
    fireEvent.change(within(fires).getAllByLabelText("Operator")[1], { target: { value: "contains_any" } });
    fireEvent.change(within(fires).getAllByLabelText("Value")[0], { target: { value: "a, b" } });
    expect(await screen.findByText("item_text contains any of a, b", { selector: "td", exact: false })).toBeTruthy();
    fireEvent.change(within(fires).getAllByLabelText("Operator")[1], { target: { value: "==" } });
    expect((within(fires).getAllByLabelText("Value")[0] as HTMLInputElement).value).toBe("a, b");
    expect(await screen.findByText("item_text is a, b", { selector: "td", exact: false })).toBeTruthy();
    fireEvent.click(within(fires).getByRole("button", { name: "Add condition" }));
    fireEvent.change(within(fires).getAllByLabelText("Fact")[2], { target: { value: "is_executive" } });
    expect((within(fires).getAllByLabelText("Value")[1] as HTMLSelectElement).value).toBe("true");
  });

  it("drops a check that finishes after an edit, and holds the screen back with unsaved changes", async () => {
    let finish: (c: typeof CHECK) => void = () => undefined;
    mount(WITH, ME, true);
    vi.spyOn(votesApi, "rulesCheck").mockReturnValue(new Promise((resolve) => { finish = resolve as never; }));
    await open();
    await pickRule("board.attendance");
    expect(canLeave()).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Run all tests" }));
    fireEvent.change(within(panel()).getByLabelText("On missing"), { target: { value: "against" } });
    expect(canLeave()).toBe(false);
    expect(await screen.findByRole("alertdialog", { name: "Discard your changes?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(canLeave()).toBe(false);
    finish(CHECK);
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryAllByText(/tests pass/)).toHaveLength(0);
  });

  it("offers the draft rules when the picked version has none", async () => {
    mount({ ...NONE, active_version: 1, versions: VERSIONS, activations: [] });
    await open();
    expect(await screen.findByRole("button", { name: "Start from the draft rules" })).toBeTruthy();
    expect((screen.getByLabelText("Version") as HTMLSelectElement).value).toBe("");
    vi.spyOn(votesApi, "version").mockResolvedValue({ positions: STARTER.positions });
    fireEvent.change(screen.getByLabelText("Version"), { target: { value: "1" } });
    expect(await screen.findByText(/Version 1 has no rules\./)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Start from the draft rules" })).toBeTruthy();
  });
});

describe("Guidelines with rules", () => {
  it("does not mark a parameter that a rule reads inside, such as one market's threshold", async () => {
    const nested = { ...STARTER, positions: [{ ...STARTER.positions[0], parameters: { markets_with_higher_threshold: { EU: 40 }, other: { EU: 1 } } }],
      rules: [{ ...ATTENDANCE, fires_if: { fact: "attendance_pct", op: "<", value: { param: "markets_with_higher_threshold.EU" } } }] };
    mount({ ...WITH, active: nested }, ME, true, undefined, "positions");
    fireEvent.click(await screen.findByRole("button", { name: "Attendance" }));
    const panel = screen.getByRole("complementary", { name: "Panel" });
    expect(within(panel).getAllByText("Not used by a rule")).toHaveLength(1); // only "Other": the threshold of one market is read by the rule
    expect(within(panel).getByLabelText("Markets with higher threshold")).toBeTruthy();
  });

  it("marks parameters no rule reads, shows which positions a rule checks and hides the live check", async () => {
    mount(WITH, ME, true, undefined, "positions");
    fireEvent.click(await screen.findByRole("button", { name: "Overboarding" }));
    expect(within(screen.getByRole("complementary", { name: "Panel" })).getByText("Not used by a rule")).toBeTruthy();
    expect(screen.queryByText(/min_attendance_pct 75 \(Not used/)).toBeNull();
    expect(screen.getAllByText("By rule").length).toBeGreaterThanOrEqual(2); // the Checked column says which positions a rule reads
    expect(screen.queryByText("Live guideline check")).toBeNull();
  });
});
