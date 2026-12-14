// The context panel's frame (spec context-panel, slice 1): from 1600 px a column of the page that remembers its width and open state,
// the keys, the sidebar collapse, the tabs a page's selection adds, and the entry point of the `Ask about …` buttons.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { api } from "../src/api/client";
import { ContextPanel } from "../src/components/ContextPanel";
import { PanelSelectionContext, useContextPanel, useContextSelection, type PanelSelection } from "../src/lib/contextPanel";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { useAskChat } from "../src/lib/useAskChat";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const WIDE = "(min-width: 1280px)";
const DOCKED = "(min-width: 1600px)";

/** A window of `width` px: the media queries the shell asks answer by it. */
function viewport(width: number) {
  const matches = (q: string) => (q === DOCKED ? width >= 1600 : q === WIDE ? width >= 1280 : q === "(min-width: 641px) and (max-width: 1279px)" ? width >= 641 && width < 1280 : false);
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: matches(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }));
}
const mount = (path = "/history") => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[path]}><AppEntry /></MemoryRouter></QueryClientProvider>);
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

describe("from 1600 px (AC-1, AC-2, AC-3, AC-6, AC-7, AC-7b)", () => {
  beforeEach(() => viewport(1700));

  it("is a column of the page, 440 px wide, open by default, with only the Ask tab and the page title", async () => {
    mount();
    expect(panel()).toBeTruthy();
    expect(shell().classList.contains("app-shell-ctx")).toBe(true);
    expect((shell() as HTMLElement).style.getPropertyValue("--ctx-w")).toBe("440px");
    expect(within(panel()!).getAllByRole("tab").map((t) => t.textContent)).toEqual(["Ask"]);
    expect(within(panel()!).getByRole("heading", { level: 2 }).textContent).toBe("Run History");
  });

  it("closes with Close panel, remembers it, and the status line's Open panel brings it back", async () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Close panel" }));
    expect(panel()).toBeNull();
    expect(stored()).toEqual({ width: 440, open: false });
    fireEvent.click(screen.getByRole("button", { name: "Open panel" }));
    expect(panel()).toBeTruthy();
    expect(stored()).toEqual({ width: 440, open: true });
    expect(screen.queryByRole("button", { name: "Open panel" })).toBeNull();
  });

  it("keeps keyboard focus in reach: on Open panel after closing, on the selected tab after opening", async () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Close panel" }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Open panel" })));
    fireEvent.click(screen.getByRole("button", { name: "Open panel" }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("tab", { name: "Ask" })));
  });

  it("starts closed when the stored state says so, and Escape does not close it", async () => {
    localStorage.setItem("arp.ctxPanel", JSON.stringify({ width: 440, open: false }));
    mount("/home");
    expect(panel()).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Open panel" }));
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(panel()).toBeTruthy();
  });

  it("Ctrl+Alt+B closes and opens it", async () => {
    mount();
    fireEvent.keyDown(document.body, { key: "b", code: "KeyB", ctrlKey: true, altKey: true });
    expect(panel()).toBeNull();
    fireEvent.keyDown(document.body, { key: "b", code: "KeyB", ctrlKey: true, altKey: true });
    expect(panel()).toBeTruthy();
  });

  it("the grip is a separator that ArrowLeft widens and ArrowRight narrows by 16 px, within 320 to 720, and the width is remembered", async () => {
    mount();
    const grip = screen.getByRole("separator", { name: "Resize panel" });
    expect(grip.getAttribute("aria-valuenow")).toBe("440");
    fireEvent.keyDown(grip, { key: "ArrowLeft" });
    fireEvent.keyDown(grip, { key: "ArrowLeft" });
    fireEvent.keyDown(grip, { key: "ArrowRight" });
    expect(grip.getAttribute("aria-valuenow")).toBe("456");
    expect(stored()).toEqual({ width: 456, open: true });
    for (let i = 0; i < 40; i++) fireEvent.keyDown(grip, { key: "ArrowLeft" });
    expect(grip.getAttribute("aria-valuenow")).toBe("720");
    for (let i = 0; i < 40; i++) fireEvent.keyDown(grip, { key: "ArrowRight" });
    expect(grip.getAttribute("aria-valuenow")).toBe("320");
  });

  it("opens with the stored width, and an unreadable store falls back to 440 px open", async () => {
    localStorage.setItem("arp.ctxPanel", JSON.stringify({ width: 9000, open: true }));
    mount();
    expect(screen.getByRole("separator", { name: "Resize panel" }).getAttribute("aria-valuenow")).toBe("720");
    cleanup();
    localStorage.setItem("arp.ctxPanel", "{not json");
    mount();
    expect(screen.getByRole("separator", { name: "Resize panel" }).getAttribute("aria-valuenow")).toBe("440");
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

describe("the sidebar collapse (AC-8, AC-9, AC-9b)", () => {
  it("Ctrl+B and the button switch the sidebar to icons, kept as arp.nav, from 1280 px", () => {
    viewport(1440);
    mount();
    expect(shell().classList.contains("app-shell-nav-icons")).toBe(false);
    fireEvent.keyDown(document.body, { key: "b", code: "KeyB", ctrlKey: true });
    expect(shell().classList.contains("app-shell-nav-icons")).toBe(true);
    expect(localStorage.getItem("arp.nav")).toBe("icons");
    fireEvent.click(screen.getByRole("button", { name: "Expand sidebar" }));
    expect(shell().classList.contains("app-shell-nav-icons")).toBe(false);
    expect(localStorage.getItem("arp.nav")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(localStorage.getItem("arp.nav")).toBe("icons");
  });

  it("is already icon-only from 641 to 1279 px, with no button and no key", () => {
    viewport(1024);
    mount();
    expect(shell().classList.contains("app-shell-nav-icons")).toBe(true);
    expect(screen.queryByRole("button", { name: /sidebar/ })).toBeNull();
    fireEvent.keyDown(document.body, { key: "b", code: "KeyB", ctrlKey: true });
    expect(localStorage.getItem("arp.nav")).toBeNull();
    expect(shell().classList.contains("app-shell-nav-icons")).toBe(true);
  });

  it("a phone keeps its drawer: no icon class, no button", () => {
    viewport(390);
    localStorage.setItem("arp.nav", "icons");
    mount();
    expect(shell().classList.contains("app-shell-nav-icons")).toBe(false);
    expect(screen.queryByRole("button", { name: /sidebar/ })).toBeNull();
  });
});

describe.each([1440, 1024])("below 1600 px, at %i px (AC-13)", (width) => {
  it("starts closed whatever is stored, lies over the page after /, closes on Escape and never writes open", () => {
    viewport(width);
    localStorage.setItem("arp.ctxPanel", JSON.stringify({ width: 440, open: true }));
    mount();
    expect(panel()).toBeNull();
    fireEvent.keyDown(document.body, { key: "/" });
    expect(panel()).toBeTruthy();
    expect(shell().classList.contains("app-shell-ctx")).toBe(false);
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(panel()).toBeNull();
    expect(stored()).toEqual({ width: 440, open: true });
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
    render(<Harness selection={SELECTION} />);
    expect(within(panel()!).getByRole("heading", { level: 2 }).textContent).toBe("Acme · Scope 1");
    expect(panel()!.textContent).toContain("12.5 Mt");
    expect(tabs()).toEqual(["Source", "Trace", "Ask"]);
    expect(screen.getByRole("tab", { name: "Source" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByText("the page")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Trace" }));
    expect(screen.getByText("the calls")).toBeTruthy();
  });

  it("keeps the chosen tab for a new selection that has it, else the first tab, and falls back to the page title and Ask alone", () => {
    viewport(1700);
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

