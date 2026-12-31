// Theme Lab's tabs Values and Classification, against a stubbed server (spec theme-lab-values, slice 4).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import type { ThemeState } from "../src/pages/theme-builder/themeApi";
import { ClassificationTab } from "../src/pages/theme-lab/values/ClassificationTab";
import { flowOf } from "../src/pages/theme-lab/values/KindFlow";
import { numberText, valueText } from "../src/pages/theme-lab/values/kinds";
import { ValuesRun } from "../src/pages/theme-lab/run/ValuesRun";
import { ValuesTab } from "../src/pages/theme-lab/values/ValuesTab";
import type { Classification, ValueRow, ThemeValues } from "../src/pages/theme-lab/values/valuesApi";
import { PanelHost } from "./PanelHost";

const theme = (state = "draft"): ThemeState => ({
  taxonomy_id: "t1", version: 1, name: "Electrolyser makers", description: "", status: "approved", activities: [], not_in_theme: [], sources: [], signal_id: null, boxes: 3, boxes_open: 0,
  submitted_by: null, approved_by: "boss", reason: null, run_id: "r1", run_status: "completed", new_filings: 0, next_step: "review", next_text: "", reviews: "none", open_review: null, last_approved: null,
  build: { state: "idle", started_at: null, error: null, instruction: "" },
  ratings: { rated: 4, unclear: 0, unclear_levels: 0, points_open: 0, clear_open: 0, state, reason: null, sent_at: null, sent_count: 0, submitted_by: null },
}) as unknown as ThemeState;

const field = (field_id: string, name: string, activity_id: string, type: string, unit: string | null = null) => ({ field_id, key: field_id, name, activity_id, activity: activity_id === "M" ? "Makers" : "Parts", type, unit });
const row = (company_id: string, field_id: string, over: Partial<ValueRow> = {}): ValueRow => ({
  company_id, name: `Company ${company_id}`, field_id, status: "not_stated", value: null, text: null, unit: null, period: null, quote: null, title: null, page: null, url: null,
  confidence: null, reasons: [], decision: null, ...over,
});
const stated = (company_id: string, field_id: string, value: ValueRow["value"], over: Partial<ValueRow> = {}) =>
  row(company_id, field_id, { status: "clear", value, text: String(value), confidence: 0.95, period: "2025", quote: `It says ${value}.`, title: "Annual report 2025", page: 12, ...over });
const FIELDS = [field("f1", "Revenue share", "M", "percentage", "%"), field("f2", "Capacity", "M", "string"), field("f3", "Revenue change", "M", "percentage", "%"),
  field("f4", "CapEx share", "P", "percentage", "%"), field("f5", "Milestone", "P", "enum")];
const ROWS = (): ValueRow[] => [
  stated("A", "f1", 62, { unit: "%" }),
  stated("A", "f2", "500 MW planned", { status: "doubtful", reasons: ["The quote was not found in the report."], confidence: 0.4 }),
  row("A", "f3"),
  stated("B", "f1", 12, { unit: "%" }), stated("B", "f3", 25, { unit: "%" }), row("B", "f4"), row("B", "f5"),
  stated("C", "f4", 30, { unit: "%" }), stated("C", "f5", "pilot"),
];
const values = (over: Partial<ThemeValues> = {}): ThemeValues => ({ state: "finished", reason: null, done: 4, total: 4, cost_usd: 1.2, cost_limit_usd: null, missing: 0, schema_version: 1, fields: FIELDS, rows: ROWS(), ...over });
const company = (id: string, kind: Classification["companies"][number]["kind"], decided_by: Classification["companies"][number]["decided_by"], over: Partial<Classification["companies"][number]> = {}) => ({
  company_id: id, name: `Company ${id}`, kind, reason: `Reason of ${id}.`, decided_by, activity: "Makers", role: "Makes it", final: false,
  revenue_share: null, revenue_change: null, volume_change: null, capex_share: null, capacity_change: null, milestone: null, ...over,
});
const classification = (over: Partial<Classification> = {}): Classification => ({
  state: "finished", limits: { pure_play: 50, growing: 10 }, preliminary: 12,
  companies: [
    company("A", "pure_play", "revenue", { revenue_share: 62 }), company("B", "growing", "revenue", { revenue_share: 12, revenue_change: 25 }),
    company("C", "investing", "capex", { capex_share: 30, milestone: "pilot", role: "Develops it" }), company("D", "market", "stage", { role: "Runs it" }),
  ],
  stated: { revenue_share: 2, revenue_change: 1, volume_change: 0, capex_share: 1, capacity_change: 0, milestone: 1 }, ...over,
});

