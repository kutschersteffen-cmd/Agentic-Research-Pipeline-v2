// The Extraction Profile of a theme on the Theme Machine: the line, the window, and the way from the approved schema into it (spec theme-lab-extraction-profile, slice 2).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { profileLine } from "../src/pages/theme-lab/profile-window/profileApi";
import { ThemeLab } from "../src/pages/theme-builder/ThemeLab";
import type { ThemeState } from "../src/pages/theme-builder/themeApi";
import { PanelHost } from "./PanelHost";

HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); };
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.removeAttribute("open"); };

const T = "/api/theme-builder/themes/t1/1";
const PROFILE_URL = `${T}/extraction-profile`;
const NONE = { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null, reading: null, pages_per_field: null, read_together: null, fields_per_call: null, ask_again: null, second_model: null, critical_review: null, quote_match: null, tagged_first: null, vision_model: null };
const STANDARD = { mode: "normal", passages_per_field: 12, batch_size: 0, send_below_score: 0.6, cost_limit_usd: 25, ocr: "auto", model: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null, reading: null, pages_per_field: null, read_together: null, fields_per_call: null, ask_again: null, second_model: null, critical_review: null, quote_match: null, tagged_first: null, vision_model: null };
const QUICK = { ...STANDARD, mode: "cheap", passages_per_field: 3, send_below_score: 0.5 };
const PROFILES = [{ name: "Standard", default: true, settings: STANDARD }, { name: "Quick", default: false, settings: QUICK }];
const THEME_BASE = { ...STANDARD, batch_size: 8 }; // a theme reads eight values to a call where the profile reads one
const shown = (name: string, base: object, overrides: Record<string, unknown> = {}, more: object = {}) => {
  const changed = Object.keys(overrides).length > 0;
  return { profile: name, overrides, settings: { ...base, ...overrides }, base, label: changed ? `${name} (changed)` : name, app: {}, last_run: null, missing_profile: null, problem: null, ...more };
};
const theme = (over: Partial<ThemeState> = {}) => ({
  taxonomy_id: "t1", version: 1, name: "Electrolyser makers", description: "D.", status: "approved", activities: ["Makes electrolysers"], not_in_theme: [], sources: [], signal_id: null, boxes: 3, boxes_open: 0,
  submitted_by: null, approved_by: "boss", reason: null, run_id: null, run_status: null, new_filings: 0, next_step: "companies", next_text: "Search companies",
  build: { state: "idle", started_at: null, error: null, instruction: "" }, ratings: { rated: 0, unclear: 0, state: "draft", reason: null, sent_at: null, sent_count: 0, submitted_by: null },
  schema: { approved_version: 1, approved_by: "boss", approved_at: "2026-12-30T10:00:00Z", draft_version: null }, ...over,
}) as unknown as ThemeState;
const waiting = () => theme({ next_step: "machine", next_text: "The schema is not approved yet.", schema: { approved_version: null, approved_by: null, approved_at: null, draft_version: 1 } as never });
const draft = { schema_id: "sch_t1_v1", version: 1, name: "Draft", description: "D.", release_flag: false, fields: [] };
const draftView = (over: object = {}) => ({ schema: draft, choice_version: 3, approved: null, source: "graph", copied_from: null, preset: "recommended", groups: [{ id: "business", name: "Business activity", question: "?", for_all: [], activities: [{ activity_id: "a1", name: "Makes electrolysers", values: [] }] }], own: {}, other: [], ...over });

type Handler = unknown | ((body: never) => unknown);
let answers: Record<string, Handler>;
let calls: { what: string; body: unknown }[];
let stored: ReturnType<typeof shown>;

