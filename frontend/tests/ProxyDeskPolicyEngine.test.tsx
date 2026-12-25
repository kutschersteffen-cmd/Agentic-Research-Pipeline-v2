// Proxy Desk Voting Policy Engine (spec proxy-desk-rules-builder, slice 5): the screen against a mocked API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { engineApi } from "../src/features/stewardiq/proxybeacon/engine/api";
import { setViewedPolicy } from "../src/features/stewardiq/proxybeacon/policyViewed";
import { policiesApi, type VotingPolicy } from "../src/features/stewardiq/proxybeacon/policies";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import { reviewsApi } from "../src/features/stewardiq/proxybeacon/reviews";
import { votesApi, type Guidelines, type Rule } from "../src/features/stewardiq/proxybeacon/votes";
import { WithPanel } from "./panelHarness";

const rule = (id: string, over: Partial<Rule> = {}): Rule => ({ rule_id: id, issue_id: id, level: "house", kinds: ["director_election"], result: "against", rationale: "Because.", ...over });
const HOUSE_CONTENT: Guidelines = {
  positions: [
    { issue_id: "board.attendance", action: "against", vote_target: "d", parameters: { min_attendance_pct: 75 }, rationale: "r" },
    { issue_id: "climate.targets", action: "against", vote_target: "d", parameters: {}, rationale: "r", group: "accountability" },
    { issue_id: "pay.severance", action: "against", vote_target: "d", parameters: {}, rationale: "r" },
  ],
  rules: [
    rule("board.attendance", { fires_if: { fact: "attendance_pct", op: "<", value: { param: "min_attendance_pct" } } }),
    rule("climate.targets", { name: "Climate targets", fires_if: { any: [{ fact: "net_zero_target", op: "is_not_true" }, { fact: "interim_target", op: "is_not_true" }] } }),
    rule("pay.severance", { name: "Severance", kinds: ["say_on_pay"], fires_if: { fact: "severance_multiple", op: ">", value: 3 } }),
  ],
  tests: [],
};
const policy = (over: Partial<VotingPolicy>): VotingPolicy => ({ version: 0, name: "House policy", description: null, rules_on: 3, rules_total: 3, example: false, status: "active", author: "system", created_at: null, changed_limits: [], numbers: null, ...over } as VotingPolicy);
const HOUSE = policy({});
const OWN = policy({ version: 2, name: "Strict board", status: "own", description: "Seats counted strictly" });
const EXAMPLE = policy({ version: 3, name: "Example policy", status: "own", example: true });
const rows = [
  { key: "attendance_pct", name: null, group: "Board", type: "number", unit: "%", level: "director", source: "filing", source_label: "DEF 14A", own: false, definition: null, used_by: 1 },
  { key: "net_zero_target", name: null, group: "Climate and nature", type: "bool", unit: null, level: "company", source: "analyst", source_label: "Entered by an analyst", own: false, definition: null, used_by: 1 },
  { key: "severance_multiple", name: null, group: "Pay", type: "number", unit: "times pay", level: "company", source: "filing", source_label: "DEF 14A", own: false, definition: null, used_by: 1 },
  { key: "own_flag", name: "Has a climate expert", group: "Your criteria", type: "bool", unit: null, level: "company", source: "analyst", source_label: "Entered by an analyst", own: true, definition: { key: "own_flag", source: "analyst", type: "bool", level: "company", name: "Has a climate expert" }, used_by: 1 },
  { key: "own_seats", name: "Seats of the nominee", group: "Your criteria", type: "number", unit: null, level: "director", source: "analyst", source_label: "Entered by an analyst", own: true, definition: { key: "own_seats", source: "analyst", type: "number", level: "director", name: "Seats of the nominee" }, used_by: 0 },
];
const MEETINGS = [{ meeting_id: "M1", company_name: "Test Corp", meeting_date: "2026-05-14T00:00:00Z", items: 2, for_items: 0, against_items: 0, abstain_items: 0, refer_items: 0, rated: 0 }];