type Handler = unknown | ((body: never) => unknown);
let answers: Record<string, Handler>;
let calls: { what: string; body: unknown }[];
const T = "/api/theme-builder/themes/t1/1";

beforeEach(() => {
  calls = [];
  answers = { [`GET ${T}/values`]: values(), [`GET ${T}/classification`]: classification() };
  setMe({ user_id: "ana", display_name: "Ana", role: "analyst" } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    const body = text.startsWith("{") ? JSON.parse(text) : undefined;
    if (request.method !== "GET") calls.push({ what, body });
    const answer = answers[what];
    const value = await (typeof answer === "function" ? answer(body as never) : answer);
    return value === undefined ? Response.json({ detail: `no answer for ${what}` }, { status: 404 }) : Response.json(value);
  });
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); window.location.hash = ""; });

const show = (page: React.ReactNode) =>
  render(<HashRouter><QueryClientProvider client={createQueryClient()}><PanelHost>{page}</PanelHost></QueryClientProvider></HashRouter>);
const props = (state = "draft") => ({ theme: theme(state), onSendUniverse: () => undefined });

describe("the words of a value", () => {
  it("writes numbers with their sign and unit, and a missing one as nothing", () => {
    expect([numberText(12.34), numberText(25, true), numberText(-3, true), numberText(1250), numberText(0.04)]).toEqual(["12.3", "+25", "−3", "1,250", "0.04"]);
    expect([valueText({ value: 62, text: "62%", unit: "%" }), valueText({ value: true, text: null, unit: null }), valueText({ value: null, text: null, unit: null })]).toEqual(["62 %", "Yes", null]);
  });
});