beforeEach(() => {
  calls = [];
  stored = shown("Standard", THEME_BASE);
  answers = {
    "GET /api/theme-builder/profiles": [], "GET /api/theme-builder/studies": [], [`GET ${T}/stages`]: null, "GET /api/theme-builder/themes": [], [`GET ${T}`]: theme(), [`GET ${T}/schema`]: null,
    "GET /api/theme-graph/t1/1": { nodes: [], edges: [], entries: [] }, "GET /api/rd-lab/universe-sources": { sources: [] },
    "GET /api/argus/profiles": { profiles: PROFILES }, "GET /api/argus/profiles/app-settings": { normal: {}, cheap: {}, max: {} }, "GET /api/extraction/pipeline": { modes: {} },
    [`GET ${PROFILE_URL}`]: () => stored,
    [`PUT ${PROFILE_URL}`]: (body: { profile: string; overrides: Record<string, unknown> }) => {
      const base = body.profile === "Quick" ? { ...QUICK, batch_size: 8 } : THEME_BASE;
      const set = Object.fromEntries(Object.entries(body.overrides).filter(([, v]) => v != null));
      stored = shown(body.profile, base, set);
      return stored;
    },
  };
  setMe({ user_id: "bo", name: "Bo Berg", display_name: "Bo", role: "analyst" } as never);
  answers["GET /api/me"] = { user_id: "bo", name: "Bo Berg", display_name: "Bo", role: "analyst" };
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    const body = text.startsWith("{") ? JSON.parse(text) : undefined;
    if (request.method !== "GET") calls.push({ what, body });
    const answer = answers[what];
    const value = typeof answer === "function" ? await answer(body) : answer;
    if (value === undefined) return Response.json({ detail: `no answer for ${what}` }, { status: 404 });
    return Response.json(value);
  });
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); vi.restoreAllMocks(); window.location.hash = ""; sessionStorage.clear(); });

const open = () => {
  window.location.hash = "#/rdLab/machine/t1/1";
  render(<HashRouter><QueryClientProvider client={createQueryClient()}><PanelHost><ThemeLab onSendUniverse={() => undefined} /></PanelHost></QueryClientProvider></HashRouter>);
};
const sent = (what: string, n = 0) => waitFor(() => { const all = calls.filter((c) => c.what === what); expect(all.length, `${what} in ${JSON.stringify(calls.map((c) => c.what))}`).toBeGreaterThan(n); return all[n].body as Record<string, unknown>; });
const profileWindow = async () => { fireEvent.click(await screen.findByRole("button", { name: "Extraction Profile" })); return within(await screen.findByRole("dialog", { name: "Extraction Profile" })); };

describe("the line on the Theme Machine", () => {
  it("says which profile reads the values, in one line, and opens the window", async () => {
    open();
    expect(await screen.findByText("Standard. Normal quality, up to 8 values per call, a person looks below 60 %.")).toBeTruthy();
    const win = await profileWindow();
    expect(await win.findByRole("combobox", { name: "Profile" })).toBeTruthy();
  });
  it("stays away while the schema waits for its approval", async () => {
    answers[`GET ${T}`] = waiting();
    open();
    await screen.findByRole("button", { name: "Draft Schema" });
    expect(screen.queryByText(/values per call/)).toBeNull();
  });
});