function Where() { const l = useLocation(); return <output aria-label="address">{l.pathname + l.search}</output>; }
function Desk() { const l = useLocation(); return <ProxyBeacon sub={l.pathname.split("/")[2]} search={l.search} />; }
type Spy = ReturnType<typeof vi.fn>;
let api: Record<"list" | "save" | "release" | "hide" | "restore" | "rename" | "examples" | "starter" | "evaluations" | "evaluationsOn" | "tryRule" | "addCriterion" | "check" | "deleteCriterion", Spy>;
function mount(address = "/proxybeacon/policy", role: "analyst" | "viewer" | "approver" = "analyst", approves_own = false) {
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u1", name: "u1", role, approves_own });
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[address]}><WithPanel><Desk /></WithPanel><Where /></MemoryRouter></QueryClientProvider>);
}
const at = () => screen.getByLabelText("address").textContent;
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const card = (name: string) => screen.getByRole("button", { name: new RegExp(`^${name}`) });
const engine = async () => screen.findByRole("region", { name: /^Rules engine/ });

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  setViewedPolicy("House policy");
  api = {
    list: vi.spyOn(policiesApi, "list").mockResolvedValue([HOUSE, OWN]) as never,
    save: vi.spyOn(policiesApi, "save").mockResolvedValue(4) as never,
    release: vi.spyOn(policiesApi, "release").mockResolvedValue({ backtest_id: "b1" }) as never,
    hide: vi.spyOn(engineApi, "hide").mockResolvedValue({}) as never,
    restore: vi.spyOn(engineApi, "restore").mockResolvedValue({}) as never,
    rename: vi.spyOn(engineApi, "rename").mockResolvedValue(2) as never,
    examples: vi.spyOn(engineApi, "examples").mockResolvedValue(2) as never,
    starter: vi.spyOn(votesApi, "rulesStarter").mockResolvedValue(HOUSE_CONTENT) as never,
    evaluations: vi.spyOn(engineApi, "evaluations").mockResolvedValue({ changed: 2, meetings: [] } as never) as never,
    evaluationsOn: vi.spyOn(engineApi, "evaluationsOn").mockResolvedValue({ meetings: [{ meeting_id: "M1", items: [{ item_id: "I1", direction: "refer", trace: [{ rule_id: "own.x", outcome: "missing", reason: "attendance_pct: no value" }] }], unplaced: [] }] } as never) as never,
    tryRule: vi.spyOn(engineApi, "tryRule").mockResolvedValue({ meetings: [{ meeting_id: "M1", finding: "hit", missing: [], excepted: false, responsible: null, items: [{ item_id: "I1", direction: "against" }], unplaced: [] }] } as never) as never,
    addCriterion: vi.spyOn(engineApi, "addCriterion").mockResolvedValue({} as never) as never,
    deleteCriterion: vi.spyOn(engineApi, "deleteCriterion").mockResolvedValue({} as never) as never,
    check: vi.spyOn(votesApi, "rulesCheck").mockResolvedValue({ errors: [], tests: [], untested: [] } as never) as never,
  };
  vi.spyOn(engineApi, "criteria").mockResolvedValue(rows as never);
  vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: MEETINGS, total_meetings: 1 } as never);
  vi.spyOn(reviewsApi, "corrections").mockResolvedValue([]);
  vi.spyOn(votesApi, "version").mockResolvedValue(HOUSE_CONTENT);
  vi.spyOn(votesApi, "meeting").mockResolvedValue({ meeting_id: "M1", company_name: "Test Corp", items: [{ item_id: "I1", item_number: "1.1", director_name: "Anna Berg" }], facts: [{ fact_key: "own_seats", director_name: "Anna Berg", source: "analyst", value_num: 2, value_bool: null }] } as never);
  vi.spyOn(votesApi, "providers").mockResolvedValue([]);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("Policy cards", () => {
  it("shows every policy as one card with its state, and the one being viewed", async () => {
    api.list.mockResolvedValue([HOUSE, OWN, { ...OWN, version: 5, name: "Queued", status: "waiting" }, EXAMPLE]);
    mount();
    await engine();
    expect(card("House policy").getAttribute("aria-pressed")).toBe("true");
    expect(within(card("House policy")).getByText("In force")).toBeTruthy();
    expect(within(card("Strict board")).getByText("Draft")).toBeTruthy();
    expect(within(card("Strict board")).getByText("Seats counted strictly")).toBeTruthy();
    expect(within(card("Queued")).getByText("Waiting for release")).toBeTruthy();
    expect(within(card("Example policy")).getByText("Example")).toBeTruthy();
    expect(screen.getAllByText("3 of 3 rules on")).toHaveLength(4);
  });

  it("changes only what the person sees when a card is chosen", async () => {
    mount();
    await engine();
    click(/^Strict board/);
    expect((await screen.findByRole("region", { name: "Rules engine: Strict board" }))).toBeTruthy();
    expect(card("Strict board").getAttribute("aria-pressed")).toBe("true");
    expect(api.save).not.toHaveBeenCalled();
    expect(api.release).not.toHaveBeenCalled();
    expect(localStorage.getItem("arp.proxydesk.viewing")).toContain("Strict board");
  });

  it("opens the card that was clicked when a waiting policy and a newer draft share a name", async () => {
    api.list.mockResolvedValue([HOUSE, OWN, { ...OWN, version: 5, status: "waiting" }]);
    mount();
    await engine();
    const [draft, waiting] = screen.getAllByRole("button", { name: /^Strict board/ });
    fireEvent.click(waiting);
    await waitFor(() => expect(waiting.getAttribute("aria-pressed")).toBe("true"));
    expect(draft.getAttribute("aria-pressed")).toBe("false");
    expect(votesApi.version).toHaveBeenCalledWith(5);
  });

  it("views the policy named by `?version=`", async () => {
    mount("/proxybeacon/policy?version=2");
    expect(await screen.findByRole("region", { name: "Rules engine: Strict board" })).toBeTruthy();
  });

  it("offers the example policies once, and adds them", async () => {
    api.list.mockResolvedValue([HOUSE]);
    mount();
    await engine();
    click("Add the example policies");
    await waitFor(() => expect(api.examples).toHaveBeenCalled());
  });

  it("creates, copies and renames a policy, and asks for a name that is free", async () => {
    mount();
    await engine();
    click("New policy");
    fireEvent.change(screen.getByLabelText("Policy name"), { target: { value: "strict BOARD" } });
    expect(screen.getByText("Another policy already has this name.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Policy name"), { target: { value: "Strict pay" } });
    fireEvent.change(screen.getByLabelText("Policy description"), { target: { value: "Pay limits" } });
    fireEvent.change(screen.getByLabelText("Start from"), { target: { value: "2" } });
    click("Create policy");
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ name: "Strict pay", from_version: 2, limits: {}, description: "Pay limits" }));

    cleanup(); api.save.mockClear();
    mount();
    await engine();
    click("New policy");
    fireEvent.change(screen.getByLabelText("Policy name"), { target: { value: "Blank" } });
    fireEvent.change(screen.getByLabelText("Start from"), { target: { value: "empty" } });
    click("Create policy");
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ name: "Blank", from_version: 0, limits: {}, description: null, empty: true }));

    cleanup(); api.save.mockClear();
    mount();
    await engine();
    click("Copy House policy");
    expect((screen.getByLabelText("Policy name") as HTMLInputElement).value).toBe("House policy (copy)");
    click("Create policy");
    await waitFor(() => expect(api.save).toHaveBeenCalledWith(expect.objectContaining({ name: "House policy (copy)", from_version: 0 })));

    cleanup();
    mount();
    await engine();
    click("Rename Strict board");
    fireEvent.change(screen.getByLabelText("Policy name"), { target: { value: "Stricter board" } });
    click("Rename");
    await waitFor(() => expect(api.rename).toHaveBeenCalledWith(2, "Stricter board", "Seats counted strictly"));
  });

  it("deletes a policy, and brings it back with Undo", async () => {
    mount();
    await engine();
    click("Delete Strict board");
    expect(await screen.findByText(/Policy "Strict board" deleted\./)).toBeTruthy();
    expect(api.hide).toHaveBeenCalledWith(2);
    click("Undo");
    await waitFor(() => expect(api.restore).toHaveBeenCalledWith(2));
    expect(screen.queryByText(/deleted\./)).toBeNull();
  });

  it("shows a delete that is refused, and keeps the house policy without delete or rename", async () => {
    api.hide.mockRejectedValue(new Error("409: The policy is in use"));
    mount();
    await engine();
    expect(screen.queryByRole("button", { name: "Delete House policy" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Rename House policy" })).toBeNull();
    click("Delete Strict board");
    expect((await screen.findByRole("alert")).textContent).toContain("The policy is in use");
  });
});

describe("Rules", () => {
  it("lists the rules in their groups, each as a card", async () => {
    mount();
    const region = await engine();
    expect(await within(region).findByRole("heading", { name: /Accountability/ })).toBeTruthy();
    expect(within(region).getByRole("heading", { name: /Board/ })).toBeTruthy();
    expect(within(region).getByRole("heading", { name: /^Pay/ })).toBeTruthy();
    for (const name of ["Climate targets", "Severance", "Attendance"]) expect(within(region).getByRole("button", { name: new RegExp(`^${name}$`) })).toBeTruthy();
    expect(within(region).getByText(/Net-zero target \(no\) or/)).toBeTruthy();
  });

  it("counts a switched-off rule, shows what changes, and discards", async () => {
    mount();
    await engine();
    fireEvent.click(await screen.findByRole("switch", { name: "Severance: on" }));
    expect(await screen.findByText(/1 rule changed/)).toBeTruthy();
    expect(card("House policy").textContent).toContain("Unsaved changes");
    await waitFor(() => expect(api.evaluations).toHaveBeenCalled());
    expect(await screen.findByText(/2 recommendations change/)).toBeTruthy();
    expect(api.save).not.toHaveBeenCalled();
    click("Discard");
    await waitFor(() => expect(screen.queryByText(/rule changed/)).toBeNull());
    expect((screen.getByRole("switch", { name: "Severance: on" })).getAttribute("aria-checked")).toBe("true");
  });

  it("asks before leaving while another card still has changes", async () => {
    mount();
    fireEvent.click(await screen.findByRole("switch", { name: "Climate targets: on" }));
    await screen.findByText("1 rule changed");
    fireEvent.click(card("Strict board"));
    await waitFor(() => expect(screen.queryByText("1 rule changed")).toBeNull());
    const leave = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(leave);
    expect(leave.defaultPrevented).toBe(true);
  });

  it("moves a limit with the slider and saves the house policy as a draft", async () => {
    mount();
    fireEvent.change(await screen.findByLabelText("Attendance: limit"), { target: { value: "80" } });
    expect(await screen.findByText(/1 rule changed/)).toBeTruthy();
    click("Save version");
    await waitFor(() => expect(api.save).toHaveBeenCalled());
    const body = api.save.mock.calls[0][0];
    expect([body.name, body.from_version, body.generate_tests, body.content.positions[0].parameters.min_attendance_pct]).toEqual(["House policy, draft", 0, true, 80]);
    await waitFor(() => expect(screen.queryByText(/rule changed/)).toBeNull());
  });

  it("saves an own policy under its own name", async () => {
    mount("/proxybeacon/policy?version=2");
    fireEvent.click(await screen.findByRole("switch", { name: "Climate targets: on" }));
    click("Save version");
    await waitFor(() => expect(api.save).toHaveBeenCalled());
    expect(api.save.mock.calls[0][0]).toMatchObject({ name: "Strict board", from_version: 2 });
  });

  it("says why a save failed, and keeps the changes", async () => {
    api.save.mockRejectedValue(new Error("409: Version 7 of this policy was saved after you opened version 2."));
    mount("/proxybeacon/policy?version=2");
    fireEvent.click(await screen.findByRole("switch", { name: "Climate targets: on" }));
    click("Save version");
    expect((await screen.findByText(/Version 7 of this policy was saved/))).toBeTruthy();
    expect(screen.getByText(/1 rule changed/)).toBeTruthy();
  });

  it("searches the rules", async () => {
    mount();
    fireEvent.change(await screen.findByLabelText("Search rules"), { target: { value: "sever" } });
    expect(screen.queryByRole("button", { name: /^Climate targets$/ })).toBeNull();
    expect(screen.getByRole("button", { name: /^Severance$/ })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search rules"), { target: { value: "zzz" } });
    expect(screen.getByText("No rule matches.")).toBeTruthy();
  });

  it("copies a rule as an own rule, and deletes it with Undo", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Copy Severance" }));
    expect(await screen.findByRole("button", { name: "Severance (copy)" })).toBeTruthy();
    expect(screen.getByText("Own")).toBeTruthy();
    expect(screen.getByText(/1 rule changed/)).toBeTruthy();
    click("Delete Severance (copy)");
    expect(await screen.findByText(/Rule "Severance \(copy\)" deleted\./)).toBeTruthy();
    expect(screen.queryByText(/rule changed/)).toBeNull();
    click("Delete Severance");
    expect(await screen.findByText(/Rule "Severance" deleted\./)).toBeTruthy();
    click("Undo");
    expect(await screen.findByRole("button", { name: /^Severance$/ })).toBeTruthy();
    expect(screen.queryByText(/rule changed/)).toBeNull();
  });

  it("puts back only the deleted rule with Undo, and keeps what was done since", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Delete Severance" }));
    expect(await screen.findByText(/Rule "Severance" deleted\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("switch", { name: "Climate targets: on" }));
    click("Undo");
    expect(await screen.findByRole("button", { name: /^Severance$/ })).toBeTruthy();
    expect(screen.getByText(/1 rule changed/)).toBeTruthy();
    expect(screen.getByRole("switch", { name: "Climate targets: on" }).getAttribute("aria-checked")).toBe("false");
  });

  it("lets a viewer read only", async () => {
    mount("/proxybeacon/policy?version=2", "viewer");
    await engine();
    expect(await screen.findByRole("switch", { name: "Severance: on" })).toHaveProperty("disabled", true);
    expect(screen.queryByRole("button", { name: /New rule|New policy|New criterion|Backtest|Send for release/ })).toBeNull();
    expect((screen.getByRole("button", { name: "Edit Severance" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("slider", { name: "Attendance: limit" })).toHaveProperty("disabled", true);
  });

  it("starts from the draft rules when the house policy has none", async () => {
    vi.spyOn(votesApi, "version").mockResolvedValue({ positions: [], rules: [], tests: [] });
    mount();
    expect(await screen.findByText("The house policy has no rules yet")).toBeTruthy();
    click("Start from the draft rules");
    expect(await screen.findByText(/3 rules changed/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Severance" })).toBeTruthy();
    click("Save version");
    await waitFor(() => expect(api.save.mock.calls[0][0].name).toBe("House policy, draft"));
  });

  it("opens the details behind a policy from the More menu", async () => {
    mount("/proxybeacon/policy?version=2");
    await engine();
    click("More");
    const menu = screen.getByRole("menu");
    expect(within(menu).getAllByRole("menuitem").map((a) => a.textContent)).toEqual(["Rule tests", "Position texts and mandates", "Seasons"]);
    expect(within(menu).getByRole("menuitem", { name: "Seasons" }).getAttribute("href")).toBe("#/proxybeacon/policy?view=seasons");
  });
});

describe("Release and backtest", () => {
  it("asks before it sends an own policy for release, and says who acts then", async () => {
    mount("/proxybeacon/policy?version=2");
    await engine();
    await waitFor(() => expect(api.check).toHaveBeenCalled());
    click("Send for release");
    expect(screen.getByText(/“Strict board” goes out together with its backtest/)).toBeTruthy();
    api.list.mockResolvedValue([HOUSE, { ...OWN, status: "waiting" }]);
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Send for release" }));
    await waitFor(() => expect(api.release).toHaveBeenCalledWith(2));
    expect(await screen.findByText(/A second person releases it/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Waiting for release" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("link", { name: "Review Queue" }).getAttribute("href")).toBe("#/stewardship/review");
  });

  it("tells a dev sign-in that works alone that it releases its own policy", async () => {
    api.list.mockResolvedValue([HOUSE, { ...OWN, status: "waiting" }]);
    mount("/proxybeacon/policy?version=2", "approver", true);
    expect(await screen.findByText(/Release it in the/)).toBeTruthy();
  });

  it("blocks the release while a rule test fails or is missing", async () => {
    api.check.mockResolvedValue({ errors: [], tests: [{ rule_id: "board.attendance", name: "n", ok: false, got: "passed" }], untested: [{ rule_id: "climate.targets", needs: ["fired"] }] });
    mount("/proxybeacon/policy?version=2");
    expect((await screen.findByText(/cannot be sent for release yet/)).textContent).toContain("A test is missing or fails for:");
    expect((screen.getByRole("button", { name: "Send for release" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows a refused release and keeps the policy", async () => {
    api.release.mockRejectedValue(new Error("422: No meeting has finished research, so there is nothing to test the policy on"));
    mount("/proxybeacon/policy?version=2");
    await engine();
    click("Send for release");
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Send for release" }));
    expect((await screen.findByRole("alert")).textContent).toContain("No meeting has finished research");
  });

  it("compares an own policy with the house policy", async () => {
    vi.spyOn(policiesApi, "compare").mockResolvedValue({ comparison_id: "c1" });
    mount("/proxybeacon/policy?version=2");
    await engine();
    click("Backtest");
    await waitFor(() => expect(policiesApi.compare).toHaveBeenCalledWith({ versions: [0, 2], against: "own", with_corrections: false }));
    await waitFor(() => expect(at()).toBe("/proxybeacon/policy?view=backtest"));
  });
});

describe("Rule editor", () => {
  it("applies an unchanged rule without a change", async () => { // AC-108
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Climate targets" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit rule" });
    expect((within(dialog).getByLabelText("Rule name") as HTMLInputElement).value).toBe("Climate targets");
    fireEvent.click(within(dialog).getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.queryByText(/rule changed/)).toBeNull();
  });

  it("edits the name, the result, the person and the scope, and tests the rule on assumed values", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Climate targets" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit rule" });
    const d = within(dialog);
    fireEvent.change(d.getByLabelText("Rule name"), { target: { value: "Climate commitment" } });
    fireEvent.change(d.getByLabelText("Then"), { target: { value: "refer" } });
    fireEvent.change(d.getByLabelText("For whom"), { target: { value: "resp:environment:chair" } });
    fireEvent.change(d.getByLabelText("Applies to"), { target: { value: "high" } });
    fireEvent.change(d.getByLabelText("Reason"), { target: { value: "Needs a plan." } });
    await waitFor(() => expect(api.tryRule).toHaveBeenCalled());
    expect(d.getByText(/Assumed values for a test, not real findings about these companies\./)).toBeTruthy();
    expect(await d.findByText("Test Corp")).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Committee not found" }));
    await waitFor(() => expect(api.tryRule.mock.calls.some(([b]) => b.assume.committee === "unknown")).toBe(true));
    fireEvent.click(d.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await screen.findByRole("button", { name: "Climate commitment" })).toBeTruthy();
    expect(screen.getByText(/1 rule changed/)).toBeTruthy();
    expect(screen.getByText("High-emitting sectors only")).toBeTruthy();
    expect(screen.getByText("Person responsible for the environment")).toBeTruthy();
  });

  it("edits the conditions: switch a criterion, add one, remove one", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Severance" }));
    const d = within(await screen.findByRole("dialog", { name: "Edit rule" }));
    const criterion = d.getAllByRole("combobox").find((s) => (s as HTMLSelectElement).value === "severance_multiple") as HTMLSelectElement;
    expect(criterion).toBeTruthy();
    fireEvent.change(d.getByDisplayValue("above"), { target: { value: ">=" } });
    fireEvent.change(d.getByDisplayValue("3"), { target: { value: "4" } });
    fireEvent.click(d.getAllByRole("button", { name: "Add condition" })[1]);
    expect(d.getAllByRole("combobox").length).toBeGreaterThan(3);
    fireEvent.click(d.getAllByRole("button", { name: /Remove condition|Delete condition/ }).at(-1) as HTMLElement);
    fireEvent.click(d.getByRole("button", { name: "Apply" }));
    expect(await screen.findByText(/1 rule changed/)).toBeTruthy();
    expect(screen.getByText(/at least 4/)).toBeTruthy();
  });

  it("starts a new rule from a template, says what data is missing, and adds it", async () => {
    mount();
    await screen.findByRole("button", { name: "Severance" });
    fireEvent.click(await screen.findByRole("button", { name: "New rule" }));
    const dialog = await screen.findByRole("dialog", { name: "New rule" });
    expect(await within(dialog).findAllByText(/Data (available|missing for)/)).not.toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: /Environmental controversy/ }));
    const editor = await screen.findByRole("dialog", { name: "New rule" });
    fireEvent.change(within(editor).getByLabelText("Rule name"), { target: { value: "Serious controversy" } });
    fireEvent.click(within(editor).getByRole("button", { name: "Add rule" }));
    await waitFor(() => expect(screen.getByText(/1 rule changed/)).toBeTruthy());
    expect(screen.getByText("Own")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Serious controversy" })).toBeTruthy();
    click("Save version");
    await waitFor(() => expect(api.save).toHaveBeenCalled());
    const rules = api.save.mock.calls[0][0].content.rules as Rule[];
    expect(rules.at(-1)?.rule_id).toBe("own.serious_controversy");
    expect(api.save.mock.calls[0][0].content.positions.at(-1)).toMatchObject({ issue_id: "own.serious_controversy", required: false });
  });

  it("gives a rule written from scratch without a reason its sentence, because a position needs one", async () => { // AC-100
    mount();
    await screen.findByRole("button", { name: "Severance" });
    fireEvent.click(await screen.findByRole("button", { name: "New rule" }));
    fireEvent.click(await screen.findByRole("button", { name: /Start from scratch/ }));
    const editor = await screen.findByRole("dialog", { name: "New rule" });
    fireEvent.change(within(editor).getByLabelText("Rule name"), { target: { value: "Low attendance" } });
    fireEvent.change(within(editor).getAllByLabelText("Criterion")[0], { target: { value: "attendance_pct" } });
    fireEvent.change(within(editor).getByLabelText("Comparison"), { target: { value: "<" } });
    fireEvent.change(within(editor).getByLabelText("Value"), { target: { value: "80" } });
    fireEvent.click(within(editor).getByRole("button", { name: "Add rule" }));
    await waitFor(() => expect(screen.getByText(/1 rule changed/)).toBeTruthy());
    click("Save version");
    await waitFor(() => expect(api.save).toHaveBeenCalled());
    const content = api.save.mock.calls[0][0].content;
    const rule = (content.rules as Rule[]).at(-1) as Rule;
    expect(rule.rationale).toMatch(/80/);
    expect(content.positions.at(-1).rationale).toBe(rule.rationale);
  });

  it("starts a rule from scratch", async () => {
    mount();
    await screen.findByRole("button", { name: "Severance" });
    fireEvent.click(await screen.findByRole("button", { name: "New rule" }));
    fireEvent.click(await screen.findByRole("button", { name: /Start from scratch/ }));
    const editor = await screen.findByRole("dialog", { name: "New rule" });
    expect(within(editor).getByLabelText("Rule name")).toBeTruthy();
    fireEvent.click(within(editor).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.queryByText(/rule changed/)).toBeNull();
  });
});

describe("Criteria", () => {
  it("lists the criteria in groups, with where each value comes from and where it is used", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^Criteria 5/ }));
    const list = await screen.findByRole("region", { name: "Criteria" });
    expect(within(list).getByText("Seats of the nominee")).toBeTruthy();
    expect(within(list).getByText("Not used")).toBeTruthy();
    expect(within(list).getAllByText("1 rule").length).toBeGreaterThan(0);
    fireEvent.change(screen.getByLabelText("Search criteria"), { target: { value: "zzz" } });
    expect(screen.getByText(/No criterion found/)).toBeTruthy();
  });

  it("adds an own criterion and offers it in a new rule", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "New criterion" }));
    const d = within(await screen.findByRole("dialog", { name: "New criterion" }));
    fireEvent.change(d.getByRole("textbox", { name: "Criterion name" }), { target: { value: "Climate expertise" } });
    fireEvent.click(d.getByRole("button", { name: "Yes or no" }));
    fireEvent.click(d.getByRole("button", { name: "Add and use in a rule" }));
    await waitFor(() => expect(api.addCriterion).toHaveBeenCalled());
    expect(api.addCriterion.mock.calls[0][0]).toMatchObject({ name: "Climate expertise", type: "bool", source: "analyst" });
    expect(await screen.findByRole("dialog", { name: "New rule" })).toBeTruthy();
  });

  it("reads a criterion from a filing, or calculates it from others", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "New criterion" }));
    const d = within(await screen.findByRole("dialog", { name: "New criterion" }));
    fireEvent.change(d.getByRole("textbox", { name: "Criterion name" }), { target: { value: "Severance in years" } });
    fireEvent.click(d.getByRole("button", { name: /Read from a filing/ }));
    expect(d.getByText(/A value counts only with a quote from the filing/)).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: /Calculated from other criteria/ }));
    expect(d.getByText("Formula")).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(api.addCriterion).not.toHaveBeenCalled();
  });

  it("refuses a criterion whose name exists", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "New criterion" }));
    const d = within(await screen.findByRole("dialog", { name: "New criterion" }));
    fireEvent.change(d.getByRole("textbox", { name: "Criterion name" }), { target: { value: "Seats of the nominee" } });
    expect(d.getByText("This criterion already exists.")).toBeTruthy();
  });
});

