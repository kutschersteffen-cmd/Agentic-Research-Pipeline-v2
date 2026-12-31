// The window "Draft Schema" on the Theme Machine, against a stubbed server.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ThemeLab } from "../src/pages/theme-builder/ThemeLab";
import type { ThemeState } from "../src/pages/theme-builder/themeApi";
import { PanelHost } from "./PanelHost";

HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); };
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.removeAttribute("open"); };

const T = "/api/theme-builder/themes/t1/1";
const DRAFT_URL = `${T}/schema-draft`;
const LATEST = "GET /api/extraction/schemas/sch_t1_v1";
const theme = (over: Partial<ThemeState> = {}) => ({
  taxonomy_id: "t1", version: 1, name: "Electrolyser makers", description: "D.", status: "approved", activities: ["Makes electrolysers"], not_in_theme: [], sources: [], signal_id: null, boxes: 3, boxes_open: 0,
  submitted_by: null, approved_by: "boss", reason: null, run_id: null, run_status: null, new_filings: 0, next_step: "companies", next_text: "Search companies",
  build: { state: "idle", started_at: null, error: null, instruction: "" }, ratings: { rated: 0, unclear: 0, state: "draft", reason: null, sent_at: null, sent_count: 0, submitted_by: null },
  schema: { approved_version: null, approved_by: null, approved_at: null, draft_version: 1 }, ...over,
}) as unknown as ThemeState;
const waiting = () => theme({ next_step: "machine", next_text: "The schema is not approved yet." });
const released = () => theme({ schema: { approved_version: 1, approved_by: "boss", approved_at: "2026-12-30T10:00:00Z", draft_version: null } });
const above = () => theme({ schema: { approved_version: 1, approved_by: "boss", approved_at: "2026-12-30T10:00:00Z", draft_version: 2 } });

const field = (id: string, name: string, extra: object = {}) => ({ field_id: id, name, data_type: "percentage", description: `${name} counts.`, extraction_instructions: `Find ${name}.`, seed_keywords: ["electrolyser"], source_doc_types: [], ...extra });
const value = (activity: string, key: string, name: string, over: object = {}) => ({ field_id: `t1_${activity}_${key}`, key, name, type: "percentage", meaning: `${name} means.`, on: true, changed_here: false, only_here: false, rules: 0, ...over });
const view = (over: object = {}) => ({
  schema: { schema_id: "sch_t1_v1", version: 1, name: "Draft", description: "D.", release_flag: false, fields: [field("t1_a1_rev", "Revenue share"), field("t1_a1_orders", "Orders"), field("t1_a1_own_patents", "Patents", { data_type: "string" }), field("t1_a1_stage_commercial", "Makes electrolysers: commercial-stage evidence", { data_type: "boolean" })] },
  choice_version: 3, approved: null, source: "graph", copied_from: null, preset: "recommended", standard_missing: 0, template_missing: [],
  groups: [
    { id: "business", name: "Business activity", question: "How big is this business today?", for_all: [{ key: "rev", name: "Revenue share", on: true, differs: 0 }, { key: "orders", name: "Orders", on: false, differs: 1 }],
      activities: [{ activity_id: "a1", name: "Makes electrolysers", values: [value("a1", "rev", "Revenue share"), value("a1", "orders", "Orders", { on: true, changed_here: true }), value("a1", "stage_commercial", "On the market", { type: "boolean" })] },
        { activity_id: "a2", name: "Mines platinum", values: [value("a2", "rev", "Revenue share"), value("a2", "orders", "Orders", { on: false })] }] },
  ],
  own: { a1: [{ field_id: "t1_a1_own_patents", name: "Patents", type: "string", on: true, rules: 0 }] }, other: [],
  ...over,
});

type Handler = unknown | ((body: never) => unknown);
let answers: Record<string, Handler>;
let calls: { what: string; body: unknown }[];
class Refused { constructor(readonly status: number, readonly detail: string) {} }

