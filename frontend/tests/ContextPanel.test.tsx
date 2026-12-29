// The context panel and its Ask tab (spec context-panel, slice 1; the Ask drawer of spec app-a1b-layout, slice 2, before): the panel frame, its keys and
// remembered state, the sidebar collapse, and the Ask chat (askContext, asking, Chats, the palette's ask).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { AppEntry } from "../src/App";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { askContext, turnWorkspaceName } from "../src/lib/askContext";
import { dropOverlay, pushOverlay } from "../src/lib/overlays";
import { createQueryClient } from "../src/lib/queryClient";
import { turn } from "./agentTurn";
import { inMore, moreButton } from "./more";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

let posts: Record<string, unknown>[] = [];
const THREADS = [
  { thread_id: "A", title: "A", workspace: "argus", updated_at: "2026-12-12T10:05:00Z", turns: 3 },
  { thread_id: "B", title: "B", workspace: "home", updated_at: "2026-12-11T09:00:00Z", turns: 1 },
];
/** The typed client calls fetch with a Request, so the turn routes are stubbed on `api`; the plain `request` routes on fetch. */
function stub(o: { role?: "analyst" | "viewer"; fail?: boolean } = {}) {
  posts = [];
  hold = null;
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (url.pathname === "/api/waiting") return json({ total: 0, review: 0, decisions: 0, ballots: 0 });
    if (url.pathname === "/api/runs") return json({ runs: [] });
    if (url.pathname === "/api/review/items") return json({ items: [] });
    if (url.pathname === "/api/stewardship/drafts") return json({ drafts: [] });
    if (url.pathname === "/api/feeds") return json({ feeds: [] });
    if (/\/calls$/.test(url.pathname)) return json([]); // a run page's Log pane reads the model calls as a list
    return json({});
  }));
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u1", name: "Alice", role: o.role ?? "analyst" });
  vi.spyOn(api, "listTurnThreads").mockResolvedValue(THREADS);
  vi.spyOn(api, "getTurnThread").mockResolvedValue([1, 2, 3].map((n) => turn({ turn_id: `a${n}`, thread_id: "A", question: `Q${n}` })));
  vi.spyOn(api, "postAgentTurn").mockImplementation((body) => {
    posts.push(JSON.parse(JSON.stringify(body))); // as sent: an undefined thread_id is left out
    if (o.fail) return Promise.reject(new Error("503: Model busy"));
    return new Promise((resolve) => { hold = resolve; });
  });
}
let hold: ((t: ReturnType<typeof turn>) => void) | null = null;
let n = 0;
const answer = (over = {}) => hold!(turn({ turn_id: `t${++n}`, thread_id: "TH1", question: "q", ...over }));
function GoTo({ to }: { to: string }) {
  const navigate = useNavigate();
  return <button onClick={() => navigate(to)}>go to {to}</button>;
}
const mount = (path = "/home") => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[path]}><AppEntry /><GoTo to="/rdLab" /><GoTo to="/home" /></MemoryRouter></QueryClientProvider>);
const panel = () => screen.queryByRole("complementary", { name: "Context" });
const composer = () => screen.getByRole("textbox", { name: "Question" }) as HTMLTextAreaElement;
/** `/` (the panel lies over the page here: no media query matches in jsdom), then waits until the person's role is known, as the composer is disabled before. */
async function openPanel() {
  // the `/` key is read by a handler the page installs after its first render: a press before that opens nothing (CI under load), so it is repeated until the panel is there
  await waitFor(() => {
    if (!panel()) fireEvent.keyDown(document.body, { key: "/" });
    expect(composer().disabled).toBe(false);
  }, { timeout: 5000 }); // a lazy page chunk can load slowly under coverage
}
const press = (key: string, o: KeyboardEventInit = {}) => fireEvent.keyDown(document.activeElement ?? document.body, { key, ...o });