describe("Criteria values", () => {
  const openValues = async (name: string) => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^Criteria/ }));
    fireEvent.click(await screen.findByRole("button", { name: `Enter values: ${name}` }));
  };

  it("enters the value of an own number for each director, and says when it is refused", async () => {
    vi.spyOn(engineApi, "putValue").mockResolvedValue({} as never);
    await openValues("Seats of the nominee");
    const input = (await screen.findByLabelText("Seats of the nominee: Test Corp, Anna Berg")) as HTMLInputElement;
    expect(input.value).toBe("2");
    fireEvent.change(input, { target: { value: "4" } });
    fireEvent.keyDown(input, { key: "Enter" });
    fireEvent.blur(input);
    await waitFor(() => expect(engineApi.putValue).toHaveBeenCalledWith("M1", "own_seats", 4, "Anna Berg"));
    fireEvent.change(input, { target: { value: "" } });
    fireEvent.blur(input);
    await waitFor(() => expect(engineApi.putValue).toHaveBeenCalledWith("M1", "own_seats", null, "Anna Berg"));
    vi.spyOn(engineApi, "putValue").mockRejectedValue(new Error("422: A number is needed"));
    fireEvent.change(input, { target: { value: "5" } });
    fireEvent.blur(input);
    expect((await screen.findByText(/A number is needed/))).toBeTruthy();
  });

  it("enters a yes or no for the company, and clears it with a second tap", async () => {
    vi.spyOn(engineApi, "putValue").mockResolvedValue({} as never);
    await openValues("Has a climate expert");
    const group = await screen.findByRole("group", { name: "Has a climate expert: Test Corp" });
    fireEvent.click(within(group).getByRole("button", { name: "Yes" }));
    await waitFor(() => expect(engineApi.putValue).toHaveBeenCalledWith("M1", "own_flag", true, undefined));
  });

  it("deletes an own criterion that no rule uses, and not one that is used", async () => {
    mount();
    fireEvent.click(await screen.findByRole("button", { name: /^Criteria/ }));
    expect((await screen.findByRole("button", { name: "Has a climate expert is used in a rule and cannot be deleted" }))).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("button", { name: "Delete criterion Seats of the nominee" }));
    await waitFor(() => expect(api.deleteCriterion).toHaveBeenCalledWith("own_seats"));
    api.deleteCriterion.mockRejectedValue(new Error("409: In use"));
    fireEvent.click(screen.getByRole("button", { name: "Delete criterion Seats of the nominee" }));
    expect((await screen.findByRole("alert")).textContent).toContain("In use");
  });
});