describe("the window Extraction Profile", () => {
  it("saves the profile that is chosen and the line names it after a reload (AC-18)", async () => {
    open();
    const win = await profileWindow();
    fireEvent.change(await win.findByRole("combobox", { name: "Profile" }), { target: { value: "Quick" } });
    expect(await sent(`PUT ${PROFILE_URL}`)).toMatchObject({ profile: "Quick" });
    expect(await win.findByText("Saved.")).toBeTruthy();
    fireEvent.click(win.getAllByRole("button", { name: "Close" }).at(-1)!);
    expect(await screen.findByText("Quick. Cheap quality, up to 8 values per call, a person looks below 50 %.")).toBeTruthy();
  });
  it("marks what differs for this theme and takes it back with one click (AC-19)", async () => {
    open();
    const win = await profileWindow();
    expect(win.queryByText("Changed for this theme")).toBeNull();
    fireEvent.change(await win.findByLabelText("Cost limit (USD)"), { target: { value: "50" } });
    expect(await sent(`PUT ${PROFILE_URL}`)).toMatchObject({ profile: "Standard", overrides: { cost_limit_usd: 50 } });
    expect(await win.findByText("Changed for this theme")).toBeTruthy();
    expect(win.getByText("At most what is left of the limit of the run.")).toBeTruthy();
    fireEvent.click(win.getByRole("button", { name: "Back to the profile" }));
    await waitFor(() => expect(win.queryByText("Changed for this theme")).toBeNull());
    expect((await sent(`PUT ${PROFILE_URL}`, 1)).overrides).toMatchObject({ cost_limit_usd: null });
  });
  it("counts a difference from the profile as the theme reads it, not from the profile of Argus", async () => {
    open();
    const win = await profileWindow();
    fireEvent.change(await win.findByLabelText("Fields per call"), { target: { value: "8" } });
    await waitFor(() => expect(win.getByLabelText("Fields per call")).toBeTruthy());
    expect(calls.filter((c) => c.what === `PUT ${PROFILE_URL}`)).toHaveLength(0); // eight is what the theme starts with
  });
  it("says that a profile was deleted, and which one counts now", async () => {
    stored = shown("Standard", THEME_BASE, {}, { missing_profile: "Quick" });
    open();
    const win = await profileWindow();
    expect(await win.findByText("The profile “Quick” was deleted. Standard counts now.")).toBeTruthy();
  });
  it("shows a viewer every setting and lets him change none (AC-23)", async () => {
    setMe({ user_id: "vi", display_name: "Vi", role: "viewer" } as never);
    answers["GET /api/me"] = { user_id: "vi", display_name: "Vi", role: "viewer" };
    stored = shown("Standard", THEME_BASE, { cost_limit_usd: 50 });
    open();
    const win = await profileWindow();
    expect((await win.findByLabelText(/Cost limit/) as HTMLSelectElement).disabled).toBe(true);
    expect((win.getByRole("combobox", { name: "Profile" }) as HTMLSelectElement).disabled).toBe(true);
    expect((win.getByRole("button", { name: "Back to the profile" }) as HTMLButtonElement).disabled).toBe(true);
    expect(win.queryByRole("button", { name: /Save as template/ })).toBeNull();
  });
  it("saves a template without Make default and Delete, and says what a replacement does", async () => {
    answers["POST /api/argus/profiles"] = (body: { name: string }) => ({ name: body.name, default: false, settings: STANDARD });
    open();
    const win = await profileWindow();
    expect(win.queryByRole("button", { name: "Make default" })).toBeNull();
    expect(win.queryByRole("button", { name: "Delete" })).toBeNull();
    fireEvent.click(await win.findByRole("button", { name: /Save as template/ }));
    fireEvent.change(win.getByLabelText("Name of the template"), { target: { value: "Quick" } });
    expect(await win.findByText("This changes it for Argus and all themes.")).toBeTruthy();
    answers["GET /api/argus/profiles"] = { profiles: [...PROFILES, { name: "Mine", default: false, settings: STANDARD }] };
    fireEvent.change(win.getByLabelText("Name of the template"), { target: { value: "Mine" } });
    fireEvent.click(win.getByRole("button", { name: "Save" }));
    expect(await sent(`PUT ${PROFILE_URL}`)).toMatchObject({ profile: "Mine" });
    await waitFor(() => expect(win.queryByLabelText("Name of the template")).toBeNull());
    expect(document.activeElement).toBe(win.getByLabelText("Profile")); // the form had the focus and is gone
  });
});