beforeEach(() => {
  if (!HTMLDialogElement.prototype.showModal) HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  if (!HTMLDialogElement.prototype.close) HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); };
  vi.stubGlobal("scrollTo", vi.fn());
  Element.prototype.scrollIntoView = vi.fn();
  stub();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("askContext (AC-49, AC-49b)", () => {
  const at = (hash: string) => { const a = askContext(hash, "X"); return [a.context, a.kind, a.label]; };
  it("maps every page to what the router is told and what the Ask tab shows", () => {
    expect(at("#/argus/ledger/C9")).toEqual([{ workspace: "argus", company_id: "C9" }, "Company", "X"]);
    expect(at("#/companies/C9/facts")).toEqual([{ workspace: "data_hub", company_id: "C9" }, "Company", "X"]);
    expect(at("#/taxonomy/graph/T1/2")).toEqual([{ workspace: "rd_lab", taxonomy_id: "T1" }, "Theme", "X"]);
    expect(at("#/taxonomy/theme/T1")).toEqual([{ workspace: "rd_lab", taxonomy_id: "T1" }, "Theme", "X"]);
    expect(at("#/argus")).toEqual([{ workspace: "argus" }, "Workspace", "Argus View"]);
    expect(at("#/rdLab")).toEqual([{ workspace: "rd_lab" }, "Workspace", "Theme Lab"]);
    expect(at("#/transitionIntel")).toEqual([{ workspace: "transition" }, "Workspace", "Design Studio"]);
    expect(at("#/history")).toEqual([{ workspace: "home" }, "Home", "Everything you can see"]);
    expect(at("#/home")).toEqual([{ workspace: "home" }, "Home", "Everything you can see"]);
    // the workspace workspaceOfRoute names, not the tab (#/argus/desk is Theme Lab's, a transition plan run is Design Studio's)
    expect(at("#/argus/desk")[0]).toEqual({ workspace: "rd_lab" });
    expect(at("#/argus/new/transition_plan")[0]).toEqual({ workspace: "transition" });
  });
  it("a run page sends the run, and an Argus screen without a run is Argus View", () => {
    for (const screen of ["monitor", "inspector", "review"]) expect(at(`#/argus/${screen}/R1/c1`)).toEqual([{ workspace: "argus", run_id: "R1" }, "Run", "X"]);
    expect(at("#/argus/runs")[0]).toEqual({ workspace: "argus" });
    expect(at("#/argus/review")[0]).toEqual({ workspace: "argus" });
  });
  it("names the Chats list's workspaces", () => {
    expect(["home", "argus", "rd_lab", "transition", "stewardiq", "data_hub"].map(turnWorkspaceName)).toEqual(["Home", "Argus View", "Theme Lab", "Design Studio", "StewardIQ", "Data Hub"]);
  });
});

describe("the keys in the palette's footer (AC-40, spec research-workbench slice 1)", () => {
  const keys = () => document.querySelector(".palette-keys")!.textContent!.replace(/\s+/g, " ").trim();
  it("end with / ask on every page, after the page's own keys, then the palette's own", async () => {
    mount("/inbox");
    await screen.findByRole("heading", { level: 1 });
    fireEvent.keyDown(document.body, { key: "k", ctrlKey: true });
    await waitFor(() => expect(keys()).toBe("J K move A approve O change R reject / ask ↑ ↓ move Enter open Esc close"));
    cleanup();
    mount("/history");
    await screen.findByRole("heading", { level: 1 });
    fireEvent.keyDown(document.body, { key: "k", ctrlKey: true });
    await waitFor(() => expect(keys()).toBe("/ ask ↑ ↓ move Enter open Esc close"));
  });
});