beforeEach(() => {
  calls = [];
  answers = {
    "GET /api/theme-builder/profiles": [], "GET /api/theme-builder/studies": [], [`GET ${T}/stages`]: null, "GET /api/theme-builder/themes": [],
    [`GET ${T}`]: waiting(), [`GET ${T}/schema`]: null, "GET /api/theme-graph/t1/1": { nodes: [], edges: [], entries: [] },
    "GET /api/rd-lab/universe-sources": { sources: [] }, [`GET ${DRAFT_URL}`]: view(),
    "GET /api/extraction/schemas": [{ schema_id: "sch_key", version: 1, name: "Key financials", release_flag: true, saved_at: "2026-12-01T00:00:00Z", field_count: 7 }],
  };
  setMe({ user_id: "bo", name: "Bo Berg", display_name: "Bo", role: "approver" } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    const body = text.startsWith("{") ? JSON.parse(text) : undefined;
    if (request.method !== "GET") calls.push({ what, body });
    const answer = answers[what];
    const value = await (typeof answer === "function" ? answer(body) : answer);
    if (value === undefined || value instanceof Refused) return Response.json({ detail: value?.detail ?? `no answer for ${what}` }, { status: value?.status ?? 404 });
    return Response.json(value);
  });
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); vi.restoreAllMocks(); window.location.hash = ""; sessionStorage.clear(); });

const open = (hash = "#/rdLab/machine/t1/1") => {
  window.location.hash = hash;
  render(<HashRouter><QueryClientProvider client={createQueryClient()}><PanelHost><ThemeLab onSendUniverse={() => undefined} /></PanelHost></QueryClientProvider></HashRouter>);
};
const press = async (name: string | RegExp) => fireEvent.click(await screen.findByRole("button", { name }));
const sent = (what: string, n = 0) => waitFor(() => { const all = calls.filter((c) => c.what === what); expect(all.length, `${what} in ${JSON.stringify(calls.map((c) => c.what))}`).toBeGreaterThan(n); return all[n].body as Record<string, unknown>; });
const window_ = async () => { await press(/Draft Schema|Edit Schema|^Schema$/); return within(await screen.findByRole("dialog")); };