describe("the window while it is used", () => {
  const pick = (win: Awaited<ReturnType<typeof profileWindow>>, label: RegExp | string, value: string) => fireEvent.change(win.getByLabelText(label), { target: { value } });

  it("keeps the fields usable while a setting is saved, and the next change stands on top of the one that is not stored yet", async () => {
    const store = answers[`PUT ${PROFILE_URL}`] as (body: never) => unknown;
    let release = () => {};
    const held = new Promise<void>((done) => { release = done; });
    answers[`PUT ${PROFILE_URL}`] = async (body: never) => { await held; return store(body); };
    open();
    const win = await profileWindow();
    const cost = await win.findByLabelText(/Cost limit/) as HTMLSelectElement;
    cost.focus();
    pick(win, /Cost limit/, "50");
    await sent(`PUT ${PROFILE_URL}`);
    expect([cost.disabled, cost.value]).toEqual([false, "50"]);
    expect(document.activeElement).toBe(cost);
    pick(win, /Send to review below score/, "0.7");
    release();
    expect((await sent(`PUT ${PROFILE_URL}`, 1)).overrides).toMatchObject({ cost_limit_usd: 50, send_below_score: 0.7 });
    expect(await win.findByText("Changed for this theme: 2 settings differ from the profile.")).toBeTruthy();
  });
  it("waits with the fields while another profile is saved: what it sets comes with the answer", async () => {
    const store = answers[`PUT ${PROFILE_URL}`] as (body: never) => unknown;
    let release = () => {};
    const held = new Promise<void>((done) => { release = done; });
    answers[`PUT ${PROFILE_URL}`] = async (body: never) => { await held; return store(body); };
    open();
    const win = await profileWindow();
    await win.findByLabelText("Mode");
    pick(win, "Profile", "Quick");
    await sent(`PUT ${PROFILE_URL}`);
    const field = (label: RegExp | string) => win.getByLabelText(label) as HTMLSelectElement;
    expect([field("Profile").value, field("Profile").disabled, field("Mode").disabled]).toEqual(["Quick", false, true]);
    release();
    await waitFor(() => expect([field("Mode").value, field("Mode").disabled]).toEqual(["cheap", false]));
  });
  it("shows the stored setting again when the server refuses a change", async () => {
    answers[`PUT ${PROFILE_URL}`] = undefined;
    open();
    const win = await profileWindow();
    await win.findByLabelText("Mode");
    pick(win, /Cost limit/, "50");
    expect(await win.findByText(/^no answer for PUT/)).toBeTruthy();
    expect((win.getByLabelText(/Cost limit/) as HTMLSelectElement).value).toBe("25");
  });
  it("reads eight values to a call also after another quality was chosen and taken back", async () => {
    const mode = (extraction_group_size: number) => ({ evidence_max_chunks: 12, extraction_group_size, confidence_review_threshold: 0.6 });
    answers["GET /api/extraction/pipeline"] = { modes: { cheap: mode(10), normal: mode(0), max: mode(0) } };
    open();
    const win = await profileWindow();
    await win.findByLabelText("Mode");
    pick(win, "Mode", "cheap");
    expect((await sent(`PUT ${PROFILE_URL}`)).overrides).toMatchObject({ mode: "cheap", batch_size: 10 });
    pick(win, /^Mode/, "normal");
    expect((await sent(`PUT ${PROFILE_URL}`, 1)).overrides).toEqual(NONE);
  });
  it("marks every setting that can differ, and Back to the profile leaves the keyboard on the profile", async () => {
    const other = { mode: "cheap", passages_per_field: 3, batch_size: 5, send_below_score: 0.5, model: "m", ocr: "off", cost_limit_usd: 50, parser: "text", search: "words", reranker: "off", rerank_candidates: 10, verifier_model: "v", adjudicator_model: "a", reading: "pages", pages_per_field: 3, read_together: "all", fields_per_call: 10, ask_again: false, second_model: true, critical_review: true, quote_match: 0.8, tagged_first: false, vision_model: "i" };
    expect(Object.keys(other).sort()).toEqual(Object.keys(NONE).sort());
    stored = shown("Standard", THEME_BASE, other);
    open();
    const win = await profileWindow();
    expect(await win.findByText("Changed for this theme: 23 settings differ from the profile.")).toBeTruthy();
    fireEvent.click(win.getByRole("button", { name: "Back to the profile" }));
    await waitFor(() => expect(win.queryByText("Changed for this theme")).toBeNull());
    expect(document.activeElement).toBe(win.getByLabelText("Profile"));
  });
  it("says how the values share a call also for the reading that has its own numbers", () => {
    const line = (over: object, app: object = {}) => profileLine({ label: "P", settings: { ...THEME_BASE, ...over }, app } as never).match(/quality, (.*?),/)?.[1];
    expect(line({})).toBe("up to 8 values per call");
    expect(line({ batch_size: 0 })).toBe("one value per call");
    const app = { read_together: "groups", fields_per_call: 30 };
    expect(line({ reading: "checked", batch_size: 0 }, app)).toBe("up to 30 values per call");
    expect(line({ reading: "checked", fields_per_call: 10 }, app)).toBe("up to 10 values per call");
    expect(line({ reading: "checked", read_together: "single" }, app)).toBe("one value per call");
    expect(line({}, { ...app, reading: "checked" })).toBe("up to 30 values per call"); // the reading the app uses
  });
});

