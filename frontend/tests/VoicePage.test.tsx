// Spec voice-influence, slice 2: the page VOICE influence against a stubbed API.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import type { Detail, Goal } from "../src/features/stewardiq/voice/api";
import { VoicePage } from "../src/features/stewardiq/voice/VoicePage";
import { classOf } from "../src/features/stewardiq/voice/voice";

const NONE = { request: "no_data", follow_up: "no_data", outcome: "no", clues: "no", obstacle: "no", recognised: "no" } as const;
const goal = (id: string, more: Partial<Goal>): Goal => ({
  objective_id: id, engagement_id: `e-${id}`, company_uuid: `c-${id}`, company: "Alpha Steel", goal: "Set a target for 2030", theme: "Climate transition", request: "set_target",
  goal_type: "Strategic", role: "bilateral", open: true, closed_on: null, level: "2", level_name: "2 Not demonstrable", voice_class: "Signal", criteria: { ...NONE, request: "yes", follow_up: "yes" },
  missing: null, reportable: false, simulated: false, ...more,
});
const GOALS = [
  goal("g1", {}),
  goal("g2", { company: "Beta Power", goal: "Publish Scope 3", request: null, goal_type: null, level: null, level_name: null, voice_class: null, criteria: NONE, missing: "Reason is not recorded" }),
  goal("g3", { company: "Gamma Oil", role: "lead", level: "5", level_name: "5 Recognised", voice_class: "Transformation", open: false, closed_on: "2026-05-01" }),
];
const REQUESTS = [{ key: "set_target", text: "Set a target", goal_type: "Strategic" }, { key: "publish_figure", text: "Publish a figure", goal_type: "Transparency" }];
const RULE = { clues_needed: 3, company_clues_needed: 1, min_days: 30, max_days: 730 };
const kept = { by: "A. Person", at: "2026-03-01T00:00:00Z", excluded: null };
const row = (id: string, more: object) => ({
  id, kind: "contact", day: "2026-02-01", title: `Row ${id}`, type: "Meeting", level: null, answer_requested: null, started_by: null, about_obstacle: null, our_side: null, by_itself: true, why_not: null, excluded: null, ...more,
});
const tests = [
  { id: "1.1", name: "Request on record", criterion: "request", state: "yes", text: "Goal and reason are on record" },
  { id: "4.1", name: "Our added value", criterion: "clues", state: "no_data", text: "Our added value is not recorded" },
  { id: "4A.1", name: "Enough clues", criterion: "clues", state: "no", text: "1 of 5 clues" },
];
let detail: Detail;
let sent: [method: string, path: string, body: Record<string, unknown>][];
let refuse: string | null;
const signIn = (role: string, roles: string[] = []) => setMe({ user_id: "u", name: "u", role, roles, entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  [sent, refuse] = [[], null];
  detail = {
    ...GOALS[1], version: 4, tests, clues: [{ id: 1, name: "Repeated contact", state: "no", text: "1 day" }],
    records: [{ id: "vr1", kind: "change", proven: 1, total: 2, document: "Press release", date: "2026-02-10", source: "https://example.org", version: 0, ...kept }, { id: "vr2", kind: "reason", text: "Risk", source: "Memo", ...kept, excluded: { reason: "Old", by: "B", at: "2026-03-02T00:00:00Z" } }],
    linked: [row("contact:a", {}), row("contact:b", { by_itself: false, excluded: { reason: "Another company", by: "B", at: "2026-03-02T00:00:00Z" } }), row("promise:p", { kind: "promise", type: null, by_itself: false })],
    not_linked: [row("contact:n", { type: null, by_itself: false }), row("contact:x", { why_not: "Notes never count" })],
  } as unknown as Detail;
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  signIn("analyst");
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const path = new URL(request.url).pathname.replace("/api/engagement/desk/voice", "");
    if (request.method !== "GET") {
      sent.push([request.method, decodeURIComponent(path), await request.json()]);
      return refuse ? json({ detail: refuse }, 409) : json({ ...detail, version: 5, level: "1", level_name: "1 No influence" });
    }
    return path === "" ? json({ goals: GOALS, requests: REQUESTS, rule: RULE }) : json(detail);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

const open = (tab?: string) => render(<QueryClientProvider client={createQueryClient()}><VoicePage tab={tab} /></QueryClientProvider>);
const press = (name: string | RegExp, within_: ReturnType<typeof within> | typeof screen = screen) => fireEvent.click(within_.getByRole("button", { name }));
const companies = () => within(screen.getByRole("region", { name: "Engagements" })).queryAllByRole("button").map((b) => b.textContent);
const openGoal = async () => { open(); fireEvent.click(await screen.findByRole("button", { name: "Beta Power" })); await screen.findByText("Records used"); return within(screen.getByRole("dialog")); };
const lastSent = async (n = 1) => { await waitFor(() => expect(sent).toHaveLength(n)); return sent[n - 1]; };
const area = (dialog: ReturnType<typeof within>, name: string) => within(dialog.getByRole("region", { name }));

it("lists every goal with its minimum level, its class and what is missing", async () => {
  open();
  expect(await screen.findByText("At least 2 Not demonstrable")).toBeTruthy();
  expect(screen.getByText("5 Recognised", { selector: "td" })).toBeTruthy(); // the highest level is no minimum
  expect(screen.getByText("Reason is not recorded").className).toBe("dk-amber");
  expect(screen.getByText("1 goal has no goal type yet.")).toBeTruthy();
  expect(screen.getByText(/^2 goals are open/)).toBeTruthy();
});

it("filters by a field of the grid, the role, the missing data and the search (AC-46, AC-70)", async () => {
  open();
  await screen.findByText("At least 2 Not demonstrable");
  const field = "Level 2, Strategic: Signal, 1 goal";
  press(field);
  expect(companies()).toEqual(["Alpha Steel"]);
  press(field);
  expect(companies()).toHaveLength(3);
  press("Level 5, Strategic: Transformation, 1 goal"); // a lead stands with the bilateral ones
  expect(companies()).toEqual(["Gamma Oil"]);
  press("Active support");
  expect(companies()).toHaveLength(3);
  press("Level 5, Strategic: Contributory, 0 goals");
  press("Show all");
  press("Passive support");
  expect(screen.getByText(/^Passive support cannot reach level 4 or 5/)).toBeTruthy();
  press("Needs data, 1");
  expect(companies()).toEqual(["Beta Power"]);
  press("All");
  fireEvent.change(screen.getByLabelText("Company or goal"), { target: { value: "gamma" } });
  expect(companies()).toEqual(["Gamma Oil"]);
});

it("gives the class of the FIR grid", () => {
  expect([classOf(1, "Strategic", "bilateral"), classOf(2, "Strategic", "bilateral"), classOf(5, "Strategic", "passive"), classOf(3, "Transparency", "bilateral"), classOf(3, "Operational", "active"),
    classOf(4, "Transparency", "bilateral"), classOf(4, "Strategic", "active"), classOf(4, "Strategic", "bilateral")]).toEqual(["N/A", "Signal", "Signal", "Signal", "Contributory", "Contributory", "Contributory", "Transformation"]);
});

it("links a contact once its kind is chosen, and shows the level of the answer", async () => {
  const dialog = await openGoal();
  expect(dialog.getByText("No level yet")).toBeTruthy();
  const loose = area(dialog, "Not linked to a goal");
  expect(loose.getByText(/Notes never count/)).toBeTruthy();
  fireEvent.change(loose.getByLabelText("Kind of contact: Row contact:n"), { target: { value: "Board Call" } });
  press("Link to goal", loose);
  expect(await lastSent()).toEqual(["PUT", "/g2/links/contact:n", { version: 4, linked: true, type: "Board Call" }]);
  expect(await dialog.findByText("At least 1 No influence")).toBeTruthy();
});

it("excludes with a reason, uses again and unlinks", async () => {
  const dialog = await openGoal();
  const used = area(dialog, "Records used");
  expect(used.getByText(/Excluded by B on 2 Mar 2026. Reason: Another company/)).toBeTruthy();
  fireEvent.click(used.getAllByRole("button", { name: "Wrong record" })[0]);
  fireEvent.change(used.getByLabelText("What is wrong with this record"), { target: { value: "Wrong day" } });
  press("Exclude", used);
  expect(await lastSent()).toEqual(["POST", "/g2/links/contact:a/exclude", { version: 4, reason: "Wrong day" }]);
  await dialog.findByText("At least 1 No influence");
  press("Use again", used);
  expect(await lastSent(2)).toEqual(["POST", "/g2/links/contact:b/restore", { version: 5 }]);
  press("Unlink", used);
  expect(await lastSent(3)).toEqual(["PUT", "/g2/links/promise:p", { version: 5, linked: false }]);
  const added = area(dialog, "Added by us");
  press("Use again", added);
  expect(await lastSent(4)).toEqual(["POST", "/g2/records/vr2/restore", { version: 5 }]);
  press("Wrong record", added);
  fireEvent.change(added.getByLabelText("What is wrong with this record"), { target: { value: "Old" } });
  press("Exclude", added);
  expect((await lastSent(5)).slice(0, 2)).toEqual(["POST", "/g2/records/vr1/exclude"]);
});

it("records the details of a contact", async () => {
  const dialog = await openGoal();
  press("Details", area(dialog, "Records used"));
  const set = (label: string, value: string) => fireEvent.change(dialog.getByLabelText(label), { target: { value } });
  set("Level of the contact person", "Board / Chair"); set("Started by", "company"); set("We asked for an answer", "yes"); set("About the obstacle", "no"); set("Our side", " A. Weber ");
  press("Save details", dialog);
  expect((await lastSent())[2]).toEqual({ version: 4, linked: true, level: "Board / Chair", started_by: "company", answer_requested: true, about_obstacle: false, our_side: "A. Weber" });
});

it("adds a record with its own fields only, and says why one is refused", async () => {
  const dialog = await openGoal();
  const form = area(dialog, "Add a record");
  const set = (label: string, value: string) => fireEvent.change(form.getByLabelText(label), { target: { value } });
  const kinds = [...form.getByLabelText<HTMLSelectElement>("Record").options].map((o) => o.value);
  expect(kinds).toEqual(["", "reason", "request", "added_value", "obstacle", "obstacle_removed", "recognition"]); // a change is in use; a bilateral goal has no coalition
  refuse = "This term is not in the goal.";
  set("Record", "request"); set("Request", "set_target"); set("Key terms", "target, 2030,");
  press("Add", form);
  expect(await lastSent()).toEqual(["POST", "/g2/records", { version: 4, kind: "request", request: "set_target", terms: ["target", "2030"] }]);
  expect((await dialog.findByRole("alert")).textContent).toBe("This term is not in the goal.");
  refuse = null;
  set("Record", "recognition"); set("Document", "Press release"); set("Date of the document", "2026-03-01"); set("Quote", "We thank you"); set("Source", "Page 2");
  press("Add", form);
  expect((await lastSent(2))[2]).toEqual({ version: 4, kind: "recognition", document: "Press release", date: "2026-03-01", quote: "We thank you", source: "Page 2" });
});

it("keeps what was typed when someone else was faster, and tries again with the version of now", async () => {
  const dialog = await openGoal();
  const form = within(dialog.getByRole("region", { name: "Add a record" }));
  const set = (label: string, value: string) => fireEvent.change(form.getByLabelText(label), { target: { value } });
  set("Record", "added_value"); set("Kind", "Expert"); set("Source", "Memo");
  refuse = "Someone else changed this. Reload and try again.";
  detail = { ...detail, version: 7 };
  fireEvent.click(form.getByRole("button", { name: "Add" }));
  expect(await dialog.findByRole("alert")).toBeTruthy();
  refuse = null;
  await waitFor(() => {
    fireEvent.click(form.getByRole("button", { name: "Add" }));
    expect(sent.at(-1)![2]).toEqual({ version: 7, kind: "added_value", value: "Expert", source: "Memo" });
  });
  await waitFor(() => expect(document.activeElement).toBe(dialog.getByLabelText("Record")));
});

it("asks for terms and names long enough before anything is sent", async () => {
  const dialog = await openGoal();
  fireEvent.change(dialog.getByLabelText("Record"), { target: { value: "request" } });
  const terms = dialog.getByLabelText(/^Key terms/) as HTMLInputElement;
  const fits = (value: string) => { fireEvent.change(terms, { target: { value } }); return terms.validity.valid; };
  expect(["Scope 3", "Scope 3, emissions", "one1,two2,three,four,five5,"].map(fits)).toEqual([true, true, true]);
  expect(["CO2", "Scope 3, ab", "one1,two2,three,four,five5,six66", ","].map(fits)).toEqual([false, false, false, false]);
});

it("shows a viewer no button that changes anything (AC-48)", async () => {
  signIn("viewer");
  const dialog = await openGoal();
  expect(dialog.getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["Close"]);
  expect(dialog.getByRole("link", { name: "Open engagement" }).getAttribute("href")).toBe("#/engagements/e-g2");
});

it("offers the client report to whoever may see holdings (AC-64)", async () => {
  open();
  await screen.findByRole("button", { name: "Download CSV" });
  expect(screen.queryByRole("link", { name: "Client report" })).toBeNull();
  cleanup();
  signIn("analyst", ["holdings_reader"]);
  open();
  expect((await screen.findByRole("link", { name: "Client report" })).getAttribute("href")).toBe(`#/stewardiq/reports/reports/new?year=${new Date().getUTCFullYear()}&kind=voice`);
});

it("shows the rules: 17 tests, five clues, the limits and the requests (AC-47)", async () => {
  open("rules");
  expect(await screen.findByText("730 days")).toBeTruthy();
  expect(document.querySelectorAll(".vo-tests tbody tr:not(.vo-group)")).toHaveLength(17);
  expect(["3 of 5", "30 days", "5 Promise before the change", "Publish a figure"].every((text) => screen.getByText(text))).toBe(true);
});

it("takes colours and corners from the tokens (AC-80)", () => {
  const css = readFileSync("src/features/stewardiq/voice/voice.css", "utf8");
  const values = [...css.matchAll(/([a-z-]+):\s*([^;{}]+);/gi)]; // a selector such as `#main` is no value
  expect(values.length).toBeGreaterThan(100);
  expect(values.filter(([, name, value]) => /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i.test(value) || (name === "border-radius" && /[1-9]/.test(value)))).toEqual([]);
});