describe("Theme Machine, the buttons around the schema", () => {
  it("only a draft waits: Draft Schema in blue, Next: Companies off and says why", async () => {
    open();
    const next = await screen.findByRole("button", { name: "Next: Companies" });
    expect((next as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Approve the schema first.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Draft Schema" })).toBeTruthy();
  });
  it("an approved schema: Edit Schema, and Next: Companies leads on", async () => {
    answers[`GET ${T}`] = released();
    open();
    expect(await screen.findByRole("button", { name: "Edit Schema" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Next: Companies" }).getAttribute("href")).toBe("#/rdLab/companies/t1/1");
  });
  it("a draft above an approved version: runs keep using the approved one", async () => {
    answers[`GET ${T}`] = above();
    open();
    expect(await screen.findByText("Runs use version 1 until you approve this draft.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Draft Schema" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Next: Companies" })).toBeTruthy();
  });
  it("a theme that is not approved only previews the schema, without a switch or a foot (AC-66)", async () => {
    answers[`GET ${T}`] = theme({ status: "draft", next_step: "machine", schema: undefined as never });
    open();
    const win = await window_();
    expect(await win.findByText("What the schema gets for each activity", { selector: "th" })).toBeTruthy();
    expect(win.queryByRole("switch")).toBeNull();
    expect(win.queryByRole("button", { name: /approve schema/i })).toBeNull();
  });
});

describe("the window Draft Schema", () => {
  it("shows the head, the groups with their counts, and one change per click", async () => {
    answers[`PUT ${DRAFT_URL}`] = view();
    open();
    const win = await window_();
    expect(await win.findByText("2 activities, 4 values", { exact: false })).toBeTruthy();
    expect(win.getByText("Runs do not read these values yet.")).toBeTruthy();
    expect(win.getByText("1 activity differs")).toBeTruthy();
    expect(win.getByText("1 of 2 on")).toBeTruthy();
    fireEvent.click(win.getAllByRole("switch", { name: "Orders" })[0]);
    expect(await sent(`PUT ${DRAFT_URL}`)).toMatchObject({ all: { orders: true }, choice_version: 3 });
    expect(await win.findByText("Draft saved.")).toBeTruthy();
  });
  it("sets a whole group and a preset", async () => {
    answers[`PUT ${DRAFT_URL}`] = view({ preset: "all" });
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("checkbox", { name: "Business activity for all activities, all values" }));
    expect(await sent(`PUT ${DRAFT_URL}`)).toMatchObject({ all: { rev: true, orders: true } });
    fireEvent.click(win.getByRole("button", { name: "None" }));
    expect(await sent(`PUT ${DRAFT_URL}`, 1)).toMatchObject({ preset: "none" });
  });
  it("folds the block for all activities into a summary", async () => {
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: "Fold" }));
    expect(win.getByText("Business activity 1 of 2")).toBeTruthy();
    fireEvent.click(win.getByRole("button", { name: "Unfold" }));
    expect(win.getByRole("group", { name: "Choice of values" })).toBeTruthy();
  });
  it("opens one activity, marks what differs and goes back to the settings for all", async () => {
    answers[`PUT ${DRAFT_URL}`] = view();
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: /Makes electrolysers/ }));
    expect(win.getByText("Changed here")).toBeTruthy();
    expect(win.getByText("Your own values")).toBeTruthy();
    fireEvent.click(win.getByRole("button", { name: "Back to the settings for all" }));
    expect(await sent(`PUT ${DRAFT_URL}`)).toMatchObject({ activity: "a1", reset: true });
    fireEvent.click(win.getByRole("button", { name: /Mines platinum/ }));
    expect(win.queryByText("Your own values")).toBeNull();
    expect(win.queryByText("Changed here")).toBeNull();
    expect(win.queryByRole("button", { name: "Back to the settings for all" })).toBeNull();
  });
  it("adds an own value for one activity through the draft of the schema", async () => {
    answers["PUT /api/extraction/schemas/sch_t1_v1/draft"] = view().schema;
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: /Mines platinum/ }));
    fireEvent.click(win.getByRole("button", { name: "Add your own value" }));
    const add = win.getByRole("button", { name: "Add value" });
    expect((add as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(win.getByLabelText("Name"), { target: { value: "Mine depth" } });
    fireEvent.change(win.getByLabelText("What ARP should look for"), { target: { value: "The depth of the mine in metres." } });
    fireEvent.click(add);
    const body = await sent("PUT /api/extraction/schemas/sch_t1_v1/draft") as { schema: { fields: { field_id: string; name: string }[] } };
    expect(body.schema.fields.at(-1)).toMatchObject({ field_id: "t1_a2_own_mine_depth", name: "Mine depth" });
  });
  it("leaves the guard sentences out of the table, only when the text starts with them, and keeps the rest of each", async () => {
    const guard = "Extract only what the company explicitly states about this specific activity, with a verbatim quote. Never estimate, infer or compute a value.";
    const base = view();
    const text = [`${guard} Count Revenue share here.`, "Look for e.g. 'x statement). Then e.g. 5%).", `${guard}`, "Find Patents."];
    answers[`GET ${DRAFT_URL}`] = view({ schema: { ...base.schema, fields: base.schema.fields.map((f, i) => ({ ...f, extraction_instructions: text[i] })) } });
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: "Fields" }));
    const table = within(win.getByRole("table", { name: "Makes electrolysers" }));
    expect(table.getByText("Count Revenue share here.")).toBeTruthy();
    expect(table.getByText("Look for e.g. 'x statement). Then e.g. 5%).")).toBeTruthy();
    expect(table.getByText(guard)).toBeTruthy();
    expect(table.queryByText(new RegExp(`^${guard}.+`))).toBeNull();
  });
  it("shows the fields as a table; a value that is on opens in the field window of the Schema Workbench, and a change is stored", async () => { // schema-template AC-34
    let stored = view().schema;
    answers[LATEST] = () => stored;
    answers["PUT /api/extraction/schemas/sch_t1_v1/draft"] = (body: { schema: typeof stored }) => (stored = body.schema);
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: "Fields" }));
    const off = within(win.getByRole("table", { name: "Mines platinum" })).getByText("Orders").closest("tr")!;
    expect(off.getAttribute("tabindex")).toBeNull(); // a value that is off has no field yet
    fireEvent.click(within(win.getByRole("table", { name: "Makes electrolysers" })).getByText("Revenue share"));
    const field_ = within(await screen.findByRole("dialog", { name: "Revenue share" }));
    expect(field_.getByText("Find Revenue share.")).toBeTruthy();
    fireEvent.click(field_.getByRole("button", { name: "Edit field" }));
    expect(field_.getByRole("group", { name: "Check rules" })).toBeTruthy();
    fireEvent.click(field_.getByRole("radio", { name: /^A part of it/ }));
    fireEvent.change(field_.getByLabelText("What counts"), { target: { value: "Only sales of electrolysers." } });
    fireEvent.click(screen.getAllByRole("button", { name: "Close" }).at(-1)!);
    fireEvent.click(await screen.findByRole("button", { name: "Keep editing" }));
    fireEvent.click(field_.getByRole("button", { name: "Save" }));
    const body = await sent("PUT /api/extraction/schemas/sch_t1_v1/draft") as { schema: { fields: object[] } };
    expect(body.schema.fields[0]).toMatchObject({ field_id: "t1_a1_rev", extraction_instructions: "Only sales of electrolysers.", whose: "part" });
    expect(await field_.findByText("Only sales of electrolysers.")).toBeTruthy(); // read again, no longer the form
  });
  it("shows the rules of the Schema Workbench in three levels, without its Test and Release", async () => { // schema-template AC-35
    answers[LATEST] = view().schema;
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: /^Rules/ }));
    fireEvent.click(await win.findByRole("button", { name: "New rule" }));
    const applies = within(win.getByLabelText("Applies to"));
    expect(applies.getAllByRole("option").map((o) => o.textContent)).toEqual(["All activities", "Across activities", "Makes electrolysers", "Mines platinum"]);
    for (const name of ["Fields", "Test", "Release"]) expect(within(win.getByRole("region", { name: "Schema" })).queryByRole("button", { name })).toBeNull();
  });
  it("says what a schema from before lacks and adds it by one click, after asking when values were read (AC-36)", async () => {
    answers[LATEST] = view().schema;
    answers[`GET ${DRAFT_URL}`] = view({ standard_missing: 5, template_missing: ["Orders", "Backlog"] });
    answers[`GET ${T}/values`] = { state: "finished", fields: [], rows: [{ company_id: "A" }, { company_id: "B" }], missing: 0, schema_version: 1 };
    answers[`POST ${DRAFT_URL}/standard-rules`] = { added: 5, draft: view() };
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: /^Rules/ }));
    expect(await win.findByText("5 standard rules are not in this schema. 2 values do not say yet whose number they are.")).toBeTruthy();
    await waitFor(() => expect((win.getByRole("button", { name: "Add them" }) as HTMLButtonElement).disabled).toBe(false)); // it waits for the values: whether they were read decides whether it asks
    fireEvent.click(win.getByRole("button", { name: "Add them" }));
    const question = within(await screen.findByRole("alertdialog", { name: "Add them?" }));
    expect(question.getByText("The values of 2 companies will be read again with the next reading.")).toBeTruthy();
    fireEvent.click(question.getByRole("button", { name: "Add them" }));
    expect(await win.findByText("5 rules added.")).toBeTruthy();
    expect(win.queryByRole("button", { name: "Add them" })).toBeNull();
    expect(calls.filter((c) => c.what === `POST ${DRAFT_URL}/standard-rules`)).toHaveLength(1);
  });
  it("adds the standard rules without a question when no value was read, and shows a viewer the line without a button", async () => {
    answers[LATEST] = view().schema;
    answers[`GET ${DRAFT_URL}`] = view({ standard_missing: 1, template_missing: [] });
    answers[`GET ${T}/values`] = { state: "not_started", fields: [], rows: [], missing: 6, schema_version: 1 };
    answers[`POST ${DRAFT_URL}/standard-rules`] = { added: 1, draft: view() };
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: /^Rules/ }));
    expect(await win.findByText("1 standard rule is not in this schema.")).toBeTruthy();
    await waitFor(() => expect((win.getByRole("button", { name: "Add them" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(win.getByRole("button", { name: "Add them" }));
    expect(await win.findByText("1 rule added.")).toBeTruthy();
    cleanup();
    setMe({ user_id: "vi", display_name: "Vi", role: "viewer" } as never);
    answers[`GET ${DRAFT_URL}`] = view({ standard_missing: 1, template_missing: [] });
    open();
    const again = await window_();
    fireEvent.click(await again.findByRole("button", { name: /^Rules/ }));
    expect(await again.findByText("1 standard rule is not in this schema.")).toBeTruthy();
    expect(again.queryByRole("button", { name: "Add them" })).toBeNull();
  });
  it("names the values in a rule as the window names them", async () => {
    answers[LATEST] = view().schema;
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: /^Rules/ }));
    fireEvent.click(await win.findByRole("button", { name: "New rule" }));
    fireEvent.click(win.getByRole("tab", { name: "Needs another field" }));
    const needed = win.getByLabelText("this field needs one too");
    expect(within(needed).getByRole("option", { name: /^On the market/ })).toBeTruthy();
    expect(within(needed).queryByRole("option", { name: /commercial-stage evidence/i })).toBeNull();
  });
  it("adds a rule for all activities to each one that has its values, and says how many lack one", async () => {
    const amounts = (a: string) => [field(`t1_${a}_rev`, `${a}: revenue`, { data_type: "number" }), field(`t1_${a}_orders`, `${a}: orders`, { data_type: "number" })];
    const three = ["a1", "a2", "a3"].map((id) => ({ activity_id: id, name: id, values: [] }));
    let stored = { ...view().schema, fields: [...amounts("a1"), ...amounts("a2"), amounts("a3")[0]] };
    answers[`GET ${DRAFT_URL}`] = () => view({ schema: stored, own: {}, groups: [{ ...view().groups[0], activities: three }] });
    answers[LATEST] = () => stored;
    answers["PUT /api/extraction/schemas/sch_t1_v1/draft"] = (body: { schema: typeof stored }) => (stored = body.schema);
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: /^Rules/ }));
    fireEvent.click(await win.findByRole("button", { name: "New rule" }));
    fireEvent.change(win.getByLabelText("Field"), { target: { value: "t1_a1_orders" } });
    fireEvent.change(win.getByLabelText("Other field"), { target: { value: "t1_a1_rev" } });
    fireEvent.click(win.getByRole("button", { name: "Add rule" }));
    expect(await win.findByText(/Added to 2 of 3 activities\. One lacks a value\./)).toBeTruthy();
    const rules = within(win.getByRole("table", { name: "Rules" }));
    expect(rules.getByText("Orders is not larger than revenue")).toBeTruthy(); // the same in both: one row
    fireEvent.change(win.getByLabelText("Show"), { target: { value: "a2" } });
    expect(rules.getByText("a2: orders is not larger than a2: revenue")).toBeTruthy();
    expect(rules.queryByText("a1: orders is not larger than a1: revenue")).toBeNull();
  });
  it("takes the values from a schema you have, and brings the groups back with Theme Graph", async () => {
    const copied = view({ source: "schema", copied_from: { schema_id: "sch_key", version: 1, name: "Key financials" }, groups: [{ id: "copied", name: "Key financials", question: "", for_all: [], activities: [], values: [{ field_id: "k1", key: "k1", name: "Total revenue", type: "currency_amount", meaning: "", on: true }] }], own: {} });
    answers[`PUT ${DRAFT_URL}`] = (body: { source?: string }) => (body.source === "schema" ? copied : view());
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: "A schema you have" }));
    fireEvent.click(await win.findByRole("button", { name: /Key financials/ }));
    expect(await sent(`PUT ${DRAFT_URL}`)).toMatchObject({ source: "schema", schema_id: "sch_key", version: 1 });
    expect(await win.findByText("Total revenue")).toBeTruthy();
    fireEvent.click(win.getByRole("button", { name: "Theme Graph" }));
    expect(await sent(`PUT ${DRAFT_URL}`, 1)).toMatchObject({ source: "graph" });
    expect(await win.findByText("Business activity", { selector: "h4" })).toBeTruthy();
  });
});