describe("the search of the whole app stands in the left pane of Agent ARP", () => {
  it("opens on a phone through Chats and search", async () => {
    vi.stubGlobal("matchMedia", vi.fn((query: string) => ({ matches: query === "(max-width: 759px)", media: query, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    Element.prototype.scrollTo = vi.fn();
    vi.spyOn(api, "listTurnThreads").mockResolvedValue([]);
    vi.stubGlobal("fetch", vi.fn(async () => json([]))); // no chats, plans or documents yet
    mount("/agent");
    fireEvent.click(await screen.findByRole("button", { name: "Chats and search" }));
    fireEvent.click(await screen.findByRole("button", { name: /^Search/ }));
    expect(await waitFor(() => document.querySelector(".palette-keys"))).not.toBeNull();
  });
});

describe("the panel over the page, below 1280 px (AC-13)", () => {
  it("offers the chat on every page once the person opens the panel with its switch, so no keyboard is needed", async () => {
    mount("/inbox");
    await screen.findByRole("heading", { level: 1 });
    fireEvent.click(screen.getByRole("button", { name: /^More/ }));
    fireEvent.click(screen.getByRole("button", { name: "Panel" }));
    fireEvent.click(await screen.findByRole("tab", { name: "Ask" }));
    await waitFor(() => expect(composer().disabled).toBe(false));
  });

  it("is not in the page until / opens it, with the composer focused and the page as context; Esc closes it and gives the focus back", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    expect(panel()).toBeNull();
    const logo = screen.getByRole("link", { name: "ARP home" });
    logo.focus();
    press("/");
    expect(panel()).toBeTruthy();
    expect(document.activeElement).toBe(composer());
    const context = document.querySelector(".ask-context")!;
    expect(context.textContent).toBe("Everything you can see Home Use this page");
    press("Escape");
    expect(panel()).toBeNull();
    expect(document.activeElement).toBe(logo);
  });

  it("opens with Panel under More and closes with Close panel, back on More", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    fireEvent.click(inMore("Panel"));
    expect(panel()).toBeTruthy();
    fireEvent.click(within(panel()!).getByRole("button", { name: "Close panel" }));
    expect(panel()).toBeNull();
    expect(document.activeElement).toBe(moreButton());
  });

  it("ignores / typed into a field and while a dialog is open", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    const input = document.body.appendChild(document.createElement("input"));
    input.focus();
    fireEvent.keyDown(input, { key: "/" });
    expect(panel()).toBeNull();
    input.remove();
    fireEvent.keyDown(document.body, { key: "k", ctrlKey: true });
    await screen.findByRole("dialog", { name: "Search or ask" });
    fireEvent.keyDown(document.body, { key: "/" });
    expect(panel()).toBeNull();
  });

  it("Esc closes only the overlay opened last", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    press("/");
    pushOverlay("wait"); // the wait chart opened after the panel
    press("Escape");
    expect(panel()).toBeTruthy();
    dropOverlay("wait");
    press("Escape");
    expect(panel()).toBeNull();
  });

  it("a second / only focuses the composer", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    press("/");
    screen.getByRole("button", { name: "Close panel" }).focus();
    press("/");
    expect(document.activeElement).toBe(composer());
    expect(screen.getAllByRole("complementary", { name: "Context" })).toHaveLength(1);
  });
});