describe("from the approved schema into the profile and back (AC-20)", () => {
  it("opens each window from the other without a reload and ends at Companies", async () => {
    setMe({ user_id: "bo", name: "Bo Berg", display_name: "Bo", role: "approver" } as never);
    const view = draftView();
    answers[`GET ${T}`] = waiting();
    answers[`GET ${T}/schema-draft`] = view;
    answers["POST /api/extraction/schemas/sch_t1_v1/versions/1/release"] = () => {
      answers[`GET ${T}/schema-draft`] = draftView({ schema: { ...draft, release_flag: true }, approved: { version: 1, released_by: "bo", released_at: "2026-12-30T10:00:00Z" } });
      answers[`GET ${T}`] = theme();
      return draft;
    };
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Draft Schema" }));
    const schema = within(await screen.findByRole("dialog"));
    fireEvent.click(await schema.findByRole("button", { name: "Hold to approve schema" }));
    fireEvent.click(await schema.findByRole("button", { name: "Press again to confirm" }));
    fireEvent.click(await schema.findByRole("button", { name: "Next: Extraction Profile" }));
    const profile = within(await screen.findByRole("dialog", { name: "Extraction Profile" }));
    expect(await profile.findByRole("combobox", { name: "Profile" })).toBeTruthy();
    expect(profile.getByRole("link", { name: "Next: Companies" }).getAttribute("href")).toBe("#/rdLab/companies/t1/1");
    fireEvent.click(profile.getByRole("button", { name: "Back to schema" }));
    const back = within(await screen.findByRole("dialog", { name: /Schema, version 1/ }));
    fireEvent.click(await back.findByRole("button", { name: "Next: Extraction Profile" })); // the way forward is still there
    expect(await screen.findByRole("dialog", { name: "Extraction Profile" })).toBeTruthy();
    fireEvent.click(within(screen.getByRole("dialog", { name: "Extraction Profile" })).getByRole("button", { name: "Back to schema" }));
    expect((await within(await screen.findByRole("dialog", { name: /Schema, version 1/ })).findByRole("link", { name: "Next: Companies" })).getAttribute("href")).toBe("#/rdLab/companies/t1/1");
  });
  const approved = () => { answers[`GET ${T}/schema-draft`] = draftView({ schema: { ...draft, release_flag: true }, approved: { version: 1, released_by: "bo", released_at: "2026-12-30T10:00:00Z" } }); };
  it("gives the focus back to the button of the page after a walk through both windows", async () => {
    approved();
    open();
    const button = await screen.findByRole("button", { name: "Extraction Profile" });
    button.focus();
    fireEvent.click(button);
    const go = async (name: string) => { const b = await screen.findByRole("button", { name }); b.focus(); fireEvent.click(b); };
    await go("Back to schema");
    await go("Next: Extraction Profile");
    await screen.findByRole("button", { name: "Back to schema" });
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(button);
  });
  it("leads a viewer on from the schema too", async () => {
    setMe({ user_id: "vi", display_name: "Vi", role: "viewer" } as never);
    answers["GET /api/me"] = { user_id: "vi", display_name: "Vi", role: "viewer" };
    approved();
    open();
    const win = await profileWindow();
    fireEvent.click(win.getByRole("button", { name: "Back to schema" }));
    fireEvent.click(await screen.findByRole("button", { name: "Next: Extraction Profile" }));
    expect(await screen.findByRole("dialog", { name: "Extraction Profile" })).toBeTruthy();
  });
});
