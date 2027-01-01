// @vitest-environment jsdom
// Home and the Inbox (spec home-inbox-tasks, slice 2). The server is a small stand-in with one theme of three companies.
import { useEffect, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { AppEntry } from "../src/App";
import { HomePage } from "../src/pages/Home";
import { Inbox } from "../src/pages/Inbox";
import { PANEL_DOCKED, PanelSelectionContext, PanelShowContext, type PanelSelection } from "../src/lib/contextPanel";
import { dueText, openText, type InboxPart, type InboxTask, type TaskPart } from "../src/lib/inbox";
import { clearToken } from "../src/lib/auth";
import { redirectHash } from "../src/lib/nav";
import { createQueryClient, queryKeys } from "../src/lib/queryClient";
import { runHref, runName, runProgress, runsToday, workspaceOf } from "../src/lib/runningNow";
import type { RunManifest } from "../src/types";
import { alerts, answerWrites, never, NO_ANSWER_YET, pressUnanswered, seconds, stopClock } from "./noAnswer";

const json = (body: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const NOW = new Date(2026, 11, 23, 10, 0);
const run = (run_id: string, o: Record<string, unknown> = {}) =>
  ({ run_id, run_type: "extraction", status: "completed", created_at: NOW.toISOString(), updated_at: NOW.toISOString(), params: {}, company_count: 40, completed_count: 25, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0, ...o }) as unknown as RunManifest;
const task = (id: string, o: Partial<InboxTask> = {}): InboxTask =>
  ({ id, title: `Task ${id}`, why: "A second person decides", workspace: "StewardIQ", open: 1, unit: null, due: null, since: "2026-12-22T08:00:00Z", waits_for: null, withdraw: false, href: "#/stewardship", ...o }) as InboxTask;

const T = "theme:T";
const HEAT = task(T, { title: "Heat pumps", why: "Does each company belong to the theme?", workspace: "Theme Lab", open: 3, unit: ["company", "companies"], href: "#/theme/T" });
const BUTTONS = [{ verb: "approve", label: "Approve", reason: false }, { verb: "change", label: "Change", reason: true }, { verb: "reject", label: "Reject", reason: true }];
const UNCLEAR = [{ verb: "change", label: "Belongs", reason: true, value: "Belongs" }, { verb: "change", label: "Does not belong", reason: true, value: "Does not belong" }];
const NAMES = ["Alpha", "Beta", "Gamma"];

type Posted = { path: string; body: Record<string, unknown> };
type Fake = { you: InboxTask[]; waiting: InboxTask[]; runs: RunManifest[]; portfolios: unknown[]; parts: TaskPart[]; done: Record<string, unknown>[]; posted: Posted[]; fail: Partial<Record<string, () => Response | Promise<Response>>>; part: Partial<InboxPart>; /** The parts of every other task, which has one otherwise. */ others?: TaskPart[]; signedIn: string };
let server: Fake;

function decided(body: Record<string, unknown>) {
  const label = { approve: "Approved", reject: "Rejected", change: "Changed" }[body.verb as string]!;
  const i = server.parts.findIndex((p) => p.key === body.key);
  server.parts[i] = { ...server.parts[i], status: "done", label };
  server.done.unshift({ task: T, key: body.key, title: NAMES[i], workspace: "Theme Lab", label, reason: body.reason, at: `2026-12-23T09:0${i}:00Z`, reopen: true, note: null });
  return json({ label, reopen: true, waiting: false, note: null, at: `2026-12-23T09:0${i}:00Z` });
}
function answer(path: string, query: URLSearchParams, body: Record<string, unknown>): Response {
  if (path === "/api/me") return json({ user_id: "u1", role: "approver", name: server.signedIn });
  if (path === "/api/runs") return json({ runs: server.runs });
  if (path === "/api/portfolio/portfolios") return json(server.portfolios);
  if (path === "/api/inbox") {
    const open = server.parts.filter((p) => p.status === "open").length;
    return json({ you: server.you.flatMap((t) => (t.id !== T ? [t] : open ? [{ ...t, open }] : [])), waiting: server.waiting });
  }
  if (path === "/api/inbox/done") return json({ rows: server.done });
  if (path === "/api/inbox/task") {
    const id = query.get("id")!;
    if (id === T) return json({ id, title: "Heat pumps", workspace: "Theme Lab", unit: ["company", "companies"], href: "#/theme/T", columns: ["Company", "ARP proposes", "Confidence"], parts: server.parts });
    const t = [...server.you, ...server.waiting].find((x) => x.id === id)!;
    return json({ id, title: t.title, workspace: t.workspace, unit: null, href: "#/stewardship", columns: ["Item"], parts: server.others ?? [{ key: "-", cells: [t.title], status: server.waiting.includes(t) ? "waiting" : "open", label: null }] });
  }
  if (path === "/api/inbox/part") {
    const i = NAMES.findIndex((n) => n === query.get("key"));
    const now = server.parts[i];
    const open = i < 0 || now.status === "open";
    return json({
      task: query.get("task"), key: query.get("key"), title: i < 0 ? "Fjord Shipping" : NAMES[i], facts: [{ label: "ARP proposes", value: i === 1 ? "Not clear" : "Belongs" }], sections: [{ title: "Why", lines: ["It makes them."] }],
      quotes: i === 0 ? [{ text: "We make heat pumps", place: "Page 3" }] : [], reasons: [], buttons: open ? (i === 1 ? UNCLEAR : BUTTONS) : [], note: null, etag: `E${i}`, href: null,
      change: { kind: "choice", label: "Right answer", options: ["Belongs", "Does not belong"], value: "Does not belong", share: true, quote: false },
      decided: open ? null : { label: now.label, reason: "Because", reopen: true, at: "2026-12-23T09:00:00Z" }, ...server.part,
    });
  }
  if (path === "/api/inbox/decisions") return decided(body);
  if (path === "/api/inbox/reopen") {
    server.parts = server.parts.map((p) => (p.key === body.key ? { ...p, status: "open", label: null } : p));
    server.done = server.done.filter((d) => d.key !== body.key);
    return json(null, 204);
  }
  if (path === "/api/agent/turns") return json({ turn_id: "t1", thread_id: "th1", status: "done", question: body.question, narrative: "Page 3 names them." });
  if (path === "/api/inbox/withdraw") {
    server.waiting = server.waiting.filter((t) => t.id !== body.task);
    return json(null, 204);
  }
  return json({});
}

const home = () => render(<QueryClientProvider client={createQueryClient()}><HomePage /></QueryClientProvider>);
function InboxAt() {
  const { search } = useLocation();
  return <><Inbox search={search} /><output data-testid="address">{search}</output></>;
}
const shown = vi.fn();
function Harness({ search, closed = false }: { search: string; closed?: boolean }) {
  const [sel, setSel] = useState<PanelSelection | null>(null);
  const [queries] = useState(createQueryClient);
  useEffect(() => { // what App does after a decision
    const read = () => void queries.invalidateQueries({ queryKey: queryKeys.inbox });
    window.addEventListener("arp:decided", read);
    return () => window.removeEventListener("arp:decided", read);
  }, [queries]);
  return (
    <QueryClientProvider client={queries}>
      <PanelSelectionContext.Provider value={setSel}>
        <PanelShowContext.Provider value={shown}>
          <MemoryRouter initialEntries={[`/inbox${search}`]}><InboxAt /></MemoryRouter>
        </PanelShowContext.Provider>
        <aside className="ctx-panel" aria-label="Panel">{!closed && <><h1>{sel?.title}</h1>{sel?.panes?.map((p) => <div key={p.id}>{p.content}</div>)}{sel?.actions}</>}</aside>
      </PanelSelectionContext.Provider>
    </QueryClientProvider>
  );
}
const inbox = (search = "") => render(<Harness search={search} />);
const panel = () => within(screen.getByRole("complementary", { name: "Panel" }));
/** Presses a button of the panel once it takes a press: a part just shown rests for half a second. */
const press = async (name: string) => fireEvent.click(await ready(name));
const ready = (name: string) => waitFor(() => {
  const button = panel().getByRole<HTMLButtonElement>("button", { name });
  expect(button.disabled).toBe(false);
  return button;
});
const rows = () => [...document.querySelectorAll<HTMLElement>(".inbox-table tbody tr:not(.ibx-when)")];
const row = (text: string) => rows().find((r) => r.textContent?.includes(text))!;
const chosen = () => rows().filter((r) => r.getAttribute("aria-selected") === "true").map((r) => r.querySelector("b")!.textContent);
const decisions = () => server.posted.filter((p) => p.path === "/api/inbox/decisions").map((p) => p.body);
const address = () => screen.getByTestId("address").textContent;
/** Opens the theme's task and waits for its first company. */
async function openHeat() {
  inbox();
  await waitFor(() => expect(row("Heat pumps")).toBeTruthy());
  fireEvent.click(row("Heat pumps"));
  await panel().findByRole("button", { name: "Approve" });
}

beforeEach(() => {
  clearToken(); // also forgets who was signed in
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
  shown.mockClear();
  server = {
    you: [HEAT, task("B")], waiting: [], runs: [run("R1")], portfolios: [], done: [], posted: [], fail: {}, part: {}, signedIn: "Alice",
    parts: NAMES.map((key) => ({ key, cells: [key, "Belongs", "60 %"], status: "open", label: null })),
  };
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : null;
    const url = new URL(request ? request.url : String(input), "http://x");
    const text = request ? await request.clone().text() : String(init?.body ?? "");
    const body = text ? (JSON.parse(text) as Record<string, unknown>) : {};
    if ((request?.method ?? init?.method) === "POST") server.posted.push({ path: url.pathname, body });
    return server.fail[url.pathname]?.() ?? answer(url.pathname, url.searchParams, body);
  }));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Home", () => {
  const taskRows = () => [...document.querySelectorAll(".home-tasks tbody tr")];

  it("greets by the hour and names the signed-in user, but not the loopback dev user", async () => {
    const hour = vi.spyOn(Date.prototype, "getHours");
    for (const [h, text] of [[4, "Good evening"], [5, "Good morning"], [11, "Good morning"], [12, "Good afternoon"], [17, "Good afternoon"], [18, "Good evening"]] as const) {
      hour.mockReturnValue(h);
      home();
      await waitFor(() => expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(`${text}, Alice`));
      cleanup();
    }
  });

  it("shows the first five tasks, their number and a link to all of them (AC-40)", async () => {
    server.you = [HEAT, ...["2", "3", "4", "5", "6", "7"].map((n) => task(n, { due: n === "2" ? "2026-12-29" : null }))];
    home();
    await waitFor(() => expect(taskRows()).toHaveLength(5));
    expect(screen.getByRole("heading", { name: "Needs your decision 7" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "All 7 in the Inbox" }).getAttribute("href")).toBe("#/inbox");
    expect([...taskRows()[0].querySelectorAll("td")].map((c) => c.textContent)).toEqual(["Heat pumpsDoes each company belong to the theme?", "Theme Lab", "3 companies", ""]);
    expect(taskRows()[1].lastElementChild!.textContent).toBe("29 Dec");
    fireEvent.click(taskRows()[0]);
    expect(window.location.hash).toBe(`#/inbox?task=${encodeURIComponent(T)}`);
  });

  it("says that nothing waits, without a number (AC-42)", async () => {
    server.you = [];
    home();
    expect(await screen.findByText("Nothing waits for you.")).toBeTruthy();
    expect(document.querySelector(".home h2 .count")).toBeNull();
    expect(screen.queryByText(/in the Inbox$/)).toBeNull();
  });

  it("says that the decisions could not be loaded, and reads them again (AC-43)", async () => {
    server.fail["/api/inbox"] = () => json({}, 500);
    home();
    expect(await screen.findByText("The decisions could not be loaded", {}, { timeout: 4000 })).toBeTruthy();
    expect(document.querySelectorAll("a.ws-link")).toHaveLength(5);
    server.fail = {};
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(taskRows()).toHaveLength(2));
  });

  it("starts with three steps where there is no run, no task and no portfolio (AC-44)", async () => {
    Object.assign(server, { you: [], runs: [], signedIn: "dev" });
    home();
    expect(await screen.findByRole("heading", { name: "Start here" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Welcome");
    expect(["Open Feeds", "Start a run", "New theme"].map((name) => screen.getByRole("link", { name }).getAttribute("href"))).toEqual(["#/feeds", "#/argus", "#/rdLab"]);
    expect(screen.queryByText(/Needs your decision|Runs today/)).toBeNull();
  });

  it("keeps the page of a normal day once there is a portfolio", async () => {
    Object.assign(server, { you: [], runs: [], portfolios: [{ portfolio_id: "p" }] });
    home();
    expect(await screen.findByText("Nothing waits for you.")).toBeTruthy();
    expect(screen.getByText("No runs today.")).toBeTruthy();
    expect(screen.queryByText("Start here")).toBeNull();
  });

  it("lists the runs that go and those that finished today (AC-45)", async () => {
    server.runs = [run("DONE", { updated_at: new Date(2026, 11, 23, 9, 40).toISOString() }), run("OLD", { updated_at: new Date(2026, 11, 22, 9, 0).toISOString() }), run("GO", { status: "running", params: { schema_name: "Plans" } })];
    home();
    await screen.findByText("25 of 40 companies");
    const [going, finished, ...more] = [...document.querySelectorAll(".home-runs tbody tr")];
    expect(more).toEqual([]);
    expect(going.querySelector("a")!.getAttribute("href")).toBe("#/argus/run/GO");
    expect(finished.textContent).toContain("Finished 09:40");
    expect(within(finished as HTMLElement).getByRole("link", { name: "Open result" })).toBeTruthy();
    fireEvent.click(finished);
    expect(window.location.hash).toBe("#/argus/run/DONE");
  });

  it("shows the five workspaces with a sentence, what waits and what runs (AC-46)", async () => {
    server.runs = [run("GO", { status: "running" })];
    home();
    await screen.findByText("1 running");
    const links = [...document.querySelectorAll("a.ws-link")];
    expect(links.map((a) => a.querySelector(".ws-link-name")!.textContent)).toEqual(["Argus View", "Theme Lab", "StewardIQ", "Design Studio", "Data Hub"]);
    expect(links.map((a) => a.querySelector(".ws-link-state")!.textContent)).toEqual(["1 running", "1 waiting", "1 waiting", "", ""]);
    expect(links[1].textContent).toContain("Research themes and find the companies behind them.");
  });
});

describe("what a run shows on Home", () => {
  it("finds its workspace, its name and its page", () => {
    expect(["identity", "discovery", "xbrl_fetch"].map((run_type) => workspaceOf(run("R", { run_type }))?.name)).toEqual(["Data Hub", "Data Hub", "Argus View"]);
    expect(workspaceOf(run("a", { run_type: "theme" }))?.name).toBe("Theme Lab");
    expect(runName(run("a", { params: { theme_name: "Heat pumps" } }))).toBe("Heat pumps");
    expect(runName(run("a"))).not.toBe("");
    expect([run("t", { run_type: "theme" }), run("e"), run("x", { run_type: "identity" })].map(runHref)).toEqual(["#/theme/t", "#/argus/run/e", "#/argus/runs?run=x"]);
  });
  it("says how far it is, and only that it started before it knows its companies", () => {
    expect(runProgress(run("a"))).toMatchObject({ percent: 63, text: "25 of 40 companies" });
    expect(runProgress(run("a", { company_count: 0 }))).toEqual({ percent: 0, text: "Started" });
  });
  it("puts the running ones first", () => {
    expect(runsToday([run("a"), run("b", { status: "running" }), run("c", { status: "failed" })]).map((r) => r.run_id)).toEqual(["b", "a"]);
  });
});

describe("the Inbox's list", () => {
  it("opens without a choice, also from an old link (AC-58)", async () => {
    for (const search of ["", "?kind=Rating", "?item=x/y"]) {
      inbox(search);
      await waitFor(() => expect(rows()).toHaveLength(2));
      expect(chosen()).toEqual([]);
      expect(shown).not.toHaveBeenCalled();
      cleanup();
    }
  });

  it("searches every column and says when nothing fits (AC-55)", async () => {
    inbox();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const field = screen.getByRole("searchbox");
    fireEvent.change(field, { target: { value: "companies" } });
    await waitFor(() => expect(rows().map((r) => r.querySelector("b")!.textContent)).toEqual(["Heat pumps"]));
    fireEvent.change(field, { target: { value: "zzz" } });
    expect(await screen.findByText("Nothing found")).toBeTruthy();
    expect(rows()).toHaveLength(0);
  });

  it("names the companies of a task and puts the task with the most open parts first on request", async () => {
    server.you = [task("A"), { ...HEAT, about: "Engie SA and 2 more" }];
    inbox();
    await waitFor(() => expect(rows()).toHaveLength(2));
    const names = () => rows().map((r) => r.querySelector("b")!.textContent);
    expect(rows()[1].textContent).toContain("Engie SA and 2 more\u2003Does each company belong to the theme?");
    expect(names()).toEqual(["Task A", "Heat pumps"]);
    fireEvent.click(screen.getByRole("button", { name: "Most open" }));
    expect(names()).toEqual(["Heat pumps", "Task A"]);
    fireEvent.click(screen.getByRole("button", { name: "Newest" }));
    expect(names()).toEqual(["Task A", "Heat pumps"]);
  });

  it("opens the task the address names, and the panel with it (AC-41)", async () => {
    inbox(`?task=${encodeURIComponent(T)}`);
    expect(await panel().findByRole("heading", { level: 1, name: "Heat pumps" })).toBeTruthy();
    expect(shown).toHaveBeenCalled();
    expect(chosen()).toEqual(["Heat pumps"]);
  });

  it("says what each empty list means", async () => {
    server.you = [];
    inbox();
    expect((await screen.findByRole("link", { name: "Back to Home" })).getAttribute("href")).toBe("#/home");
    fireEvent.click(screen.getByRole("tab", { name: /^Waiting for others/ }));
    expect(await screen.findByText("Nothing of yours waits for someone else.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: /^Done/ }));
    expect(await screen.findByText("You have not decided anything yet.")).toBeTruthy();
    expect(address()).toBe("?tab=done");
  });

  it("says that it could not be loaded, and tries again", async () => {
    server.fail["/api/inbox"] = () => json({}, 500);
    inbox();
    expect(await screen.findByText("The Inbox could not be loaded", {}, { timeout: 4000 })).toBeTruthy();
    server.fail = {};
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(rows()).toHaveLength(2));
  });
});

describe("deciding a task part by part", () => {
  it("shows the next company after Approve, and Undo brings the last one back (AC-47, AC-48)", async () => {
    await openHeat();
    expect(panel().getByText("1 of 3")).toBeTruthy();
    expect(panel().getByText("“We make heat pumps”")).toBeTruthy();
    await press("Approve");
    expect(await panel().findByText("2 of 3")).toBeTruthy();
    expect(panel().getByText("Alpha: Approved")).toBeTruthy();
    expect(decisions()).toEqual([{ task: T, key: "Alpha", etag: "E0", verb: "approve", reason: "" }]);
    await waitFor(() => expect(row("Heat pumps").children[2].textContent).toBe("2 companies"));
    await press("Undo");
    expect(await panel().findByText("1 of 3")).toBeTruthy();
    expect(await panel().findByRole("button", { name: "Approve" })).toBeTruthy();
    expect(server.posted.at(-1)).toEqual({ path: "/api/inbox/reopen", body: { task: T, key: "Alpha", at: "2026-12-23T09:00:00Z" } });
    await waitFor(() => expect(row("Heat pumps").children[2].textContent).toBe("3 companies"));
  });

  it("rejects only with a reason (AC-49)", async () => {
    await openHeat();
    await press("Reject");
    const send = () => panel().getByRole("button", { name: "Reject" }) as HTMLButtonElement;
    expect(send().disabled).toBe(true);
    fireEvent.change(panel().getByLabelText("Why do you reject this?"), { target: { value: " It only sells them " } });
    expect(send().disabled).toBe(false);
    fireEvent.click(send());
    expect(await panel().findByText("2 of 3")).toBeTruthy();
    expect(decisions()[0]).toMatchObject({ verb: "reject", reason: "It only sells them" });
  });

  it("takes the right answer with its share of business, then says that all is done (AC-50)", async () => {
    await openHeat();
    await press("Approve");
    expect(await panel().findByText("ARP could not decide. What is right?")).toBeTruthy();
    await press("Belongs");
    fireEvent.click(panel().getByLabelText("Large"));
    fireEvent.change(panel().getByLabelText("Reason"), { target: { value: "Its subsidiary makes them" } });
    await press("Save");
    await panel().findByText("3 of 3");
    expect(decisions()[1]).toMatchObject({ key: "Beta", verb: "change", value: "Belongs", share: "Large", reason: "Its subsidiary makes them", quote: null });
    await panel().findByRole("button", { name: "Approve" });
    await press("Reject");
    fireEvent.change(panel().getByLabelText("Why do you reject this?"), { target: { value: "No" } });
    await press("Reject");
    expect(await panel().findByRole("heading", { name: "All done" })).toBeTruthy();
    expect([...document.querySelectorAll(".ctx-panel .ibx-facts > div")].map((d) => d.textContent)).toEqual(["Approved1", "Changed1", "Rejected1"]);
    await waitFor(() => expect(rows()).toHaveLength(1));
    await press("Next task");
    await waitFor(() => expect(address()).toBe("?task=B"));
    expect(await panel().findByRole("heading", { name: "Fjord Shipping" })).toBeTruthy();
  });

  it("asks for no share where a company does not belong, and Cancel sends nothing", async () => {
    await openHeat();
    await press("Change");
    expect((panel().getByLabelText("Does not belong") as HTMLInputElement).checked).toBe(true);
    expect(panel().queryByText("Share of business")).toBeNull();
    fireEvent.click(panel().getByLabelText("Belongs"));
    expect(panel().getByText("Share of business")).toBeTruthy();
    await press("Cancel");
    expect(panel().getByRole("button", { name: "Approve" })).toBeTruthy();
    expect(server.posted).toEqual([]);
  });

  it("changes a value with the sentence of the report, and picks a code from a longer list", async () => {
    server.part = { change: { kind: "text", label: "Right value in %", options: null, value: "8.7", share: false, quote: true } };
    await openHeat();
    await press("Change");
    fireEvent.change(panel().getByLabelText("Right value in %"), { target: { value: "9" } });
    fireEvent.change(panel().getByLabelText("Sentence from the report"), { target: { value: "It was 9 %" } });
    fireEvent.change(panel().getByLabelText("Reason"), { target: { value: "Table 4" } });
    await press("Save");
    await waitFor(() => expect(decisions()[0]).toMatchObject({ value: "9", quote: "It was 9 %", share: null }));
    cleanup();
    server.parts[0] = { ...server.parts[0], status: "open", label: null };
    server.part = { change: { kind: "choice", label: "Right code", options: ["1", "2", "3", "4", "5"], value: "9", share: false, quote: false } };
    await openHeat();
    await press("Change");
    const select = panel().getByLabelText("Right code") as HTMLSelectElement;
    expect([...select.options].map((o) => o.value)).toEqual(["9", "1", "2", "3", "4", "5"]);
    fireEvent.change(select, { target: { value: "4" } });
    expect(select.value).toBe("4");
  });

  it("shows a field by its name, not by the code it is stored under", async () => {
    const V = "values:R1";
    const parts = ["k", "l"].map((key) => ({ key, cells: ["Acme", "A_fossil fuels_50, 2025", "net_zero"], status: "open", label: null }));
    const done = (key: string, of: string, title: string) => ({ task: of, key, title, workspace: "Argus View", label: "Approved", reason: "", at: NOW.toISOString(), reopen: true, note: null });
    server.you = [task(V)];
    server.fail["/api/inbox/task"] = () => json({ id: V, title: "Indicators", workspace: "Argus View", unit: ["value", "values"], href: "#/argus/review/R1", columns: ["Company", "Field", "Value"], parts });
    server.part = { title: "A_incentives_26" };
    server.done = [done("k", V, "Acme, A_ambition_3, 2025"), done("r", "items:quarantined_document:R1", "acme_annual_report.pdf")];
    inbox(`?task=${encodeURIComponent(V)}`);
    expect(await panel().findByRole("heading", { name: "Pay linked to interim targets" })).toBeTruthy();
    await press("Show as a list");
    expect([...rows()[0].children].slice(0, 3).map((c) => c.textContent)).toEqual(["Acme", "No new fossil fuel supply, 2025", "net_zero"]);
    fireEvent.click(screen.getByRole("tab", { name: /^Done/ }));
    await waitFor(() => expect(rows().map((r) => r.children[0].textContent)).toEqual(["Acme, Net zero target, 2025", "acme_annual_report.pdf"])); // a file keeps its name
  });

  it("keeps what was typed when the server refuses, and asks for the sentence it misses", async () => {
    server.fail["/api/inbox/decisions"] = () => json({ detail: "Paste the sentence from the report" }, 422);
    await openHeat();
    await press("Change");
    fireEvent.change(panel().getByLabelText("Reason"), { target: { value: "Table 4" } });
    await press("Save");
    expect((await panel().findByRole("alert")).textContent).toBe("Paste the sentence from the report");
    expect((panel().getByLabelText("Reason") as HTMLTextAreaElement).value).toBe("Table 4");
    expect(panel().getByLabelText("Sentence from the report")).toBeTruthy();
  });

  it("reads the part again when it changed in the meantime", async () => {
    server.fail["/api/inbox/decisions"] = () => json({ detail: "This changed in the meantime. Check it again." }, 409);
    await openHeat();
    const reads = () => vi.mocked(fetch).mock.calls.filter(([i]) => (i instanceof Request ? i.url : String(i)).includes("/api/inbox/part")).length;
    const before = reads();
    await press("Approve");
    expect((await panel().findByRole("alert")).textContent).toBe("This changed in the meantime. Check it again.");
    await waitFor(() => expect(reads()).toBeGreaterThan(before));
  });

  it("shows a decided part with its reason and opens it again", async () => {
    server.parts[1] = { ...server.parts[1], status: "done", label: "Rejected" };
    await openHeat();
    await press("Next");
    expect(await panel().findByText("Because")).toBeTruthy();
    await press("Open again");
    expect(await panel().findByRole("button", { name: "Does not belong" })).toBeTruthy();
    await press("Previous");
    expect(await panel().findByText("1 of 3")).toBeTruthy();
  });

  it("says that a second person confirms", async () => {
    server.fail["/api/inbox/decisions"] = () => json({ label: "Approved", reopen: false, waiting: true, note: null, at: null });
    await openHeat();
    await press("Approve");
    expect(await panel().findByText("Alpha: Approved, a second person confirms")).toBeTruthy();
    expect(panel().queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("lists the parts with a search and their status, and goes back (AC-51)", async () => {
    await openHeat();
    await press("Approve");
    await panel().findByText("2 of 3");
    await press("Show as a list");
    expect(rows().map((r) => r.lastElementChild!.textContent)).toEqual(["Approved", "Open", "Open"]);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Gamma" } });
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(rows()[0]);
    expect(await panel().findByRole("heading", { name: "Gamma" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Back to all tasks" }));
    expect(chosen()).toEqual(["Heat pumps"]);
  });
});

it("Next task goes to a task of the list, not to one that arrived meanwhile and is held back", async () => {
  server.parts = server.parts.map((p, i) => (i < 2 ? { ...p, status: "done", label: "Approved" } : p));
  await openHeat();
  server.you = [task("NEW"), ...server.you];
  await press("Approve");
  expect(await screen.findByRole("button", { name: "Show 1 new task" })).toBeTruthy();
  await press("Next task");
  await waitFor(() => expect(address()).toBe("?task=B"));
  expect(row("Task NEW")).toBeUndefined();
});

describe("the row of a task just decided", () => {
  const wide = () => vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === PANEL_DOCKED, media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  const settled = () => document.querySelector<HTMLElement>(".ibx-settled");
  /** Decides Heat pumps, which has only Gamma left, beside the list. */
  async function finish() {
    wide();
    server.parts = server.parts.map((p, i) => (i < 2 ? { ...p, status: "done", label: "Approved" } : p));
    await openHeat();
    await press("Approve");
    await waitFor(() => expect(settled()).toBeTruthy());
  }
  const undo = () => fireEvent.click(within(settled()!).getByRole("button", { name: "Undo" }));
  const later = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
  const slowly = () => vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"], now: NOW });

  it("stays in its place with the decision and the only Undo, while the count already falls", async () => {
    await finish();
    expect(rows().map((r) => r.querySelector("b")!.textContent)).toEqual(["Heat pumps", "Task B"]);
    expect(settled()!.textContent).toContain("Gamma: Approved");
    expect(await panel().findByRole("heading", { name: "All done" })).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Undo" })).toHaveLength(1);
    await waitFor(() => expect(screen.getByRole("tab", { name: /^For you/ }).textContent).toBe("For you1"));
    expect(rows()).toHaveLength(2);
  });

  it("brings the task back in the list and in the panel", async () => {
    await finish();
    undo();
    await waitFor(() => expect(settled()).toBeNull());
    expect(server.posted.at(-1)).toEqual({ path: "/api/inbox/reopen", body: { task: T, key: "Gamma", at: "2026-12-23T09:02:00Z" } });
    expect(rows().map((r) => r.querySelector("b")!.textContent)).toEqual(["Heat pumps", "Task B"]);
    expect(await panel().findByText("3 of 3")).toBeTruthy();
    expect(await panel().findByRole("button", { name: "Approve" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("keeps Undo after Next task, and leaves the panel on that task", async () => {
    await finish();
    await press("Next task");
    expect(await panel().findByRole("heading", { name: "Fjord Shipping" })).toBeTruthy();
    undo();
    await waitFor(() => expect(settled()).toBeNull());
    expect(rows()).toHaveLength(2);
    expect(address()).toBe("?task=B");
  });

  it("goes after six seconds, but not while the pointer or the focus is on it", async () => {
    await finish();
    slowly();
    fireEvent.pointerEnter(settled()!);
    fireEvent.pointerLeave(settled()!);
    await later(5900);
    fireEvent.pointerEnter(settled()!);
    await later(20_000);
    expect(settled()).toBeTruthy();
    fireEvent.pointerLeave(settled()!);
    fireEvent.focus(within(settled()!).getByRole("button", { name: "Undo" }));
    await later(20_000);
    expect(settled()).toBeTruthy();
    fireEvent.blur(within(settled()!).getByRole("button", { name: "Undo" }));
    await later(6300);
    expect(settled()).toBeNull();
    expect(rows()).toHaveLength(1);
  });

  it("says why Undo failed, and stays", async () => {
    await finish();
    server.fail["/api/inbox/reopen"] = () => json({ detail: "Already used elsewhere. Change it in Theme Lab." }, 409);
    undo();
    expect((await within(settled()!).findByRole("alert")).textContent).toBe("Already used elsewhere. Change it in Theme Lab.");
    slowly();
    await later(20_000);
    expect(settled()).toBeTruthy();
  });

  it("offers no Undo where a second person confirms", async () => {
    server.fail["/api/inbox/decisions"] = () => {
      server.parts[2] = { ...server.parts[2], status: "waiting", label: "Approved" };
      return json({ label: "Approved", reopen: false, waiting: true, note: null, at: null });
    };
    await finish();
    expect(settled()!.textContent).toContain("Gamma: Approved, a second person confirms");
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("gives way to the next decision: only one Undo at a time", async () => {
    server.you = [HEAT, task("B"), task("C")];
    await finish();
    await press("Next task");
    await panel().findByRole("heading", { name: "Fjord Shipping" });
    server.fail["/api/inbox/decisions"] = () => {
      server.you = server.you.filter((t) => t.id !== "B");
      return json({ label: "Approved", reopen: true, waiting: false, note: null, at: "2026-12-23T09:05:00Z" });
    };
    await press("Approve");
    await waitFor(() => expect(settled()!.dataset.row).toBe("B"));
    expect(document.querySelectorAll(".ibx-settled")).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Undo" })).toHaveLength(1);
  });

  it("comes back with the reason when Undo fails after a further decision", async () => {
    server.you = [HEAT, task("B"), task("C")];
    await finish();
    let answer!: (r: Response) => void;
    server.fail["/api/inbox/reopen"] = () => new Promise<Response>((done) => { answer = done; }) as never;
    undo();
    await press("Next task");
    await panel().findByRole("heading", { name: "Fjord Shipping" });
    server.fail["/api/inbox/decisions"] = () => {
      server.you = server.you.filter((t) => t.id !== "B");
      return json({ label: "Approved", reopen: true, waiting: false, note: null, at: "2026-12-23T09:05:00Z" });
    };
    await press("Approve");
    await waitFor(() => expect(settled()!.dataset.row).toBe("B"));
    await act(async () => answer(json({ detail: "Already used elsewhere." }, 409)));
    expect((await screen.findByText("Already used elsewhere.")).closest("tr")!.dataset.row).toBe(T);
  });

  /** Undo is pressed and the server takes its time; `answer` sends its reply. */
  function slowUndo(): (r: Response) => Promise<void> {
    let answer!: (r: Response) => void;
    server.fail["/api/inbox/reopen"] = () => new Promise<Response>((done) => { answer = done; }) as never;
    undo();
    return async (r) => {
      await waitFor(() => expect(answer).toBeTruthy());
      await act(async () => answer(r));
    };
  }
  const THREE: TaskPart[] = ["One", "Two", "Three"].map((key) => ({ key, cells: [key], status: "open", label: null }));
  const tab = (name: RegExp) => fireEvent.click(screen.getByRole("tab", { name }));

  it("an Undo that takes longer does not move the panel of the task opened meanwhile", async () => {
    server.others = THREE;
    await finish();
    const answer = slowUndo();
    await press("Next task");
    expect(await panel().findByText("1 of 3")).toBeTruthy();
    await press("Next");
    expect(await panel().findByText("2 of 3")).toBeTruthy();
    await answer(json({}));
    await waitFor(() => expect(settled()).toBeNull());
    expect(address()).toBe("?task=B");
    expect(panel().getByText("2 of 3")).toBeTruthy();
  });

  it("tells of an Undo that failed while another tab was open, once", async () => {
    await finish();
    const answer = slowUndo();
    tab(/^Done/);
    await answer(json({ detail: "Already used elsewhere." }, 409));
    tab(/^For you/);
    expect((await screen.findByRole("alert")).textContent).toBe("Already used elsewhere.");
    tab(/^Done/);
    tab(/^For you/);
    await waitFor(() => expect(rows().length).toBeGreaterThan(0));
    expect(settled()).toBeNull();
  });

  it("does not come back when its time passed while it was searched away", async () => {
    await finish();
    slowly();
    fireEvent.pointerEnter(settled()!);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Task B" } });
    await later(1000);
    expect(settled()).toBeNull();
    await later(6300);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "" } });
    await later(1000);
    expect(rows().map((r) => r.dataset.row)).toEqual(["B"]);
  });

  it("ends when several parts of another task are approved at once", async () => {
    server.others = THREE;
    await finish();
    await press("Next task");
    await panel().findByText("1 of 3");
    fireEvent.click(await panel().findByRole("button", { name: "Show as a list" }));
    const box = await screen.findByRole<HTMLInputElement>("checkbox", { name: "Approve One" });
    await waitFor(() => expect(box.disabled).toBe(false));
    fireEvent.click(box);
    const go = screen.getByRole("button", { name: "Hold to approve 1" });
    fireEvent.click(go);
    fireEvent.click(go);
    await screen.findByText("1 approved.");
    fireEvent.click(screen.getByRole("button", { name: "Back to all tasks" }));
    await waitFor(() => expect(rows().length).toBeGreaterThan(0));
    expect(settled()).toBeNull();
  });

  it("folds away together with the time headings that nobody needs without it", async () => {
    server.you = [task("C"), { ...HEAT, since: new Date(NOW.getTime() - 60_000).toISOString() }, task("B")];
    await finish();
    const heads = () => [...document.querySelectorAll<HTMLElement>(".ibx-when")].map((h) => `${h.textContent}${h.dataset.leaving ? " folds" : ""}`);
    expect(heads()).toEqual(["Yesterday", "Last hour", "Yesterday"]);
    slowly();
    fireEvent.pointerEnter(settled()!);
    fireEvent.pointerLeave(settled()!);
    await later(6050);
    expect(settled()!.dataset.leaving).toBe("true");
    expect(heads()).toEqual(["Yesterday folds", "Last hour folds", "Yesterday folds"]);
    await later(300);
    expect(heads()).toEqual([]);
  });

  it("keeps the heading over the other tasks of its time", async () => {
    server.you = [HEAT, task("B"), task("C", { since: "2026-12-01T08:00:00Z" })];
    await finish();
    slowly();
    fireEvent.pointerEnter(settled()!);
    fireEvent.pointerLeave(settled()!);
    await later(6050);
    expect(settled()!.dataset.leaving).toBe("true");
    expect(document.querySelectorAll(".ibx-when")).toHaveLength(2);
    expect(document.querySelector(".ibx-when[data-leaving]")).toBeNull();
  });

  it("is left out where the panel lies over the list: there the panel has the Undo", async () => {
    server.parts = server.parts.map((p, i) => (i < 2 ? { ...p, status: "done", label: "Approved" } : p));
    await openHeat();
    await press("Approve");
    expect(await panel().findByRole("button", { name: "Undo" })).toBeTruthy();
    expect(settled()).toBeNull();
  });
});

describe("a press too many", () => {
  it("does not decide the company that has just come up", async () => {
    server.part = { buttons: BUTTONS as InboxPart["buttons"] }; // every company has Approve in the same place
    await openHeat();
    await press("Approve");
    await panel().findByText("2 of 3");
    fireEvent.click(await panel().findByRole("button", { name: "Approve" }));
    fireEvent.keyDown(document, { key: "a" });
    await ready("Approve");
    fireEvent.keyDown(document, { key: "a", repeat: true }); // A held down
    expect(decisions().map((d) => d.key)).toEqual(["Alpha"]);
    fireEvent.keyDown(document, { key: "a" });
    await panel().findByText("3 of 3");
    expect(decisions().map((d) => d.key)).toEqual(["Alpha", "Beta"]);
  });
});

describe("a task that cannot be read, or that others finish", () => {
  const broken = () => json({}, 500);
  it.each([["the task", "/api/inbox/task"], ["the part", "/api/inbox/part"]])("says so for %s, and reads it again", async (_, path) => {
    server.fail[path] = broken;
    inbox(`?task=${encodeURIComponent(T)}`);
    expect(await panel().findByText("This could not be loaded", {}, { timeout: 4000 })).toBeTruthy();
    server.fail = {};
    await press("Try again");
    expect(await panel().findByRole("button", { name: "Approve" })).toBeTruthy();
  });

  it("does not say that all is done while a second person decides", async () => {
    server.parts = [{ ...server.parts[0], status: "done", label: "Approved" }, { ...server.parts[1], status: "waiting", label: "Approved" }];
    inbox(`?task=${encodeURIComponent(T)}`);
    expect(await panel().findByRole("heading", { name: "Your part is done" })).toBeTruthy();
    expect([...document.querySelectorAll(".ctx-panel .ibx-facts > div")].map((d) => d.textContent)).toEqual(["Approved1", "Waits for a second person1"]);
    expect(panel().getByText(/once a second person has decided.*“Waiting for others”/)).toBeTruthy();
  });

  it("uncovers the list of parts on a phone", async () => {
    vi.stubGlobal("scrollTo", vi.fn());
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={["/inbox"]}><AppEntry /></MemoryRouter></QueryClientProvider>);
    await waitFor(() => expect(row("Heat pumps")).toBeTruthy(), { timeout: 5000 });
    fireEvent.click(row("Heat pumps"));
    const over = await screen.findByRole("complementary", { name: "Context" });
    fireEvent.click(await within(over).findByRole("button", { name: "Show as a list" }));
    await waitFor(() => expect(screen.queryByRole("complementary", { name: "Context" })).toBeNull());
    expect(rows()).toHaveLength(3);
    fireEvent.click(row("Gamma"));
    expect(await screen.findByRole("complementary", { name: "Context" })).toBeTruthy();
  });
});

describe("Done and Waiting for others", () => {
  it("opens a decision again (AC-52)", async () => {
    server.done = [{ task: T, key: "Beta", title: "Beta", workspace: "Theme Lab", label: "Changed", reason: "Belongs. It does", at: NOW.toISOString(), reopen: true, note: null },
      { task: "V", key: "-", title: "Voting policy", workspace: "StewardIQ", label: "Released", reason: "", at: "2026-12-18T09:00:00Z", reopen: false, note: "Already used elsewhere. Change it in StewardIQ." }];
    server.parts[1] = { ...server.parts[1], status: "done", label: "Changed" };
    inbox("?tab=done");
    await waitFor(() => expect(rows()).toHaveLength(2));
    expect([...row("Beta").children].map((c) => c.textContent)).toEqual(["BetaBelongs. It does", "Theme Lab", "Changed", "10:00"]);
    fireEvent.click(row("Voting policy"));
    expect(await panel().findByText("Already used elsewhere. Change it in StewardIQ.")).toBeTruthy();
    expect(panel().queryByRole("button", { name: "Open again" })).toBeNull();
    fireEvent.click(row("Beta"));
    expect(await panel().findByText("Belongs. It does")).toBeTruthy();
    await press("Open again");
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(screen.getByRole("tab", { name: /^For you/ }));
    await waitFor(() => expect(row("Heat pumps").children[2].textContent).toBe("3 companies"));
  });

  it("closes the panel that lies over the list on a phone once its task is gone", async () => {
    server.done = [{ task: T, key: "Beta", title: "Beta", workspace: "Theme Lab", label: "Changed", reason: "", at: NOW.toISOString(), reopen: true, note: null }];
    vi.stubGlobal("scrollTo", vi.fn());
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={["/inbox?tab=done"]}><AppEntry /></MemoryRouter></QueryClientProvider>);
    await waitFor(() => expect(rows()).toHaveLength(1), { timeout: 5000 });
    fireEvent.click(rows()[0]);
    const over = await screen.findByRole("complementary", { name: "Context" });
    fireEvent.click(await within(over).findByRole("button", { name: "Open again" }));
    await waitFor(() => expect(screen.queryByRole("complementary", { name: "Context" })).toBeNull());
  });

  it("says why a decision cannot be opened again", async () => {
    server.done = [{ task: T, key: "Beta", title: "Beta", workspace: "Theme Lab", label: "Approved", reason: "", at: NOW.toISOString(), reopen: true, note: null }];
    server.fail["/api/inbox/reopen"] = () => json({ detail: "Already used elsewhere. Change it in Theme Lab." }, 409);
    inbox("?tab=done");
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(rows()[0]);
    await panel().findByRole("button", { name: "Open again" });
    await press("Open again");
    expect((await panel().findByRole("alert")).textContent).toBe("Already used elsewhere. Change it in Theme Lab.");
  });

  it("withdraws what waits for somebody else (AC-54)", async () => {
    server.waiting = [task("W", { title: "Capex facts", waits_for: "A second approver", withdraw: true })];
    server.part = { buttons: [] };
    inbox("?tab=waiting");
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(rows()[0]);
    expect(await panel().findByText("Waits for: A second approver")).toBeTruthy();
    await panel().findByRole("button", { name: "Withdraw" });
    await press("Withdraw");
    expect(await screen.findByText("Nothing of yours waits for someone else.")).toBeTruthy();
    expect(server.posted).toEqual([{ path: "/api/inbox/withdraw", body: { task: "W" } }]);
  });

  it("offers no button to somebody who only reads (AC-53)", async () => {
    server.part = { buttons: [], note: "You can read this, but not decide it." };
    inbox(`?task=${encodeURIComponent(T)}`);
    expect(await panel().findByText("You can read this, but not decide it.")).toBeTruthy();
    expect(panel().queryByRole("button", { name: "Approve" })).toBeNull();
  });
});

describe("the keys of the Inbox (AC-56)", () => {
  const key = (k: string) => fireEvent.keyDown(document, { key: k });

  it("moves with J and K and sends one decision with A", async () => {
    inbox();
    await waitFor(() => expect(rows()).toHaveLength(2));
    key("j");
    await waitFor(() => expect(chosen()).toEqual(["Heat pumps"]));
    key("j");
    await waitFor(() => expect(chosen()).toEqual(["Task B"]));
    key("k");
    await waitFor(() => expect(chosen()).toEqual(["Heat pumps"]));
    await panel().findByText("Alpha");
    await ready("Approve");
    key("a");
    await panel().findByText("2 of 3");
    expect(decisions()).toHaveLength(1);
    expect(decisions()[0]).toMatchObject({ verb: "approve", key: "Alpha" });
  });

  it("opens the forms with O and R, and sends nothing", async () => {
    await openHeat();
    await ready("Change");
    key("o");
    expect(panel().getByText("Right answer")).toBeTruthy();
    await press("Cancel");
    key("r");
    expect(panel().getByLabelText("Why do you reject this?")).toBeTruthy();
    expect(server.posted).toEqual([]);
  });
});

describe("how the Inbox writes numbers and days", () => {
  it("counts in the unit of the task", () => {
    expect([openText({ open: 1, unit: ["company", "companies"] }), openText({ open: 11, unit: ["company", "companies"] }), openText({ open: 1, unit: null }), openText({ open: 1200, unit: null })]).toEqual(["1 company", "11 companies", "1", "1,200"]);
  });
  it("shows a due date as its day", () => {
    expect([dueText("2026-12-29"), dueText(null)]).toEqual(["29 Dec", ""]);
  });
});

describe("the review addresses", () => {
  it("sends #/review and its sub-paths to the Inbox or the run's review", () => {
    expect(["#/review", "#/review/extraction/r1", "#/review/identity/r2", "#/tape", "#/review/theme/r3", "#/review/transition_plan/r4"].map(redirectHash))
      .toEqual(["#/inbox", "#/argus/review/r1", "#/inbox", "#/inbox", "#/theme/r3", "#/argus/review/r4"]);
  });
});

describe("the Inbox by time, and what is only to know", () => {
  const groups = () => [...document.querySelectorAll(".ibx-when")].map((g) => g.textContent);
  it("has a heading for each time, none where all came at the same one, and none when it is sorted by what is open", async () => {
    server.you = [{ ...HEAT, since: new Date(NOW.getTime() - 60_000).toISOString() }, task("B")];
    inbox();
    await waitFor(() => expect(groups()).toEqual(["Last hour", "Yesterday"]));
    fireEvent.click(screen.getByRole("button", { name: "Most open" }));
    expect(groups()).toEqual([]);
  });
  it("lists the runs since yesterday with how far they are, and opens one", async () => {
    server.runs = [run("R1", { status: "running", completed_count: 25 }), run("R2", { completed_count: 40 }), run("R3", { updated_at: "2026-12-01T08:00:00Z" })];
    inbox("?tab=info");
    await waitFor(() => expect(rows()).toHaveLength(2));
    expect(groups()).toEqual(["Running now", "Last hour"]);
    expect(rows()[0].textContent).toContain("25 of 40 companies");
    expect(rows()[0].querySelector(".ui-ring")).toBeTruthy();
    fireEvent.click(rows()[0]);
    await waitFor(() => expect(address()).toBe("")); // it moved to the run; the panel has nothing to show
    expect(shown).not.toHaveBeenCalled();
  });
});

it("ARP answers a question about a part under it; nothing is decided", async () => {
  await openHeat();
  fireEvent.change(await panel().findByLabelText("Your question about this"), { target: { value: "Which page?" } });
  fireEvent.click(panel().getByRole("button", { name: "Ask" }));
  expect(await panel().findByText("Page 3 names them.")).toBeTruthy();
  expect(panel().getByText("Which page?")).toBeTruthy();
  expect(panel().getByRole("link", { name: "Open the chat" }).getAttribute("href")).toBe("#/agent/chat/th1");
  expect(server.posted.find((x) => x.path === "/api/agent/turns")!.body.question).toBe("About “Alpha” (Heat pumps): Which page?");
  expect(decisions()).toEqual([]);
});

it("ARP says that it is still working when the answer takes longer", async () => {
  await openHeat();
  server.fail["/api/agent/turns"] = () => json({ turn_id: "t1", thread_id: "th1", status: "running", route: "code", question: "Q", narrative: null });
  fireEvent.change(await panel().findByLabelText("Your question about this"), { target: { value: "How many?" } });
  fireEvent.click(panel().getByRole("button", { name: "Ask" }));
  expect(await panel().findByText("ARP is still working on it. The answer comes in the chat.")).toBeTruthy();
});

describe("collecting", () => {
  const tick = (name: string) => screen.getByRole<HTMLInputElement>("checkbox", { name: new RegExp(`^Approve ${name}, `) });
  it("ticks only what was opened, approves it with its state, and takes it back", async () => {
    await openHeat();
    fireEvent.click(await panel().findByRole("button", { name: "Show as a list" }));
    await waitFor(() => expect(tick("Alpha").disabled).toBe(false));
    expect(tick("Gamma").disabled).toBe(true); // nobody decides what they do not see
    if (!tick("Alpha").checked) fireEvent.click(tick("Alpha"));
    const go = screen.getByRole("button", { name: "Hold to approve 1" });
    fireEvent.click(go);
    expect(decisions()).toEqual([]);
    fireEvent.click(go);
    await waitFor(() => expect(decisions()).toEqual([{ task: T, key: "Alpha", etag: "E0", verb: "approve", reason: "" }]));
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(server.posted.some((x) => x.path === "/api/inbox/reopen" && x.body.key === "Alpha")).toBe(true));
  });

  const pause = (ms = 700) => act(() => new Promise<void>((done) => { setTimeout(done, ms); }));
  const sure = () => { server.parts = server.parts.map((p) => ({ ...p, cells: [p.key, "Belongs", "90 %"] })); };
  /** The list of parts with Alpha ticked by itself; its panel can be closed. */
  async function ticked() {
    sure();
    const view = inbox(`?task=${T}`);
    fireEvent.click(await panel().findByRole("button", { name: "Show as a list" }));
    await waitFor(() => expect(tick("Alpha").checked).toBe(true));
    return { close: () => view.rerender(<Harness search="" closed />), reopen: () => view.rerender(<Harness search="" />) };
  }
  const hold = (name: string) => { const go = screen.getByRole("button", { name }); fireEvent.click(go); fireEvent.click(go); };
  const reread = () => act(async () => { window.dispatchEvent(new Event("arp:decided")); });

  it("does not tick a part by itself again once its approval was taken back in the panel", async () => {
    await ticked();
    await press("Approve");
    await press("Undo");
    await waitFor(() => expect(tick("Alpha").disabled).toBe(false));
    await pause();
    expect(tick("Alpha").checked).toBe(false);
  });
  it("does not count a part as read while the panel is closed", async () => {
    const { close, reopen } = await ticked();
    close();
    fireEvent.click(row("Gamma"));
    await pause();
    expect([tick("Gamma").checked, tick("Gamma").disabled]).toEqual([false, true]);
    reopen();
    await waitFor(() => expect(tick("Gamma").checked).toBe(true));
  });
  it("sends the state that was read, not a newer one that came behind a closed panel", async () => {
    const { close } = await ticked();
    close();
    server.part = { etag: "NEW" };
    await reread();
    await pause();
    hold("Hold to approve 1");
    await waitFor(() => expect(decisions()).toEqual([expect.objectContaining({ key: "Alpha", etag: "E0" })]));
  });
  it("takes the tick away when the part comes in another state", async () => {
    await ticked();
    server.part = { etag: "NEW" };
    await reread();
    await waitFor(() => expect(tick("Alpha").checked).toBe(false));
    await pause();
    expect([tick("Alpha").checked, tick("Alpha").disabled]).toEqual([false, false]); // read again, but the person ticks it
  });
  it("a refused part has to be read again and is not ticked by itself", async () => {
    await ticked();
    server.fail["/api/inbox/decisions"] = () => { server.part = { etag: "NEW" }; return json({ detail: "It changed meanwhile" }, 409); };
    hold("Hold to approve 1");
    expect((await screen.findByRole("alert")).textContent).toContain("It changed meanwhile");
    expect(screen.getByText("None approved.")).toBeTruthy();
    await pause();
    expect([tick("Alpha").checked, tick("Alpha").disabled]).toEqual([false, false]);
  });
  it("keeps the result with its own task when the person goes on meanwhile", async () => {
    await ticked();
    let come = () => {};
    server.fail["/api/inbox/decisions"] = async () => { await new Promise<void>((done) => { come = done; }); return json({ label: "Approved", reopen: true, waiting: false, note: null, at: "2026-12-23T09:00:00Z" }); };
    hold("Hold to approve 1");
    fireEvent.click(await screen.findByRole("button", { name: "Back to all tasks" }));
    fireEvent.click(row("Task B"));
    await waitFor(() => expect(address()).toContain("task=B"));
    await act(async () => come());
    await pause();
    expect(screen.queryByText(/approved\.$/)).toBeNull();
    fireEvent.click(row("Heat pumps"));
    fireEvent.click(await panel().findByRole("button", { name: "Show as a list" }));
    expect(await screen.findByText("1 approved.")).toBeTruthy();
  });
  it("says when a second person confirms, and what Undo cannot take back", async () => {
    await ticked();
    fireEvent.click(row("Gamma"));
    await waitFor(() => expect(tick("Gamma").checked).toBe(true));
    let sent = 0;
    server.fail["/api/inbox/decisions"] = () => json({ label: "Approved", reopen: sent++ > 0, waiting: sent === 1, note: null, at: "2026-12-23T09:00:00Z" });
    hold("Hold to approve 2");
    expect(await screen.findByText("2 approved, 1 of them waits for a second person.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByText("No way back for: Alpha. The others are open again.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });
});

it("has no time headings where due dates lead, since the server puts these first", async () => {
  server.you = [{ ...HEAT, due: "2026-12-29", since: "2026-12-01T08:00:00Z" }, task("B", { since: NOW.toISOString() })];
  inbox();
  await waitFor(() => expect(rows()).toHaveLength(2));
  expect(document.querySelector(".ibx-when")).toBeNull();
});

describe("a decision without an answer (spec recheck-findings, slice 1)", () => {
  it("AC-13: Withdraw says so after 30 s", async () => {
    server.waiting = [task("W", { title: "Capex facts", waits_for: "A second approver", withdraw: true })];
    server.part = { buttons: [] };
    inbox("?tab=waiting");
    await waitFor(() => expect(rows()).toHaveLength(1));
    fireEvent.click(rows()[0]);
    await ready("Withdraw");
    answerWrites(/withdraw$/, never);
    await pressUnanswered(() => panel().getByRole("button", { name: "Withdraw" }));
  });

  it("AC-15: several parts at once stop at the one without an answer, and the rest stays ticked", async () => {
    server.parts = NAMES.map((key) => ({ key, cells: [key, "Belongs", "90 %"], status: "open", label: null })) as TaskPart[];
    server.part = { buttons: BUTTONS } as never;
    inbox(`?task=${T}`);
    fireEvent.click(await panel().findByRole("button", { name: "Show as a list" }));
    const tick = (name: string) => screen.getByRole<HTMLInputElement>("checkbox", { name: new RegExp(`^Approve ${name}, `) });
    for (const name of NAMES) {
      fireEvent.click(row(name));
      await waitFor(() => expect(tick(name).checked).toBe(true));
    }
    server.fail["/api/inbox/decisions"] = () => (decisions().length === 1 ? undefined as never : never());
    const go = screen.getByRole("button", { name: "Hold to approve 3" });
    stopClock();
    fireEvent.click(go);
    fireEvent.click(go);
    await seconds(0);
    await seconds(30);
    expect(decisions().map((d) => d.key)).toEqual(["Alpha", "Beta"]);
    expect(alerts()).toHaveLength(1);
    expect(alerts()[0]).toMatch(new RegExp(`Beta.*${NO_ANSWER_YET}$`));
    expect([tick("Beta").checked, tick("Gamma").checked]).toEqual([true, true]);
  });
});