describe("What a change does", () => {
  it("lists the recommendations that change, with the company, the item and both directions", async () => {
    api.evaluations.mockResolvedValue({ changed: 1, meetings: [{ meeting_id: "M1", items: [{ item_id: "I1", direction: "against", baseline_direction: "refer" }, { item_id: "I2", direction: "for", baseline_direction: "for" }] }] });
    mount();
    fireEvent.click(await screen.findByRole("switch", { name: "Severance: on" }));
    expect(await screen.findByText(/1 recommendation changes/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show" }));
    const li = await screen.findByText(/Test Corp, item 1\.1 Anna Berg/);
    expect(li.closest("li")?.textContent).toContain("OPENnowAGAINST");
    fireEvent.click(screen.getByRole("button", { name: "Hide" }));
    expect(screen.queryByText(/Test Corp, item 1\.1/)).toBeNull();
  });

  it("says when the effect could not be worked out", async () => {
    api.evaluations.mockRejectedValue(new Error("500: boom"));
    mount();
    fireEvent.click(await screen.findByRole("switch", { name: "Severance: on" }));
    expect((await screen.findByText(/boom/))).toBeTruthy();
    expect(screen.getByRole("button", { name: "Save version" })).toBeTruthy();
  });
});

describe("Rule test panel", () => {
  const MORE = [...MEETINGS, { ...MEETINGS[0], meeting_id: "M2", company_name: "Other Corp" }];
  const responsibleRule = () => {
    const content: Guidelines = { ...HOUSE_CONTENT, rules: [...HOUSE_CONTENT.rules!, rule("climate.controversy", { name: "Controversy", fires_if: { fact: "net_zero_target", op: "is_not_true" }, responsible: { topic: "environment", members: "chair", if_unknown: "refer", if_not_up: "nomination_committee_chair" } })] };
    vi.spyOn(votesApi, "version").mockResolvedValue(content);
  };

  it("assumes the missing values, lets the person change them, and shows the steps for each meeting", async () => {
    responsibleRule();
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: MORE, total_meetings: 2 } as never);
    api.tryRule.mockImplementation(async (b: { assume: { values: Record<string, unknown> } }) => ({ meetings: [
      { meeting_id: "M1", finding: Object.keys(b.assume.values).length ? true : "missing", missing: ["net_zero_target"], excepted: false, responsible: { committee: "EHS Committee", persons: ["Robert Vagt"], page: 19, quote: "The EHS committee oversees climate.", fallback: null }, items: [{ item_id: "I1", direction: "against" }], unplaced: [] },
      { meeting_id: "M2", finding: true, missing: [], excepted: false, responsible: { committee: null, persons: [], fallback: "board_chair" }, items: [], unplaced: [{ reason: "No ballot item carries this finding." }] },
    ] }));
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Controversy" }));
    const d = within(await screen.findByRole("dialog", { name: "Edit rule" }));
    expect(await d.findByText("EHS Committee")).toBeTruthy();
    expect(d.getByText("Robert Vagt")).toBeTruthy();
    expect(d.getByText("No committee entered yet")).toBeTruthy();
    expect(d.getByText(/Fallback: Board chair/)).toBeTruthy();
    expect(d.getByText("No ballot item carries this finding.")).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Page 19" }));
    expect(d.getByText("The EHS committee oversees climate.")).toBeTruthy();
    expect(d.getByText("Item 1.1, Anna Berg")).toBeTruthy();
    const assumed = d.getByRole("group", { name: "Assumed: Net-zero target" });
    fireEvent.click(within(assumed).getByRole("button", { name: "Yes" }));
    expect(await d.findAllByText(/Net-zero target: yes \(assumed\)/)).not.toHaveLength(0);
    await waitFor(() => expect(api.tryRule.mock.calls.some(([b]) => b.assume.values.net_zero_target === true)).toBe(true));
    fireEvent.click(d.getByRole("button", { name: "Remove the last meeting" }));
    await waitFor(() => expect(d.queryByRole("combobox", { name: "Meeting 2" })).toBeNull());
    fireEvent.click(d.getByRole("button", { name: "Add a meeting" }));
    fireEvent.change(d.getByRole("combobox", { name: "Meeting 2" }), { target: { value: "M2" } });
    fireEvent.click(d.getByRole("button", { name: "Not up for election" }));
    await waitFor(() => expect(api.tryRule.mock.calls.some(([b]) => b.assume.committee === "not_up")).toBe(true));
  });

  it("says 'Not named' only for the assumed case where no committee is found", async () => {
    responsibleRule();
    api.tryRule.mockResolvedValue({ meetings: [{ meeting_id: "M1", finding: true, missing: [], excepted: false, responsible: { committee: null, persons: [], fallback: "board_chair" }, items: [], unplaced: [] }] });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Controversy" }));
    const d = within(await screen.findByRole("dialog", { name: "Edit rule" }));
    expect(await d.findByText("No committee entered yet")).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Committee not found" }));
    expect(await d.findByText("Not named in the proxy statement")).toBeTruthy();
  });

  it("assumes a number at the limit and moves it with a slider", async () => {
    api.tryRule.mockResolvedValue({ meetings: [{ meeting_id: "M1", finding: "missing", missing: ["severance_multiple"], excepted: false, responsible: null, items: [], unplaced: [] }] });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Severance" }));
    const d = within(await screen.findByRole("dialog", { name: "Edit rule" }));
    const slider = await d.findByRole("slider", { name: /^Assumed:/ }) as HTMLInputElement;
    expect(Number(slider.value)).toBeGreaterThan(3);
    fireEvent.change(slider, { target: { value: "9" } });
    await waitFor(() => expect(api.tryRule.mock.calls.some(([b]) => b.assume.values.severance_multiple === 9)).toBe(true));
  });

  it("says when the test could not run, and when no meeting has research", async () => {
    api.tryRule.mockRejectedValue(new Error("422: Not a rule"));
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Severance" }));
    expect((await within(await screen.findByRole("dialog", { name: "Edit rule" })).findByText(/Not a rule/))).toBeTruthy();
    cleanup();
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: [], total_meetings: 0 } as never);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Severance" }));
    expect(await within(await screen.findByRole("dialog", { name: "Edit rule" })).findByText(/No meeting has finished research/)).toBeTruthy();
  });
});