describe("asking (AC-45 to AC-47, AC-53, AC-54)", () => {
  it("sends the question with the page's context, says that it waits for ARP while it is out, then the answer; the next question continues the thread", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    await openPanel();
    fireEvent.change(composer(), { target: { value: "zzqx which runs failed" } });
    press("Enter");
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toEqual({ question: "zzqx which runs failed", context: { workspace: "home" } });
    expect(screen.getByText("Question sent, waiting for ARP")).toBeTruthy();
    answer({ question: "zzqx which runs failed" });
    await waitFor(() => expect(panel()!.querySelectorAll("div.ask-card")).toHaveLength(1));
    expect(screen.getByText("zzqx which runs failed")).toBeTruthy();
    expect(composer().value).toBe("");
    fireEvent.change(composer(), { target: { value: "second" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(posts).toHaveLength(2));
    expect(posts[1]).toMatchObject({ question: "second", thread_id: "TH1" });
  });

  it("shows the agent mark on the Ask tab's first line and before each answer; it works while a question is out (AC-72)", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    await openPanel();
    const size = (m: Element) => [m.getAttribute("width"), m.getAttribute("height")];
    const lineMark = () => panel()!.querySelector(".ask-tab-line > svg.agent-mark")!;
    expect(size(lineMark())).toEqual(["24", "24"]);
    expect(lineMark().classList.contains("work")).toBe(false);
    expect(panel()!.querySelector(".ask-tab-line")!.textContent).toBe(" Agent ARP");
    fireEvent.change(composer(), { target: { value: "zzqx which runs failed" } });
    press("Enter");
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(lineMark().classList.contains("work")).toBe(true);
    answer({ question: "zzqx which runs failed" });
    await waitFor(() => expect(panel()!.querySelectorAll("div.ask-card")).toHaveLength(1));
    expect(lineMark().classList.contains("work")).toBe(false);
    const answerer = panel()!.querySelector(".ask-answerer")!;
    expect(answerer.textContent).toBe(" ARP");
    expect(size(answerer.querySelector("svg.agent-mark")!)).toEqual(["16", "16"]);
    expect(answerer.nextElementSibling).toBe(panel()!.querySelector("div.ask-card"));
  });

  it("Shift+Enter adds a line instead of sending", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    await openPanel();
    fireEvent.change(composer(), { target: { value: "a" } });
    press("Enter", { shiftKey: true });
    expect(posts).toHaveLength(0);
  });

  it("an empty chat offers two suggestions, and pressing one asks it", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    await openPanel();
    expect(panel()!.textContent).toContain("Asks about Everything you can see. Answers cite their source; nothing changes without your approval.");
    expect(within(panel()!).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Which runs failed?", "Which items wait longest?"]);
    fireEvent.click(screen.getByRole("button", { name: "Which runs failed?" }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].question).toBe("Which runs failed?");
  });

  it("a failed ask shows the error under the question and keeps the composer enabled", async () => {
    stub({ fail: true });
    mount();
    await screen.findByRole("heading", { level: 1 });
    await openPanel();
    fireEvent.change(composer(), { target: { value: "x" } });
    press("Enter");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Model busy");
    expect(composer().disabled).toBe(false);
  });

  it("a viewer sees the composer disabled and the reason", async () => {
    stub({ role: "viewer" });
    mount();
    await screen.findByRole("heading", { level: 1 });
    press("/");
    expect(panel()!.textContent).toContain("Your role can read answers but not ask questions.");
    expect(composer().disabled).toBe(true);
  });
});

describe("page context and Use this page (AC-48, AC-50)", () => {
  it("a run page sends the run and shows its kind", async () => {
    mount("/argus/monitor/R1");
    await waitFor(() => expect(document.title).toContain("Argus View"));
    await openPanel();
    expect(document.querySelector(".ask-context")!.textContent).toBe("Argus View Run Use this page");
    fireEvent.change(composer(), { target: { value: "q" } });
    press("Enter");
    await waitFor(() => expect(posts[0]).toEqual({ question: "q", context: { workspace: "argus", run_id: "R1" } }));
  });

  it("an empty chat follows the page; a chat with a question keeps its page until Use this page (AC-12b, AC-12c)", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: "go to /rdLab" }));
    fireEvent.click(await screen.findByRole("tab", { name: "Ask" })); // Theme Lab's inspector tabs come first
    await waitFor(() => expect(document.querySelector(".ask-context")!.textContent).toBe("Theme Lab Workspace Use this page"));
    fireEvent.click(screen.getByRole("button", { name: "go to /home" }));
    await waitFor(() => expect(document.querySelector(".ask-context b")!.textContent).toBe("Everything you can see"));
    fireEvent.change(composer(), { target: { value: "q" } });
    press("Enter");
    await waitFor(() => expect(posts[0].context).toEqual({ workspace: "home" }));
    answer();
    await waitFor(() => expect(panel()!.querySelectorAll("div.ask-card")).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: "go to /rdLab" }));
    await waitFor(() => expect(document.title).toContain("Theme Lab"));
    fireEvent.click(await screen.findByRole("tab", { name: "Ask" }));
    expect(document.querySelector(".ask-context b")!.textContent).toBe("Everything you can see");
    fireEvent.click(screen.getByRole("button", { name: "Use this page" }));
    expect(document.querySelector(".ask-context")!.textContent).toBe("Theme Lab Workspace Use this page");
    hold = null;
    fireEvent.change(composer(), { target: { value: "q2" } });
    press("Enter");
    await waitFor(() => expect(posts[1].context).toEqual({ workspace: "rd_lab" }));
  });

  it("the panel asks about the workspace of the page it is opened on (AC-55; the header holds only the title, so no Ask button there)", async () => {
    mount("/rdLab");
    await openPanel();
    expect(screen.queryByRole("button", { name: "Ask about Theme Lab" })).toBeNull();
    expect(document.querySelector("#wsp-ask, aside.ask-panel")).toBeNull();
    fireEvent.change(composer(), { target: { value: "q" } });
    press("Enter");
    await waitFor(() => expect(posts[0].context).toEqual({ workspace: "rd_lab" }));
  });
});

