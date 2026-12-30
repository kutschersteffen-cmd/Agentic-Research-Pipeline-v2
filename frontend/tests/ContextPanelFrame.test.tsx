// The context panel's frame (spec context-panel, slice 1): from 1101 px a column of the page that remembers its width and open state,
// the keys, the sidebar collapse, the tabs a page's selection adds, and the entry point of the `Ask about …` buttons.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { api } from "../src/api/client";
import { ContextPanel } from "../src/components/ContextPanel";
import { PanelSelectionContext, useContextPanel, useContextSelection, type PanelSelection } from "../src/lib/contextPanel";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { useAskChat } from "../src/lib/useAskChat";
import { inMore, moreButton } from "./more";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const WIDE = "(min-width: 1280px)";
const DOCKED = "(min-width: 1101px)";

/** A window of `width` px: the media queries the shell asks answer by it. */
function viewport(width: number) {
  const matches = (q: string) => (q === DOCKED ? width >= 1101 : q === WIDE ? width >= 1280 : q === "(min-width: 641px) and (max-width: 1279px)" ? width >= 641 && width < 1280 : false);
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: matches(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }));
}
const mount = (path = "/argus/runs") => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[path]}><AppEntry /></MemoryRouter></QueryClientProvider>);
const panel = () => screen.queryByRole("complementary", { name: "Context" });
const stored = () => JSON.parse(localStorage.getItem("arp.ctxPanel") ?? "null");
const shell = () => document.querySelector("div.app-shell-linear")!;

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (url.pathname === "/api/waiting") return json({ total: 0, review: 0, decisions: 0, ballots: 0 });
    if (url.pathname === "/api/runs") return json({ runs: [] });
    if (url.pathname === "/api/review/items") return json({ items: [] });
    if (url.pathname === "/api/stewardship/drafts") return json({ drafts: [] });
    if (url.pathname === "/api/feeds") return json({ feeds: [] });
    return json({});
  }));
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u1", name: "Alice", role: "analyst" });
  vi.spyOn(api, "listTurnThreads").mockResolvedValue([]);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("from 1101 px (AC-1, AC-2, AC-3, AC-6, AC-7, AC-7b)", () => {
  beforeEach(() => viewport(1700));

  it("starts closed by default and opens as a 340 px docked column with Ask tab and page title", async () => {
    mount("/stewardiq"); // Argus panels have no Ask tab until asked for (Steffen 2026-12-15)
    expect(panel()).toBeNull();
    expect(shell().classList.contains("app-shell-ctx")).toBe(false);
    fireEvent.click(inMore("Panel"));
    expect(panel()).toBeTruthy();
    expect(shell().classList.contains("app-shell-ctx")).toBe(true);
    expect((shell() as HTMLElement).style.getPropertyValue("--ctx-w")).toBe("340px");
    expect(within(panel()!).getAllByRole("tab").map((t) => t.textContent)).toEqual(["Ask"]);
    expect(within(panel()!).getByRole("heading", { level: 2 }).textContent).toBe("StewardIQ");
  });

  it("opens with Panel under More, closes with Close panel, and remembers state", async () => {
    mount();
    expect(inMore("Panel").getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(inMore("Panel"));
    expect(panel()).toBeTruthy();
    expect(stored()).toEqual({ open: true });
    expect(inMore("Panel").getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Close panel" }));
    expect(panel()).toBeNull();
    expect(stored()).toEqual({ open: false });
    expect(inMore("Panel").getAttribute("aria-pressed")).toBe("false");
  });

  it("keeps keyboard focus in reach: on the rail's More button after closing, and there after opening it again", async () => {
    mount("/stewardiq");
    fireEvent.click(inMore("Panel"));
    fireEvent.click(screen.getByRole("button", { name: "Close panel" }));
    await waitFor(() => expect(document.activeElement).toBe(moreButton()));
    fireEvent.click(inMore("Panel"));
    await waitFor(() => expect(screen.getByRole("tab", { name: "Ask" })).toBeTruthy());
    expect(document.activeElement).toBe(moreButton());
  });

  it("starts closed when the stored state says so, and Escape does not close it", async () => {
    localStorage.setItem("arp.ctxPanel", JSON.stringify({ width: 440, open: false }));
    mount("/home");
    expect(panel()).toBeNull();
    fireEvent.click(inMore("Panel"));
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(panel()).toBeTruthy();
  });

  it("Ctrl+Alt+B opens and closes it", async () => {
    mount();
    expect(panel()).toBeNull();
    fireEvent.keyDown(document.body, { key: "b", code: "KeyB", ctrlKey: true, altKey: true });
    expect(panel()).toBeTruthy();
    fireEvent.keyDown(document.body, { key: "b", code: "KeyB", ctrlKey: true, altKey: true });
    expect(panel()).toBeNull();
  });

  it("the grip is a separator that ArrowLeft widens and ArrowRight narrows by 16 px, within 280 to 560, and the width is remembered per workspace", async () => {
    mount();
    fireEvent.click(inMore("Panel"));
    const grip = screen.getByRole("separator", { name: "Resize panel" });
    expect(grip.getAttribute("aria-valuenow")).toBe("340");
    fireEvent.keyDown(grip, { key: "ArrowLeft" });
    fireEvent.keyDown(grip, { key: "ArrowLeft" });
    fireEvent.keyDown(grip, { key: "ArrowRight" });
    expect(grip.getAttribute("aria-valuenow")).toBe("356");
    expect(localStorage.getItem("arp.pane.argus.right")).toBe("356");
    for (let i = 0; i < 40; i++) fireEvent.keyDown(grip, { key: "ArrowLeft" });
    expect(grip.getAttribute("aria-valuenow")).toBe("560");
    for (let i = 0; i < 40; i++) fireEvent.keyDown(grip, { key: "ArrowRight" });
    expect(grip.getAttribute("aria-valuenow")).toBe("280");
    fireEvent.keyDown(grip, { key: "End" });
    expect(grip.getAttribute("aria-valuenow")).toBe("560");
    fireEvent.keyDown(grip, { key: "Home" });
    expect(grip.getAttribute("aria-valuenow")).toBe("280");
    fireEvent.doubleClick(grip);
    expect(grip.getAttribute("aria-valuenow")).toBe("340");
  });

  it("opens with the stored width, and an unreadable store falls back to 340 px closed", async () => {
    localStorage.setItem("arp.ctxPanel", JSON.stringify({ open: true }));
    localStorage.setItem("arp.pane.argus.right", "9000");
    mount();
    expect(screen.getByRole("separator", { name: "Resize panel" }).getAttribute("aria-valuenow")).toBe("560");
    cleanup();
    localStorage.setItem("arp.ctxPanel", "{not json");
    localStorage.setItem("arp.pane.argus.right", "wide");
    mount();
    expect(panel()).toBeNull();
    fireEvent.click(inMore("Panel"));
    expect(screen.getByRole("separator", { name: "Resize panel" }).getAttribute("aria-valuenow")).toBe("340");
  });

  it("/ opens a closed panel on Ask and writes open: true", async () => {
    localStorage.setItem("arp.ctxPanel", JSON.stringify({ width: 440, open: false }));
    mount("/home");
    fireEvent.keyDown(document.body, { key: "/" });
    expect(panel()).toBeTruthy();
    expect(stored().open).toBe(true);
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Question" })));
  });
});

describe.each([1100, 1024])("below 1101 px, at %i px (AC-13)", (width) => {
  it("starts closed whatever is stored, lies over the page after /, closes on Escape and never writes open", () => {
    viewport(width);
    localStorage.setItem("arp.ctxPanel", JSON.stringify({ open: true }));
    mount();
    expect(panel()).toBeNull();
    fireEvent.keyDown(document.body, { key: "/" });
    expect(panel()).toBeTruthy();
    expect(shell().classList.contains("app-shell-ctx")).toBe(false);
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(panel()).toBeNull();
    expect(stored()).toEqual({ open: true });
  });
});

describe("tabs from a page's selection", () => {
  const SELECTION: PanelSelection = { title: "Acme · Scope 1", detail: "12.5 Mt", tabs: { source: <p>the page</p>, trace: <p>the calls</p> } };
  function Shell({ selection }: { selection: PanelSelection | null }) {
    const state = useContextPanel();
    const chat = useAskChat(true, "#/home", "Home", state.show);
    return (
      <PanelSelectionContext.Provider value={state.setSelection}>
        <Publisher selection={selection} />
        {state.shown && <ContextPanel panel={state} chat={chat} title="Home" />}
      </PanelSelectionContext.Provider>
    );
  }
  const client = createQueryClient();
  const Harness = ({ selection }: { selection: PanelSelection | null }) => <QueryClientProvider client={client}><Shell selection={selection} /></QueryClientProvider>;
  function Publisher({ selection }: { selection: PanelSelection | null }) {
    useContextSelection(selection);
    return null;
  }
  const tabs = () => within(panel()!).getAllByRole("tab").map((t) => t.textContent);

  it("shows the head, one tab per thing it has in the order Source, Checks, Trace, then Ask, and the first one selected", () => {
    viewport(1700);
    localStorage.setItem("arp.ctxPanel", JSON.stringify({ open: true }));
    render(<Harness selection={SELECTION} />);
    expect(within(panel()!).getByRole("heading", { level: 2 }).textContent).toBe("Acme · Scope 1");
    expect(panel()!.textContent).toContain("12.5 Mt");
    expect(tabs()).toEqual(["Source", "Trace", "Ask"]);
    expect(screen.getByRole("tab", { name: "Source" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByText("the page")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Trace" }));
    expect(screen.getByText("the calls")).toBeTruthy();
  });

  it("shows a page's named tabs before the fixed ones and selects the first (research-workbench slice 5)", () => {
    viewport(1700);
    localStorage.setItem("arp.ctxPanel", JSON.stringify({ open: true }));
    render(<Harness selection={{ ...SELECTION, panes: [{ id: "run", label: "Run", content: <p>the run</p> }, { id: "log", label: "Log", content: <p>the log</p> }] }} />);
    expect(tabs()).toEqual(["Run", "Log", "Source", "Trace", "Ask"]);
    expect(screen.getByRole("tab", { name: "Run" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByText("the run")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Log" }));
    expect(screen.getByText("the log")).toBeTruthy();
  });

  it("keeps the chosen tab for a new selection that has it, else the first tab, and falls back to the page title and Ask alone", () => {
    viewport(1700);
    localStorage.setItem("arp.ctxPanel", JSON.stringify({ open: true }));
    const { rerender } = render(<Harness selection={SELECTION} />);
    fireEvent.click(screen.getByRole("tab", { name: "Trace" }));
    rerender(<Harness selection={{ title: "Next", tabs: { source: <p>other page</p>, trace: <p>other calls</p> } }} />);
    expect(screen.getByRole("tab", { name: "Trace" }).getAttribute("aria-selected")).toBe("true");
    rerender(<Harness selection={{ title: "Third", tabs: { source: <p>third page</p> } }} />);
    expect(screen.getByRole("tab", { name: "Source" }).getAttribute("aria-selected")).toBe("true");
    rerender(<Harness selection={null} />);
    expect(tabs()).toEqual(["Ask"]);
    expect(within(panel()!).getByRole("heading", { level: 2 }).textContent).toBe("Home");
  });
});

describe("the entry point of the Ask about … buttons (AC-12d)", () => {
  const wrapper = ({ children }: { children: React.ReactNode }) => <QueryClientProvider client={createQueryClient()}>{children}</QueryClientProvider>;
  const CONTEXT = { workspace: "argus", run_id: "R", company_id: "C1" } as const;

  it("starts a new chat with the context and the text prefilled, and the next ask posts that context", async () => {
    const show = vi.fn();
    const posted = vi.spyOn(api, "postAgentTurn").mockResolvedValue({ turn_id: "t1", thread_id: "T1", question: "q", route: "read", route_reason: "", result: { answer_text: "A" } } as never);
    const { result } = renderHook(() => useAskChat(true, "#/home", "Home", show), { wrapper });
    await result.current.ask("first");
    await waitFor(() => expect(result.current.turns).toHaveLength(1));
    result.current.about(CONTEXT, "About Acme, Scope 1, 2025: ");
    await waitFor(() => expect(result.current.draft).toBe("About Acme, Scope 1, 2025: "));
    expect(result.current.turns).toHaveLength(0);
    expect(show).toHaveBeenLastCalledWith("ask");
    expect(result.current.page.label).toBe("Everything you can see");
    await result.current.ask("About Acme, Scope 1, 2025: and more");
    expect(posted).toHaveBeenLastCalledWith({ question: "About Acme, Scope 1, 2025: and more", context: CONTEXT, thread_id: undefined });
  });
});


describe("what opens the panel and how long it stays (Steffen 2026-12-15: closed until a pick, pushes the page)", () => {
  it("docked, a page's pick opens it for the route only and writes nothing; the person's open is remembered", () => {
    viewport(1440);
    const { result } = renderHook(() => useContextPanel());
    expect(result.current.docked).toBe(true);
    act(() => result.current.showForPage());
    expect(result.current.shown).toBe(true);
    expect(stored()).toBeNull();
    act(() => result.current.closeForRoute());
    expect(result.current.shown).toBe(false);
    act(() => result.current.show());
    act(() => result.current.closeForRoute());
    expect(result.current.shown).toBe(true);
    expect(stored()).toEqual({ open: true });
  });

  it("a page that opens it on load leaves the focus alone; a press that lost its button moves it to the tab", async () => {
    viewport(1440);
    document.body.innerHTML = '<div class="ctx-tabs"><button aria-selected="true">Value</button></div><button id="open">Open</button>';
    const tab = document.querySelector<HTMLElement>('[aria-selected="true"]')!;
    const frame = () => act(() => new Promise<void>((r) => { requestAnimationFrame(() => r()); }));
    const { result } = renderHook(() => useContextPanel());
    act(() => result.current.showForPage());
    await frame();
    expect(document.activeElement).toBe(document.body);
    act(() => result.current.closeForRoute());
    const opener = document.getElementById("open")!;
    opener.focus();
    act(() => { result.current.show(); opener.remove(); });
    await frame();
    expect(document.activeElement).toBe(tab);
    document.body.innerHTML = "";
  });

  it("closing gives the focus to the last pick beside the open panel, not to the first; a pick inside the panel does not count", () => {
    viewport(1440);
    document.body.innerHTML = '<button id="first">1</button><button id="second">2</button><aside class="ctx-panel"><button id="inside">3</button></aside>';
    const { result } = renderHook(() => useContextPanel());
    const pick = (id: string) => { document.getElementById(id)!.focus(); act(() => result.current.showForPage()); };
    pick("first");
    pick("second");
    pick("inside");
    act(() => result.current.hide());
    expect(document.activeElement!.id).toBe("second");
    document.body.innerHTML = "";
  });
});
