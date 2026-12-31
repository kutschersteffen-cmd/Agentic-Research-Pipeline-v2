import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation, useNavigate } from "react-router-dom";
import Root, { AppEntry } from "../src/App";
import { api } from "../src/api/client";
import { ErrorBoundary } from "../src/components/ErrorBoundary";
import { setLeaveGuard } from "../src/lib/leaveGuard";
import { createQueryClient, queryKeys } from "../src/lib/queryClient";

const slowPage = vi.hoisted(() => ({ code: Promise.resolve() })); // what the code of the Drivers screen waits for
vi.mock("../src/pages/Drivers", async () => {
  await slowPage.code;
  return { Drivers: () => <p>The slow page</p> };
});

function requestUrl(input: RequestInfo | URL): string {
  return typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
}

function renderEntry(initialEntries: string[], extra?: React.ReactNode) {
  const client = createQueryClient();
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={initialEntries}>
        <AppEntry />
        {extra}
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

// Stub WebGL / canvas / dialog / matchMedia / scrollTo for jsdom.
beforeEach(() => {
  if (!HTMLDialogElement.prototype.showModal) {
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute("open", "");
    };
  }
  if (!HTMLDialogElement.prototype.close) {
    HTMLDialogElement.prototype.close = function () {
      this.removeAttribute("open");
    };
  }
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const url = requestUrl(input);
      if (url.includes("/api/me")) {
        return new Response(JSON.stringify({ id: "u1", name: "Analyst", role: "analyst" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/waiting")) {
        return new Response(JSON.stringify({ total: 0, by_type: {} }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/stewardship/drafts")) {
        return new Response(JSON.stringify({ drafts: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/theme-graph")) {
        return new Response(JSON.stringify({ detail: "no graph" }), { status: 404, headers: { "Content-Type": "application/json" } });
      }
      if (/\/api\/(agent\/|plans|refine\/threads)/.test(url)) {
        return new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/runs")) {
        return new Response(JSON.stringify({ runs: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/agent/plans") || url.includes("/api/agent/ask") || url.includes("/api/agent/explorations") || url.includes("/api/agent/refine")) {
        return new Response(JSON.stringify({ plans: [], threads: [], explorations: [], items: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } });
    }),
  );
});

afterEach(() => {
  setLeaveGuard(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

function NavButton({ to, label }: { to: string; label: string }) {
  const nav = useNavigate();
  return <button className="nav" onClick={() => nav(to)}>{label}</button>;
}
function Address() {
  const l = useLocation();
  return <output aria-label="address">{l.pathname + l.search}</output>;
}

describe("App routing with HashRouter / MemoryRouter", () => {
  it("renders Landing on / and /welcome", () => {
    const { unmount } = renderEntry(["/"]);
    expect(document.querySelector(".app-shell-start")).toBeNull();
    unmount();

    renderEntry(["/welcome"]);
    expect(document.querySelector(".app-shell-start")).toBeNull();
  });

  it("a phone shows the workspace pane even when it was hidden on a wide screen (S8-01)", async () => {
    localStorage.setItem("arp.leftHidden", "1");
    vi.stubGlobal("matchMedia", vi.fn().mockImplementation((query: string) => ({
      matches: query === "(max-width: 759px)", media: query, addEventListener: vi.fn(), removeEventListener: vi.fn(),
      addListener: vi.fn(), removeListener: vi.fn(), dispatchEvent: vi.fn(),
    })));
    try {
      renderEntry(["/companies"]);
      await waitFor(() => expect(document.querySelector(".wb-list-wrap")).not.toBeNull());
      expect(document.querySelector(".app-shell")?.getAttribute("data-phone")).toBe("list");
      // The pane is the screen: it is the main landmark with the screen's heading, and the skip link leads to it.
      const pane = document.querySelector<HTMLElement>(".wb-list-wrap")!;
      expect(pane.getAttribute("role")).toBe("main");
      expect(pane.querySelector("h1")?.textContent).toBe("Companies");
      fireEvent.click(document.querySelector(".skip-link")!);
      expect(document.activeElement).toBe(pane);
    } finally {
      localStorage.removeItem("arp.leftHidden");
    }
  });

  it("renders the app shell and Home page on /home, and Page not found on an unknown route (nine-medium-ux-findings AC-53, AC-92)", async () => {
    renderEntry(["/home"]);
    expect(screen.getByText("Skip to content")).toBeTruthy();
    await waitFor(() => expect(document.title).toContain("Home"));
    cleanup();

    renderEntry(["/does-not-exist"]);
    await waitFor(() => expect(document.title).toBe("Page not found · ARP"));
    expect(screen.getByRole("heading", { name: "Page not found", level: 1 })).toBeTruthy();
    expect(screen.getByText("This page does not exist. The link may be old or mistyped.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open Home" }).getAttribute("href")).toBe("#/home");
  });

  it("the company routes: the list, one company's page, and its old facts address, which opens the ledger (company-page AC-1, AC-2)", async () => {
    // Spec company-page: `#/companies/<ref>/facts` is the ledger, and `#/companies/<ref>` opens the overview.
    const fetchBefore = fetch;
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      if (requestUrl(input).endsWith("/involvement")) return new Response("{}", { status: 404 });
      if (requestUrl(input).endsWith("/gaps")) return new Response(JSON.stringify({ gaps: [] }), { status: 200, headers: { "Content-Type": "application/json" } }); // the answer has this shape; `[]` broke the ledger whenever it came before the assertions
      if (!requestUrl(input).includes("/ledger")) return fetchBefore(input, init);
      const head = { id: "c-1", name: "Acme Holdings", ticker: null, sector: null, country: null, identifiers: [], parent: null, latest_filing: null, revenue: null, capex: null, rnd: null, capex_pct: null, rnd_pct: null };
      const content = { risks: [], risk_count: 0, concentration: { top_segment: null } };
      return new Response(JSON.stringify({ head, tab: "profile", content }), { status: 200, headers: { "Content-Type": "application/json" } });
    });
    renderEntry(["/companies"]);
    expect(await screen.findByRole("heading", { name: "Companies", level: 1 })).toBeTruthy();
    cleanup();

    renderEntry(["/companies/c-1/facts"]);
    expect(await screen.findByRole("searchbox", { name: "Search the ledger" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Ledger" }).getAttribute("aria-selected")).toBe("true");
    cleanup();

    renderEntry(["/companies/c-1"]);
    expect(await screen.findByRole("heading", { name: "Acme Holdings", level: 1 })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Overview" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.queryByRole("navigation", { name: "Breadcrumb" })).toBeNull();
  });

  it("redirects retired routes and legacy aliases to their target screens", async () => {
    renderEntry(["/extraction"]);
    await waitFor(() => expect(document.title).toContain("Argus View"));
    cleanup();

    renderEntry(["/themeMachine"]);
    await waitFor(() => expect(document.title).toContain("Theme Lab"));
    cleanup();

    renderEntry(["/processes/extract"]);
    await waitFor(() => expect(document.title).toContain("Argus View"));
  });

  it("blocks navigation when canLeave() returns false without scrolling to top", async () => {
    const guard = vi.fn(() => false);
    setLeaveGuard(guard);
    renderEntry(["/home"], <NavButton to="/rdLab" label="Go RD" />);
    await waitFor(() => expect(document.title).toContain("Home"));
    fireEvent.click(screen.getByText("Go RD"));
    await waitFor(() => expect(guard).toHaveBeenCalledTimes(1));
    expect(document.title).toContain("Home");
    expect(window.scrollTo).not.toHaveBeenCalled();
  });

  it("asks before a move inside the query too, and keeps the open screen mounted until the person agrees", async () => {
    const guard = vi.fn(() => false);
    renderEntry(["/proxybeacon/policy?view=backtest"], <><NavButton to="/proxybeacon/policy" label="All" /><NavButton to="/home" label="Home" /><Address /></>);
    const open = await screen.findByRole("alert"); // the failed read: the page no longer changes by itself
    setLeaveGuard(guard);
    for (const label of ["All", "Home"]) {
      fireEvent.click(screen.getByText(label, { selector: "button.nav" }));
      expect(screen.getByLabelText("address").textContent).toBe("/proxybeacon/policy?view=backtest");
      expect(open.isConnected).toBe(true);
    }
    expect(guard).toHaveBeenCalledTimes(2);
    guard.mockReturnValue(true);
    fireEvent.click(screen.getByText("All", { selector: "button.nav" }));
    expect(screen.getByLabelText("address").textContent).toBe("/proxybeacon/policy");
  });

  it("asks before a move inside the query when the form says the new query would reset it", async () => {
    const guard = vi.fn(() => false);
    renderEntry(["/transition/workbench/new?theme=t1"], <><NavButton to="/transition/workbench/new" label="Plain" /><Address /></>);
    await waitFor(() => expect(document.title).toContain("Schema Workbench"));
    setLeaveGuard(guard, { query: true });
    fireEvent.click(screen.getByText("Plain", { selector: "button.nav" }));
    await waitFor(() => expect(guard).toHaveBeenCalledTimes(1));
    expect(screen.getByLabelText("address").textContent).toBe("/transition/workbench/new?theme=t1");
  });

  it("leaves a move inside the query of another screen to that screen", async () => {
    const guard = vi.fn(() => false);
    renderEntry(["/transition/workbench/new"], <><NavButton to="/transition/workbench/new?draft=d1" label="Draft" /><Address /></>);
    await waitFor(() => expect(document.title).toContain("Schema Workbench"));
    setLeaveGuard(guard);
    fireEvent.click(screen.getByText("Draft", { selector: "button.nav" }));
    await waitFor(() => expect(screen.getByLabelText("address").textContent).toBe("/transition/workbench/new?draft=d1"));
    expect(guard).not.toHaveBeenCalled();
  });

  it("keeps the open screen on its address until the next one is there, and says so when that takes long", async () => {
    let arrive!: () => void;
    slowPage.code = new Promise<void>((done) => { arrive = done; });
    const answer = globalThis.fetch;
    vi.stubGlobal("fetch", async (input: RequestInfo | URL) => (requestUrl(input).includes("/api/data-hub") ? new Response("{}", { status: 404 }) : answer(input)));
    renderEntry(["/library?q=steel"], <><NavButton to="/drivers" label="Go drivers" /><Address /></>);
    const box = await screen.findByRole<HTMLInputElement>("searchbox", undefined, { timeout: 5_000 });
    expect(box.value).toBe("steel");
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      fireEvent.change(box, { target: { value: "copper" } }); // written into the address 300 ms later, when the person has moved on
      await act(async () => { await vi.advanceTimersByTimeAsync(220); });
      fireEvent.click(screen.getByText("Go drivers"));
      await act(async () => { await vi.advanceTimersByTimeAsync(100); });
      expect(box.isConnected).toBe(true);
      expect(box.value).toBe("copper");
      expect(screen.getByLabelText("address").textContent).toBe("/drivers");
      await act(async () => { await vi.advanceTimersByTimeAsync(100); });
      expect(screen.getByText("Loading…")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
    arrive();
    expect(await screen.findByText("The slow page")).toBeTruthy();
  });

  it("puts a refused address back with its query", async () => {
    const At = () => { const { pathname, search } = useLocation(); return <output data-testid="at">{pathname + search}</output>; };
    renderEntry(["/transition/workbench/new?theme=t1"], <><NavButton to="/home" label="Go home" /><At /></>);
    await waitFor(() => expect(document.title).toContain("Schema Workbench"));
    const guard = vi.fn(() => false);
    setLeaveGuard(guard);
    fireEvent.click(screen.getByText("Go home"));
    await waitFor(() => expect(guard).toHaveBeenCalledTimes(1));
    expect(screen.getByTestId("at").textContent).toBe("/transition/workbench/new?theme=t1");
  });

  it("keeps the page a refused Back would have gone to in the history", async () => {
    let at = 0; // the browser knows the place of each entry (Navigation API), the memory router does not
    vi.stubGlobal("navigation", { get currentEntry() { return { index: at }; } });
    function Steps() { const nav = useNavigate(); return <button className="nav" onClick={() => { at -= 1; nav(-1); }}>Browser back</button>; }
    function Forward() { const nav = useNavigate(); return <button className="nav" onClick={() => { at += 1; nav("/rdLab"); }}>Go RD</button>; }
    renderEntry(["/home"], <><Forward /><Steps /><Address /></>);
    await waitFor(() => expect(document.title).toContain("Home"));
    fireEvent.click(screen.getByText("Go RD"));
    await waitFor(() => expect(screen.getByLabelText("address").textContent).toBe("/rdLab"));
    const guard = vi.fn(() => false);
    setLeaveGuard(guard);
    fireEvent.click(screen.getByText("Browser back"));
    await waitFor(() => expect(guard).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByLabelText("address").textContent).toBe("/rdLab"));
    at = 1; // the router stepped forward again: the entry behind is still there
    guard.mockReturnValue(true); // the person agrees on the next Back
    fireEvent.click(screen.getByText("Browser back"));
    await waitFor(() => expect(screen.getByLabelText("address").textContent).toBe("/home"));
  });

  it("puts a refused address back by replacing it when it took the place of the shown one", async () => {
    vi.stubGlobal("navigation", { currentEntry: { index: 3 } }); // `location.replace` arrives as a pop that changes the address, not the place
    function Moves() { const nav = useNavigate(); return <><button className="nav" onClick={() => nav("/rdLab")}>Go RD</button><button className="nav" onClick={() => nav(-1)}>Pop to the old address</button></>; }
    renderEntry(["/home"], <><Moves /><Address /></>);
    await waitFor(() => expect(document.title).toContain("Home"));
    fireEvent.click(screen.getByText("Go RD"));
    await waitFor(() => expect(screen.getByLabelText("address").textContent).toBe("/rdLab"));
    const guard = vi.fn(() => false);
    setLeaveGuard(guard);
    fireEvent.click(screen.getByText("Pop to the old address"));
    await waitFor(() => expect(guard).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByLabelText("address").textContent).toBe("/rdLab")); // stepping by 0 would reload the page and leave the old address
  });

  it("opens command palette on Ctrl+K and navigates to Agent on Ctrl+J when allowed", async () => {
    await import("../src/pages/Agent"); // its first load takes longer than waitFor waits on a busy CI runner
    renderEntry(["/home"]);
    await waitFor(() => expect(document.title).toContain("Home"));
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(screen.getByRole("dialog")).toBeTruthy();

    fireEvent.keyDown(window, { key: "j", ctrlKey: true });
    await waitFor(() => expect(document.title).toBe("New chat · ARP"));
  });

  it("mounts default Root with HashRouter cleanly", async () => {
    window.location.hash = "#/home";
    render(<Root />);
    await waitFor(() => expect(document.title).toContain("Home"));
  });

  it("clears ErrorBoundary error when resetKey changes", () => {
    const errSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    function Boom({ fail }: { fail: boolean }) {
      if (fail) throw new Error("boom");
      return <div>recovered</div>;
    }
    const { rerender } = render(
      <ErrorBoundary resetKey="a">
        <Boom fail={true} />
      </ErrorBoundary>,
    );
    expect(screen.getByText("This screen stopped working")).toBeTruthy();
    rerender(
      <ErrorBoundary resetKey="b">
        <Boom fail={false} />
      </ErrorBoundary>,
    );
    expect(screen.getByText("recovered")).toBeTruthy();
    errSpy.mockRestore();
  });

  it("a route change refreshes the review counts without cancelling a read that is under way (frontend-polling AC-2)", async () => {
    // A page that mounts with these counts already reads them; cancelling that read for a second one doubled the request (#/history, which also moves to #/argus/runs).
    const client = createQueryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/home"]}>
          <AppEntry />
          <NavButton to="/argus/runs" label="Go" />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(document.title).toContain("Home"));
    fireEvent.click(screen.getByText("Go"));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: queryKeys.reviewSummary }, { cancelRefetch: false }));
  });
});