describe("the view Rules with several activities", () => {
  const names: Record<string, string> = { a1: "Makes electrolysers", a2: "Mines platinum" };
  const share = (a: string, max: number) => field(`t1_${a}_share`, `${names[a]}: share`, { check_config: { max_value: max } });
  const arrange = (maxes: [number, number]) => {
    let stored = { ...view().schema, fields: [share("a1", maxes[0]), share("a2", maxes[1])] };
    answers[`GET ${DRAFT_URL}`] = () => view({ schema: stored, own: {} });
    answers[LATEST] = () => stored;
    answers["PUT /api/extraction/schemas/sch_t1_v1/draft"] = (body: { schema: typeof stored }) => (stored = body.schema);
    return () => stored;
  };
  const inList = (win: ReturnType<typeof within>, text: string) => within(win.getByRole("table", { name: "Rules" })).getByText(text);
  const rules = async () => {
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: /^Rules/ }));
    await win.findByRole("table", { name: "Rules" });
    return win;
  };
  it("shows a rule that is the same in both activities once, and each activity by itself (AC-30)", async () => {
    arrange([100, 100]);
    const win = await rules();
    const table = within(await win.findByRole("table", { name: "Rules" }));
    expect(table.getByText("Share is at most 100 %")).toBeTruthy();
    expect(table.getAllByText(/is at most/)).toHaveLength(1);
    expect(table.getByText("Each value").parentElement?.textContent).toContain("1");
    fireEvent.change(win.getByLabelText("Show"), { target: { value: "a2" } });
    expect(table.getByText("Mines platinum: share is at most 100 %")).toBeTruthy();
  });
  it("says that activities differ and shows one row each (AC-32)", async () => {
    arrange([100, 90]);
    const win = await rules();
    const table = within(await win.findByRole("table", { name: "Rules" }));
    expect(table.getByText("Makes electrolysers: share is at most 100 %")).toBeTruthy();
    expect(table.getByText("Mines platinum: share is at most 90 %")).toBeTruthy();
    expect(table.getAllByText(/2 activities differ/)).toHaveLength(2);
    expect(table.getByText("Each value").parentElement?.textContent).toContain("1"); // counted once
  });
  it("puts activities that read the same in one row and the odd one beside it", async () => {
    const three = ["a1", "a2", "a3"].map((id) => ({ activity_id: id, name: id, values: [] }));
    const stored = { ...view().schema, fields: [["a1", 100], ["a2", 100], ["a3", 90]].map(([a, max]) => field(`t1_${a}_share`, `${a}: share`, { check_config: { max_value: max } })) };
    answers[`GET ${DRAFT_URL}`] = () => view({ schema: stored, own: {}, groups: [{ ...view().groups[0], activities: three }] });
    answers[LATEST] = () => stored;
    const win = await rules();
    const table = within(await win.findByRole("table", { name: "Rules" }));
    expect(table.getByText("Share is at most 100 %")).toBeTruthy();
    expect(table.getByText(/2 of 3 activities/)).toBeTruthy();
    expect(table.getByText("a3: share is at most 90 %")).toBeTruthy();
    expect(table.getByText(/differs from the others/)).toBeTruthy();
  });
  it("changes the rule in all activities when All activities is shown, in one only when one is shown (AC-31, AC-32)", async () => {
    const stored = arrange([100, 100]);
    const win = await rules();
    fireEvent.click(inList(win, "Share is at most 100 %"));
    fireEvent.click(await win.findByRole("button", { name: "Edit rule" }));
    expect(win.getByText(/saved in all 2 activities/i)).toBeTruthy();
    fireEvent.change(win.getByLabelText("Highest value"), { target: { value: "90" } });
    fireEvent.click(win.getByRole("button", { name: "Save" }));
    expect(await win.findByText(/Saved in 2 activities/)).toBeTruthy();
    expect(stored().fields.map((f) => (f as { check_config?: { max_value?: number } }).check_config?.max_value)).toEqual([90, 90]);
    fireEvent.change(win.getByLabelText("Show"), { target: { value: "a1" } });
    fireEvent.click(await waitFor(() => inList(win, "Makes electrolysers: share is at most 90 %")));
    fireEvent.click(await win.findByRole("button", { name: "Edit rule" }));
    fireEvent.change(win.getByLabelText("Highest value"), { target: { value: "80" } });
    fireEvent.click(win.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(stored().fields.map((f) => (f as { check_config?: { max_value?: number } }).check_config?.max_value)).toEqual([80, 90]));
  });
  it("deletes in all activities and brings it back with Undo (AC-35)", async () => {
    const stored = arrange([100, 100]);
    const win = await rules();
    fireEvent.click(inList(win, "Share is at most 100 %"));
    fireEvent.click(await win.findByRole("button", { name: "Edit rule" }));
    fireEvent.click(win.getByRole("button", { name: /Delete/ }));
    expect(win.getByText(/deleted in all 2 activities/i)).toBeTruthy();
    fireEvent.click(win.getByRole("button", { name: "Delete rule" }));
    expect(await win.findByText(/Rule deleted in 2 activities/)).toBeTruthy();
    expect(stored().fields.every((f) => !(f as { check_config?: unknown }).check_config?.max_value)).toBe(true);
    fireEvent.click(win.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(stored().fields.map((f) => (f as { check_config?: { max_value?: number } }).check_config?.max_value)).toEqual([100, 100]));
  });
  it("writes a rule across activities once and says so (AC-34)", async () => {
    const stored = arrange([100, 100]);
    const win = await rules();
    fireEvent.click(await win.findByRole("button", { name: "New rule" }));
    fireEvent.change(win.getByLabelText("Applies to"), { target: { value: "across" } });
    fireEvent.change(win.getByLabelText("Field"), { target: { value: "t1_a1_share" } });
    fireEvent.change(win.getByLabelText("Other field"), { target: { value: "t1_a2_share" } });
    fireEvent.click(win.getByRole("button", { name: "Add rule" }));
    expect(await win.findByText("Rule added across activities.")).toBeTruthy();
    expect(stored().fields.filter((f) => JSON.stringify(f).includes("le_of"))).toHaveLength(1);
    fireEvent.click(within(await win.findByRole("table", { name: "Rules" })).getByText(/Makes electrolysers: share is not larger than Mines platinum: share/));
    expect(within(win.getByRole("region", { name: "Rule" })).getByText("Across activities")).toBeTruthy();
  });
});