describe("the tab Values", () => {
  it("does not show the old text of a number after a correction", () => {
    const row = { text: "500 MW planned", unit: null }, decision = { state: "corrected", value: 450, by: "ana", at: "", note: null } as ValueRow["decision"];
    expect([valueText({ ...row, value: 500, decision: null }), valueText({ ...row, value: 450, decision })]).toEqual(["500 MW planned", "450"]);
  });

  it("shows a small value as it is, and what a decision left", async () => {
    answers[`GET ${T}/values`] = values({ rows: [
      stated("A", "f1", 0.04, { unit: "%" }), stated("A", "f2", "2026"),
      row("A", "f3", { unit: "%", decision: { state: "rejected", value: 12.35, by: "ana", at: "2026-12-31T08:00:00Z", note: "" } as never }),
      stated("B", "f1", 41, { unit: "%", text: "14%", decision: { state: "corrected", value: 41, by: "ana", at: "2026-12-31T08:00:00Z", note: "" } as never }),
    ] });
    show(<ValuesTab {...props()} />);
    const line = (name: string) => within(screen.getByRole("rowheader", { name }).closest("tr")!).getAllByRole("cell").map((c) => c.textContent);
    await screen.findByRole("rowheader", { name: "Company A" });
    expect(line("Company A")).toEqual(["0.04 %", "2026", "Not statedRejected"]);
    expect(line("Company B")[0]).toBe("41 %Corrected");
    fireEvent.click(screen.getByRole("button", { name: /41 %/ }));
    expect(await screen.findByText("ARP read: 14%")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Rejected/ }));
    expect(await screen.findByText("ARP read: 12.35 %")).toBeTruthy();
  });

  it("names a value once, takes the unit of the field, and shows a quote whose source is not known", async () => {
    answers[`GET ${T}/values`] = values({ fields: [{ ...FIELDS[0], name: "Makers: revenue share" }, { ...FIELDS[1], name: "Makers: installed capacity", type: "number" }], rows: [stated("A", "f1", 62), stated("A", "f2", 500, { text: "500 MW planned", title: null })] });
    show(<ValuesTab {...props()} />);
    expect((await screen.findAllByRole("columnheader")).map((c) => c.textContent)).toEqual(["Company", "Revenue share%", "Installed capacity"]);
    expect(within(screen.getByRole("rowheader", { name: "Company A" }).closest("tr")!).getAllByRole("cell").map((c) => c.textContent)).toEqual(["62 %", "500 MW planned"]);
    fireEvent.click(screen.getByRole("button", { name: "500 MW planned" }));
    expect(await screen.findByText("“It says 500.”")).toBeTruthy();
    expect(screen.getByText("Source not known, page 12")).toBeTruthy();
  });

  it("puts the columns in the groups of the schema, own values last", async () => {
    const grouped = (f: (typeof FIELDS)[number], group: string | null) => ({ ...f, group });
    answers[`GET ${T}/values`] = values({ fields: [grouped(field("f9", "My value", "M", "string"), null), grouped(FIELDS[2], "Growth and orders"), grouped(FIELDS[0], "Business activity"), grouped(FIELDS[1], "Business activity")] });
    show(<ValuesTab {...props()} />);
    const heads = (await screen.findAllByRole("columnheader")).map((c) => `${c.textContent}|${c.getAttribute("colspan") ?? ""}`);
    expect(heads).toEqual(["Business activity|2", "Growth and orders|1", "Own values|1", "Company|", "Revenue share%|", "Capacity|", "Revenue change%|", "My value|"]);
    expect(within(screen.getByRole("rowheader", { name: "Company B" }).closest("tr")!).getAllByRole("cell").map((c) => c.textContent)).toEqual(["12 %", "Not read yet", "25 %", "Not read yet"]);
  });

  it("corrects a choice only to one of its answers", async () => {
    answers[`GET ${T}/values`] = values({ fields: [{ ...FIELDS[4], allowed_values: ["pilot", "series_production"] } as never], rows: [stated("C", "f5", "series_production")] });
    show(<ValuesTab {...props()} />);
    fireEvent.click(await screen.findByRole("button", { name: "series production" }));
    fireEvent.click(await screen.findByRole("button", { name: "Correct" }));
    const choice = screen.getByLabelText("Value");
    expect(within(choice).getAllByRole("option").map((o) => o.textContent)).toEqual(expect.arrayContaining(["pilot", "series production"]));
  });

  it("does not speak of companies before the reading, and says how far it is during it", async () => {
    answers[`GET ${T}/values`] = values({ state: "not_started", rows: [] });
    show(<ValuesTab {...props()} />);
    expect(await screen.findByRole("button", { name: "Read the values" })).toBeTruthy();
    cleanup();
    answers[`GET ${T}/values`] = values({ state: "running", done: 1, total: 4 });
    show(<ValuesTab {...props()} />);
    expect(await screen.findByText("ARP is reading the values: 1 of 4 companies are done.")).toBeTruthy();
  });

  it("asks for the cost limit before it reads, in the tab Values and in the Classification, starting with the limit of the profile", async () => {
    answers[`GET ${T}/extraction-profile`] = { label: "Quick", settings: { cost_limit_usd: 25 } };
    answers[`GET ${T}/values`] = values({ state: "not_started", rows: [] });
    answers[`POST ${T}/values/run`] = { state: "running" };
    for (const page of [<ValuesTab {...props()} />, <ClassificationTab {...props()} />]) {
      calls = [];
      show(page);
      fireEvent.click(await screen.findByRole("button", { name: "Read the values" }));
      await waitFor(() => expect((screen.getByLabelText("Cost limit in USD") as HTMLInputElement).value).toBe("25"));
      expect(calls).toEqual([]);
      fireEvent.click(screen.getAllByRole("button", { name: "Read the values" }).at(-1)!);
      await waitFor(() => expect(calls).toEqual([{ what: `POST ${T}/values/run`, body: { cost_limit_usd: 25 } }]));
      cleanup();
    }
  });

  it("does not ask for the limit before the profile is there, and says so when it cannot be read", async () => {
    const run = <ValuesRun theme={{ taxonomyId: "t1", version: 1 }} line={{ state: "not_started", done: null, total: null, cost_usd: null } as never} editable />;
    answers[`GET ${T}/values`] = values({ state: "not_started", missing: 2, rows: [] });
    for (const page of [<ValuesTab {...props()} />, run]) {
      let arrive: (profile: unknown) => void = () => undefined;
      answers[`GET ${T}/extraction-profile`] = new Promise((resolve) => { arrive = resolve; });
      show(page);
      fireEvent.click(await screen.findByRole("button", { name: "Read the values" }));
      expect(screen.getByText("Loading…")).toBeTruthy();
      expect(screen.queryByLabelText("Cost limit in USD")).toBeNull();
      arrive({ settings: { cost_limit_usd: 25 } });
      expect((await screen.findByLabelText<HTMLInputElement>("Cost limit in USD")).value).toBe("25");
      cleanup();
    }
    answers[`GET ${T}/extraction-profile`] = undefined;
    show(<ValuesTab {...props()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Read the values" }));
    expect(await screen.findByText(/^no answer for GET .*extraction-profile/)).toBeTruthy();
    expect(screen.getByText("No limit.")).toBeTruthy();
  });

  it("moves the focus into the form, and back to the button after Cancel, without reading anything", async () => {
    answers[`GET ${T}/extraction-profile`] = { settings: { cost_limit_usd: 25 } };
    answers[`GET ${T}/values`] = values({ state: "not_started", rows: [] });
    show(<ValuesTab {...props()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Read the values" }));
    expect(document.activeElement).toBe(await screen.findByLabelText("Cost limit in USD"));
    expect(screen.getAllByRole("button", { name: "Read the values" })).toHaveLength(1); // the one of the form
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Read the values" }));
    expect(screen.queryByLabelText("Cost limit in USD")).toBeNull();
    expect(calls).toEqual([]);
  });

  it("offers no reading for a submitted list", async () => {
    answers[`GET ${T}/values`] = values({ state: "off", rows: [], fields: [] });
    show(<ValuesTab {...props("in_review")} />);
    await screen.findByText("The values of the schema were not read.");
    expect(screen.queryByRole("button", { name: "Read the values" })).toBeNull();
    cleanup();
    setMe({ user_id: "vic", display_name: "Vic", role: "viewer" } as never);
    show(<ValuesTab {...props()} />);
    await screen.findByText("The values of the schema were not read.");
    expect(screen.queryByRole("button", { name: "Read the values" })).toBeNull();
  });

  it("says the values were not read when nothing was read (AC-70)", async () => {
    answers[`GET ${T}/values`] = values({ state: "off", rows: [], fields: [] });
    show(<ValuesTab {...props()} />);
    expect(await screen.findByText("The values of the schema were not read.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Read the values" })).toBeTruthy();
  });

  it("offers to open the schema when none is released (AC-70)", async () => {
    answers[`GET ${T}/values`] = values({ state: "off", rows: [], fields: [], schema_version: null });
    show(<ValuesTab {...props()} />);
    expect((await screen.findByRole("link", { name: "Open the schema" })).getAttribute("href")).toBe("#/rdLab/machine/t1/1");
  });

  it("shows the companies of the chosen activity with Not stated where nothing was found (AC-67)", async () => {
    show(<ValuesTab {...props()} />);
    expect(await screen.findByRole("columnheader", { name: /Revenue share/ })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Activity"), { target: { value: "P" } });
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("rowheader").map((c) => c.textContent)).toEqual(["Company B", "Company C"]);
    expect(within(table).getByText("pilot")).toBeTruthy();
    expect(within(within(table).getByRole("rowheader", { name: "Company B" }).closest("tr")!).getAllByText("Not stated")).toHaveLength(2);
  });

  it("marks an open value and opens its quote, and a correction stands in the cell as Corrected (AC-68)", async () => {
    answers[`PUT ${T}/values/A/f2`] = (body: { value: string }) => {
      const original = ROWS().find((r) => r.company_id === "A" && r.field_id === "f2")!;
      const corrected = { ...original, status: "clear" as const, decision: { state: "corrected", value: body.value, by: "Ana", at: "2026-12-31T08:00:00Z", note: null } };
      answers[`GET ${T}/values`] = values({ rows: ROWS().map((r) => (r.company_id === "A" && r.field_id === "f2" ? corrected : r)) });
      return corrected;
    };
    show(<ValuesTab {...props()} />);
    const cell = await screen.findByRole("button", { name: /500 MW planned/ });
    expect(within(cell).getByRole("img", { name: "Waits for a decision" })).toBeTruthy();
    fireEvent.click(cell);
    expect(await screen.findByText("“It says 500 MW planned.”")).toBeTruthy();
    expect(screen.getByText("The quote was not found in the report.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Correct" }));
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "450 MW" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls).toEqual([{ what: `PUT ${T}/values/A/f2`, body: { decision: "correct", value: "450 MW", note: null } }]));
    expect(await screen.findByText("Corrected")).toBeTruthy();
    expect(screen.getByRole("button", { name: /450 MW/ })).toBeTruthy();
  });

  it("has no Correct and Reject when the list is submitted", async () => {
    show(<ValuesTab {...props("approved")} />);
    fireEvent.click(await screen.findByRole("button", { name: /500 MW planned/ }));
    await screen.findByText("“It says 500 MW planned.”");
    expect(screen.queryByRole("button", { name: "Correct" })).toBeNull();
  });
});