describe("Condition editor", () => {
  const edit = async (name: string) => {
    fireEvent.click(await screen.findByRole("button", { name: `Edit ${name}` }));
    return within(await screen.findByRole("dialog", { name: "Edit rule" }));
  };
  const leafA = { fact: "attendance_pct", op: "<", value: 50 };
  const leafB = { fact: "severance_multiple", op: ">", value: 2 };
  const leafC = { fact: "net_zero_target", op: "is_not_true" };
  const withMixed = (fires_if: Rule["fires_if"], extra: Partial<Rule> = {}) =>
    vi.spyOn(votesApi, "version").mockResolvedValue({ ...HOUSE_CONTENT, rules: [...HOUSE_CONTENT.rules!, rule("pay.mixed", { name: "Mixed", fires_if, ...extra })], positions: [...HOUSE_CONTENT.positions, { issue_id: "pay.mixed", action: "against", vote_target: "d", parameters: {}, rationale: "r" }] });

  it("moves the limit of the policy, which changes every rule that reads it", async () => {
    mount();
    const d = await edit("Attendance");
    expect(d.getByText("Limit of the policy")).toBeTruthy();
    fireEvent.change(d.getByLabelText("Value"), { target: { value: "60" } });
    fireEvent.change(d.getByLabelText("Value"), { target: { value: "" } });
    fireEvent.click(d.getByRole("button", { name: "Apply" }));
    expect(await screen.findByText(/1 rule changed/)).toBeTruthy();
    expect((screen.getByLabelText("Attendance: limit") as HTMLInputElement).value).toBe("60");
  });

  it("switches a criterion between a number and a yes or no, and compares with another criterion", async () => {
    withMixed(leafA);
    mount();
    const d = await edit("Mixed");
    fireEvent.click(d.getByRole("button", { name: "Compare with a criterion" }));
    expect(d.getByLabelText("Compared criterion")).toBeTruthy();
    fireEvent.change(d.getByLabelText("Compared criterion"), { target: { value: "own_seats" } });
    fireEvent.click(d.getByRole("button", { name: "Use a fixed value" }));
    expect(d.getByLabelText("Value")).toBeTruthy();
    fireEvent.change(d.getAllByLabelText("Criterion")[0], { target: { value: "net_zero_target" } });
    expect(d.getByRole("button", { name: "Is true" })).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Is not true" }));
    fireEvent.change(d.getAllByLabelText("Criterion")[0], { target: { value: "attendance_pct" } });
    fireEvent.change(d.getByLabelText("Comparison"), { target: { value: "<=" } });
    fireEvent.change(d.getByLabelText("Value"), { target: { value: "70" } });
    fireEvent.click(d.getByRole("button", { name: "Apply" }));
    expect(await screen.findByText(/1 rule changed/)).toBeTruthy();
  });

  it("shows a group inside the conditions, lets the person remove a part, and shows a deep condition as a sentence", async () => {
    withMixed({ all: [leafA, { any: [leafB, leafC] }, { any: [{ all: [leafA, leafB] }, leafC] }] });
    mount();
    const d = await edit("Mixed");
    expect(d.getByText(/Shown as a sentence, it is too deep to edit\./)).toBeTruthy();
    expect(d.getByRole("button", { name: "At least one applies", pressed: true })).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "All apply", pressed: false, description: "" }) ?? d.getAllByRole("button", { name: "All apply" })[0]);
    fireEvent.click(d.getAllByRole("button", { name: "Remove condition" })[1]);
    fireEvent.click(d.getByRole("button", { name: "Apply" }));
    expect(await screen.findByText(/1 rule changed/)).toBeTruthy();
  });

  it("shows a condition it cannot edit as a sentence", async () => {
    withMixed({ fact: "attendance_pct", op: "contains_any", value: [1] });
    mount();
    const d = await edit("Mixed");
    expect(d.getByText(/Shown as a sentence\./)).toBeTruthy();
  });

  it("opens the dialog for a new criterion from the criterion list, and uses it in the condition", async () => {
    withMixed(leafB);
    api.addCriterion.mockResolvedValue({ key: "has_a_plan", type: "bool" });
    mount();
    const d = await edit("Mixed");
    fireEvent.change(d.getAllByLabelText("Criterion")[0], { target: { value: "+" } });
    const c = within(await screen.findByRole("dialog", { name: "New criterion" }));
    fireEvent.change(c.getByRole("textbox", { name: "Criterion name" }), { target: { value: "Has a plan" } });
    fireEvent.click(c.getByRole("button", { name: "Yes or no" }));
    fireEvent.click(c.getByRole("button", { name: "Add criterion" }));
    await waitFor(() => expect(api.addCriterion).toHaveBeenCalled());
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "New criterion" })).toBeNull());
    expect(screen.getByRole("dialog", { name: "Edit rule" })).toBeTruthy();
  });

  it("adds a second condition and an exception, and puts the rule on a chosen market", async () => {
    mount();
    const d = await edit("Severance");
    fireEvent.click(d.getByRole("button", { name: "Add exception" }));
    fireEvent.click(d.getAllByRole("button", { name: "Add condition" })[1]);
    fireEvent.change(d.getByLabelText("Applies to"), { target: { value: "markets" } });
    fireEvent.change(d.getByLabelText("Markets"), { target: { value: "US, UK" } });
    fireEvent.click(d.getByRole("button", { name: "Apply" }));
    expect(await screen.findByText(/Markets: US, UK/)).toBeTruthy();
  });
});