describe("the window, when it goes wrong or a person may not act", () => {
  it("says what went wrong and tries again", async () => {
    let n = 0;
    answers[`PUT ${DRAFT_URL}`] = () => (n++ === 0 ? new Refused(500, "The server is busy.") : view());
    open();
    const win = await window_();
    fireEvent.click((await win.findAllByRole("switch", { name: "Orders" }))[0]);
    expect(await win.findByText(/The server is busy\./)).toBeTruthy();
    fireEvent.click(win.getByRole("button", { name: "Try again" }));
    expect(await win.findByText("Draft saved.")).toBeTruthy();
  });
  it("puts a switch back where it was when the save fails, also when a second change followed at once", async () => {
    answers[`PUT ${DRAFT_URL}`] = new Refused(500, "The server is busy.");
    open();
    const win = await window_();
    const orders = (await win.findAllByRole("switch", { name: "Orders" }))[0];
    expect(orders.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(orders);
    fireEvent.click(win.getAllByRole("switch", { name: "Revenue share" })[0]);
    await win.findByText(/The server is busy\./);
    await waitFor(() => expect(win.getAllByRole("switch", { name: "Orders" })[0].getAttribute("aria-checked")).toBe("false"));
    expect(win.getAllByRole("switch", { name: "Revenue share" })[0].getAttribute("aria-checked")).toBe("true");
  });
  it("tells that someone else changed the schema, and loads it again", async () => {
    answers[`PUT ${DRAFT_URL}`] = new Refused(409, "Draft was changed since you opened it. Reload before saving.");
    open();
    const win = await window_();
    fireEvent.click((await win.findAllByRole("switch", { name: "Orders" }))[0]);
    expect(await win.findByText(/Someone changed this schema\. Load it again\./)).toBeTruthy();
    fireEvent.click(win.getByRole("button", { name: "Load again" }));
    await waitFor(() => expect(win.queryByText(/Someone changed this schema/)).toBeNull());
  });
  it("tells an analyst that an approver has to approve, and keeps the switches", async () => {
    setMe({ user_id: "ana", display_name: "Ana", role: "analyst" } as never);
    open();
    const win = await window_();
    expect(await win.findByText("An approver has to approve this schema.")).toBeTruthy();
    expect(win.queryByRole("button", { name: /approve schema/i })).toBeNull();
    expect((win.getAllByRole("switch", { name: "Orders" })[0] as HTMLButtonElement).disabled).toBe(false);
  });
  it("shows a viewer the schema without a foot and without a way to change it", async () => {
    setMe({ user_id: "vi", display_name: "Vi", role: "viewer" } as never);
    open();
    const win = await window_();
    expect(await win.findByText("Runs do not read these values yet.")).toBeTruthy();
    expect(win.queryByText("An approver has to approve this schema.")).toBeNull();
    expect((win.getAllByRole("switch", { name: "Orders" })[0] as HTMLButtonElement).disabled).toBe(true);
    expect((win.getByRole("button", { name: "A schema you have" }) as HTMLButtonElement).disabled).toBe(true);
  });
  it("asks before it throws a draft away, and goes back to the approved version", async () => {
    answers[`GET ${T}`] = above();
    answers[`GET ${DRAFT_URL}`] = view({ approved: { version: 1, released_by: "boss", released_at: "2026-12-30T10:00:00Z" } });
    answers[`POST ${DRAFT_URL}/discard`] = view({ schema: { ...view().schema, release_flag: true, version: 1 } });
    open();
    const win = await window_();
    fireEvent.click(await win.findByRole("button", { name: "Back to version 1" }));
    const question = within(await screen.findByRole("alertdialog", { name: "Discard this draft?" }));
    fireEvent.click(question.getByRole("button", { name: "Keep it" }));
    expect(calls.find((c) => c.what === `POST ${DRAFT_URL}/discard`)).toBeUndefined();
    fireEvent.click(await win.findByRole("button", { name: "Back to version 1" }));
    fireEvent.click(within(await screen.findByRole("alertdialog", { name: "Discard this draft?" })).getByRole("button", { name: "Discard" }));
    expect(await sent(`POST ${DRAFT_URL}/discard`)).toEqual({ choice_version: 3 });
  });
});

describe("approving the schema", () => {
  it("lets an approver approve it: the check shows who and when, Next: Companies follows", async () => {
    const draft = view().schema;
    answers["POST /api/extraction/schemas/sch_t1_v1/versions/1/release"] = () => {
      answers[`GET ${DRAFT_URL}`] = view({ schema: { ...draft, release_flag: true }, approved: { version: 1, released_by: "bo", released_at: "2026-12-30T10:00:00Z" } });
      answers[`GET ${T}`] = released();
      return draft;
    };
    open();
    const win = await window_();
    const hold = await win.findByRole("button", { name: "Hold to approve schema" });
    fireEvent.click(hold);
    fireEvent.click(await win.findByRole("button", { name: "Press again to confirm" }));
    expect(await sent("POST /api/extraction/schemas/sch_t1_v1/versions/1/release")).toMatchObject({ expected: draft });
    expect(await win.findByText("Schema version 1 is approved")).toBeTruthy();
    expect(win.getByText(/^By Bo Berg,/)).toBeTruthy();
    expect(win.getByRole("link", { name: "Next: Companies" }).getAttribute("href")).toBe("#/rdLab/companies/t1/1");
    fireEvent.click(win.getAllByRole("button", { name: "Close" }).at(-1)!);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
  it("shows an approved schema with its version, and no hold to approve", async () => {
    answers[`GET ${T}`] = released();
    answers[`GET ${DRAFT_URL}`] = view({ schema: { ...view().schema, release_flag: true }, approved: { version: 1, released_by: "boss", released_at: "2026-12-30T10:00:00Z" } });
    open();
    const win = await window_();
    expect(await win.findByText("Schema, version 1", { selector: "h3" })).toBeTruthy();
    expect(win.queryByRole("button", { name: /approve schema/i })).toBeNull();
    expect(win.getByRole("link", { name: "Open in Schema Workbench" }).getAttribute("href")).toContain("sch_t1_v1");
  });
  it("leaves the foot out when an approved schema has nothing to say, and counts one activity as one", async () => {
    answers[`GET ${T}`] = released();
    answers[`GET ${DRAFT_URL}`] = view({ schema: { ...view().schema, release_flag: true }, approved: { version: 1, released_by: "boss", released_at: "2026-12-30T10:00:00Z" } });
    open();
    const win = await window_();
    expect(await win.findByText("Schema, version 1", { selector: "h3" })).toBeTruthy();
    expect(win.queryByRole("status")).toBeNull();
    expect(win.getByText("2 activities, 4 values", { exact: false })).toBeTruthy();
    cleanup();
    const one = view().groups[0];
    answers[`GET ${DRAFT_URL}`] = view({ schema: { ...view().schema, release_flag: true, fields: view().schema.fields?.slice(0, 1) }, approved: { version: 1, released_by: "boss", released_at: "2026-12-30T10:00:00Z" }, groups: [{ ...one, activities: one.activities.slice(0, 1) }] });
    open();
    expect(await (await window_()).findByText("1 activity, 1 value", { exact: false })).toBeTruthy();
  });
});