describe("Chats (AC-51, AC-51b, AC-51c, AC-52)", () => {
  it("lists the person's chats, loads one into This chat and continues its thread", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    await openPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Chats 2" }));
    const rows = within(panel()!).getAllByRole("listitem").map((li) => li.textContent);
    expect(rows[0]).toContain("A");
    expect(rows[0]).toContain("Argus View");
    expect(rows[0]).toContain("3 questions");
    expect(rows[1]).toContain("Home");
    expect(rows[1]).toContain("1 question");
    fireEvent.click(within(panel()!).getAllByRole("button").find((b) => b.textContent!.includes("Argus View"))!);
    await waitFor(() => expect(screen.getByRole("button", { name: "This chat" }).getAttribute("aria-pressed")).toBe("true"));
    await waitFor(() => expect(panel()!.querySelectorAll("div.ask-card")).toHaveLength(3));
    fireEvent.change(composer(), { target: { value: "q" } });
    press("Enter");
    await waitFor(() => expect(posts[0]).toMatchObject({ question: "q", thread_id: "A" }));
  });

  it("New chat about this page empties the chat: the suggestions return and the next ask has no thread", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    await openPanel();
    fireEvent.change(composer(), { target: { value: "one" } });
    press("Enter");
    await waitFor(() => expect(hold).not.toBeNull());
    answer();
    await waitFor(() => expect(panel()!.querySelectorAll("div.ask-card")).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: /^Chats/ }));
    fireEvent.click(screen.getByRole("button", { name: "New chat about this page" }));
    expect(within(panel()!).getAllByRole("listitem")).toHaveLength(2);
    hold = null;
    fireEvent.change(composer(), { target: { value: "q" } });
    press("Enter");
    await waitFor(() => expect(posts).toHaveLength(2));
    expect(posts[1]).not.toHaveProperty("thread_id");
  });
});

describe("the palette's ask (AC-56, AC-56b)", () => {
  async function paletteAsk(question: string) {
    fireEvent.keyDown(document.body, { key: "k", ctrlKey: true });
    fireEvent.change(await screen.findByRole("combobox", { name: "Search or ask" }), { target: { value: question } });
    fireEvent.click(await screen.findByText(`Ask ARP: “${question}”`));
  }
  it("opens the panel and sends the question as the first of a new chat, then continues the open thread", async () => {
    mount();
    await screen.findByRole("heading", { level: 1 });
    await paletteAsk("zzqx palette ask");
    expect(panel()).toBeTruthy();
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toEqual({ question: "zzqx palette ask", context: { workspace: "home" } });
    expect(window.location.hash).not.toContain("agent");
    answer();
    await waitFor(() => expect(panel()!.querySelectorAll("div.ask-card")).toHaveLength(1));
    hold = null;
    await paletteAsk("zzqx again");
    await waitFor(() => expect(posts).toHaveLength(2));
    expect(posts[1]).toMatchObject({ question: "zzqx again", thread_id: "TH1" });
  });
});