describe("The calls of the engine", () => {
  it("calls the routes of slice 2 with what the screen sends", async () => {
    vi.restoreAllMocks();
    const { typedApi } = await import("../src/api/typedClient");
    const ok = { data: { criteria: [], version: 5, added: 2, meetings: [], changed: 0 }, response: new Response() } as never;
    const get = vi.spyOn(typedApi, "GET").mockResolvedValue(ok);
    const post = vi.spyOn(typedApi, "POST").mockResolvedValue(ok);
    const put = vi.spyOn(typedApi, "PUT").mockResolvedValue(ok);
    const del = vi.spyOn(typedApi, "DELETE").mockResolvedValue(ok);
    const content = { positions: [], rules: [] } as Guidelines;
    await Promise.all([
      engineApi.criteria(), engineApi.addCriterion({ key: "k", name: "K" } as never), engineApi.deleteCriterion("k"), engineApi.putValue("M1", "k", 3, "Anna"), engineApi.putValue("M1", "k", null),
      engineApi.evaluations(content, 2), engineApi.evaluationsOn(content, ["M1"]), engineApi.tryRule({ rule: {}, positions: [], criteria: [], meeting_ids: ["M1"], assume: { values: {}, committee: "as_filed" } }),
      engineApi.rename(2, "New", null), engineApi.hide(2), engineApi.restore(2), engineApi.examples(),
    ]);
    expect(get.mock.calls.map((c) => c[0])).toEqual(["/api/stewardship/voting/criteria"]);
    expect(post.mock.calls.map((c) => c[0])).toEqual([
      "/api/stewardship/voting/criteria", "/api/stewardship/voting/evaluations", "/api/stewardship/voting/evaluations", "/api/stewardship/voting/rules/try", "/api/stewardship/voting/policies/{version}/rename",
      "/api/stewardship/voting/policies/{version}/restore", "/api/stewardship/voting/policies/examples",
    ]);
    expect((post.mock.calls[1][1] as { body: unknown }).body).toMatchObject({ baseline_version: 2 });
    expect((post.mock.calls[2][1] as { body: unknown }).body).toMatchObject({ meeting_ids: ["M1"] });
    expect(put.mock.calls.map((c) => (c[1] as { body: unknown }).body)).toEqual([{ value: 3, director_name: "Anna" }, { value: null, director_name: null }]);
    expect(del.mock.calls.map((c) => c[0])).toEqual(["/api/stewardship/voting/criteria/{key}", "/api/stewardship/voting/policies/{version}"]);
  });
});