describe("the tab Classification", () => {
  it("says the values were not read when nothing was read (AC-70)", async () => {
    answers[`GET ${T}/classification`] = classification({ state: "off", companies: [], preliminary: 0 });
    show(<ClassificationTab {...props()} />);
    expect(await screen.findByText("The values of the schema were not read.")).toBeTruthy();
  });

  it("counts the six kinds and says it is preliminary (AC-71)", async () => {
    show(<ClassificationTab {...props()} />);
    expect(await screen.findByText(/^Preliminary\. 12 of 4 companies still have something to review/)).toBeTruthy();
    const kinds = within(screen.getByRole("group", { name: "Kinds of company" }));
    expect(["Pure play", "Growing", "Investing now", "On the market", "Early stage", "Not enough values"].map((n) => kinds.getByRole("button", { name: new RegExp(`^${n}\\d+`) }).textContent?.match(/\d+/)![0]))
      .toEqual(["1", "1", "1", "1", "0", "0"]);
  });

  it("shows one kind on the whole page with a click and all again with a second (AC-72)", async () => {
    show(<ClassificationTab {...props()} />);
    await screen.findByText(/^Preliminary/);
    const table = () => screen.getAllByRole("table")[0];
    expect(within(table()).getAllByRole("rowheader")).toHaveLength(4);
    const growing = screen.getByRole("button", { name: /^Growing1/ });
    fireEvent.click(growing);
    expect(growing.getAttribute("aria-pressed")).toBe("true");
    expect(within(table()).getAllByRole("rowheader").map((c) => c.textContent)).toEqual(["Company B"]);
    fireEvent.click(growing);
    expect(within(table()).getAllByRole("rowheader")).toHaveLength(4);
  });

  it("moves a company at once when a limit is set (AC-73)", async () => {
    answers[`PUT ${T}/classification/limits`] = (body: { pure_play: number; growing: number }) => {
      answers[`GET ${T}/classification`] = classification({ limits: body, companies: classification().companies.map((c) => (c.company_id === "A" ? company("A", "investing", "capex", { revenue_share: 62 }) : c)) });
      return answers[`GET ${T}/classification`];
    };
    show(<ClassificationTab {...props()} />);
    fireEvent.change(await screen.findByLabelText("Limit for Pure play: share of revenue"), { target: { value: "70" } });
    await waitFor(() => expect(calls).toEqual([{ what: `PUT ${T}/classification/limits`, body: { pure_play: 70, growing: 10 } }]));
    await waitFor(() => expect(screen.getByRole("button", { name: /^Pure play0/ })).toBeTruthy());
    expect(screen.getByRole("button", { name: /^Investing now2/ })).toBeTruthy();
  });

  it("does not save a limit outside its range", async () => {
    show(<ClassificationTab {...props()} />);
    fireEvent.change(await screen.findByLabelText("Limit for Pure play: share of revenue"), { target: { value: "150" } });
    expect(calls).toEqual([]);
  });

  it("says Final when everything is reviewed (AC-74)", async () => {
    answers[`GET ${T}/classification`] = classification({ preliminary: 0 });
    show(<ClassificationTab {...props()} />);
    expect(await screen.findByText("Every value behind this page is reviewed.", { exact: false })).toBeTruthy();
    expect(screen.queryByText(/^Preliminary/)).toBeNull();
  });

  it("is not final while values are read, are missing, or with no company", async () => {
    for (const [cls, vals, says] of [
      [{}, { state: "running", done: 1 }, /1 of 4 companies are done/], [{}, { missing: 2 }, /2 companies/], [{ companies: [] }, {}, /No company is in the theme/],
    ] as const) {
      answers[`GET ${T}/classification`] = classification({ preliminary: 0, ...cls } as never);
      answers[`GET ${T}/values`] = values(vals as never);
      show(<ClassificationTab {...props()} />);
      expect(await screen.findByText(says)).toBeTruthy();
      expect(screen.queryByText("Final.")).toBeNull();
      cleanup();
    }
  });

  it("does not call companies unclear before anything was read", async () => {
    answers[`GET ${T}/values`] = values({ state: "not_started", rows: [] });
    answers[`GET ${T}/classification`] = classification({ state: "not_started", preliminary: 0 });
    show(<ClassificationTab {...props()} />);
    expect(await screen.findByText("The values of the schema were not read.")).toBeTruthy();
  });

  it("has colours for its charts and says when a kind has no company", async () => {
    show(<ClassificationTab {...props()} />);
    await screen.findByText(/^Preliminary/);
    expect(document.querySelector<HTMLElement>(".tl-kinds-page")!.style.getPropertyValue("--c0")).toMatch(/^#/);
    fireEvent.click(screen.getByRole("button", { name: /^Early stage0/ }));
    expect(screen.getByText("No company of this list is of this kind.")).toBeTruthy();
    expect(screen.queryByText("From role to stage")).toBeNull();
  });

  it("saves a limit once when a person types it, and keeps what is typed meanwhile", async () => {
    const pause = (ms: number) => new Promise((r) => setTimeout(r, ms));
    answers[`PUT ${T}/classification/limits`] = async (body: Classification["limits"]) => {
      await pause(200); // a slow server: the person goes on typing
      return (answers[`GET ${T}/classification`] = classification({ limits: body }));
    };
    show(<ClassificationTab {...props()} />);
    const pure = await screen.findByLabelText<HTMLInputElement>("Limit for Pure play: share of revenue");
    const growing = screen.getByLabelText<HTMLInputElement>("Limit for Growing: change");
    fireEvent.focus(pure);
    fireEvent.change(pure, { target: { value: "7" } });
    await pause(60);
    fireEvent.change(pure, { target: { value: "70" } });
    await waitFor(() => expect(calls).toHaveLength(1));
    fireEvent.change(pure, { target: { value: "70.5" } });
    await pause(300); // the answer to 70 is here
    expect(pure.value).toBe("70.5");
    fireEvent.blur(pure);
    await waitFor(() => expect(calls).toHaveLength(2));
    fireEvent.focus(growing);
    fireEvent.change(growing, { target: { value: "20" } });
    fireEvent.blur(growing); // before the answer to 70.5
    await waitFor(() => expect(calls).toHaveLength(3));
    expect(calls.map((c) => c.body)).toEqual([{ pure_play: 70, growing: 10 }, { pure_play: 70.5, growing: 10 }, { pure_play: 70.5, growing: 20 }]);
    fireEvent.change(pure, { target: { value: "150" } });
    fireEvent.blur(pure);
    await waitFor(() => expect(pure.value).toBe("70.5"));
  });

  it("reads itself again while values are read", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      answers[`GET ${T}/values`] = values({ state: "stopping", done: 1 });
      answers[`GET ${T}/classification`] = classification({ state: "stopping" });
      show(<ClassificationTab {...props()} />);
      expect(await screen.findByText(/1 of 4 companies are done/)).toBeTruthy();
      answers[`GET ${T}/classification`] = classification({ preliminary: 3 });
      await vi.advanceTimersByTimeAsync(16_000);
      expect(await screen.findByText(/^Preliminary\. 3 of 4/)).toBeTruthy();
    } finally { vi.useRealTimers(); }
  });

  it("shows the limits as text for a submitted list (AC-75)", async () => {
    show(<ClassificationTab {...props("in_review")} />);
    await screen.findByText(/^Preliminary/);
    expect(screen.queryByLabelText("Limit for Pure play: share of revenue")).toBeNull();
    expect(screen.getByText("50 %")).toBeTruthy();
  });

  it("opens a company with its kind, reason and the values behind it", async () => {
    show(<ClassificationTab {...props()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Company A" }));
    expect(await screen.findByText("Reason of A.")).toBeTruthy();
    expect(screen.getByText("“It says 62.”")).toBeTruthy();
    expect(screen.getByText(/1 value still waits for a decision/)).toBeTruthy();
  });

  it("gives every band a text for a screen reader (AC-77)", async () => {
    show(<ClassificationTab {...props()} />);
    await screen.findByText(/^Preliminary/);
    expect(screen.getByText("Makes it, Pure play: 1 company")).toBeTruthy();
    expect(screen.getByText("Growing, decided by revenue: 1 company")).toBeTruthy();
  });

  it("says when no company states a share of revenue or CapEx", async () => {
    answers[`GET ${T}/classification`] = classification({ companies: [company("D", "market", "stage")], stated: {} });
    show(<ClassificationTab {...props()} />);
    expect(await screen.findByText("No company of this list states a share of revenue or CapEx for this business.")).toBeTruthy();
  });
});

describe("the flow from role to stage", () => {
  it("counts companies for each role, kind and deciding value", () => {
    const { columns, bands } = flowOf(classification().companies);
    expect(columns.map((c) => c.map((n) => `${n.name} ${n.count}`))).toEqual([
      ["Makes it 2", "Runs it 1", "Develops it 1"], ["Pure play 1", "Growing 1", "Investing now 1", "On the market 1"], ["Revenue 2", "CapEx 1", "Stage 1"],
    ]);
    expect(bands.filter((b) => b.to.startsWith("kind:")).reduce((a, b) => a + b.count, 0)).toBe(4);
  });
});
