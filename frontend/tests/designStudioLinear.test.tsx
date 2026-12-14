// Design Studio in the new design, slice 1 (spec design-studio-linear): the tab title follows the screen's h1 (AC-10, AC-11, AC-12),
// and the three kinds of element that keep a frame carry `data-box` (AC-5, AC-6, AC-6b, AC-7, AC-8). The frames themselves are CSS
// (screenLinear.css); the holdout rows read their computed style in the real browser.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { ScreenHead } from "../src/components/ScreenHead";
import { ScreenTitleContext } from "../src/lib/screenTitle";
import { createQueryClient } from "../src/lib/queryClient";
import { PortfolioPaneContext, type PaneState } from "../src/context/paneContext";
import { AskThePortfolio } from "../src/pages/portfolio-monitoring/AskThePortfolio";
import { RatifyStep } from "../src/pages/transition/frameworks/RatifyStep";
import { ResearchPane } from "../src/pages/transition/ResearchPane";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("screen title", () => {
  it("a Design Studio head reports its h1 and takes the report back when it goes (AC-10)", () => {
    const report = vi.fn();
    const { unmount } = render(<ScreenTitleContext.Provider value={report}><ScreenHead reportTitle crumbs={[["Rules"]]} title="Rules" /></ScreenTitleContext.Provider>);
    expect(report).toHaveBeenLastCalledWith("Rules");
    unmount();
    expect(report).toHaveBeenLastCalledWith(null);
  });

  it("a head of any other screen reports nothing (AC-12)", () => {
    const report = vi.fn();
    render(<ScreenTitleContext.Provider value={report}><ScreenHead crumbs={[["Definitions"]]} title="Definitions" /></ScreenTitleContext.Provider>);
    expect(report).not.toHaveBeenCalled();
  });

  it("the browser tab reads the screen's h1, and goes back to the route's name on another screen (AC-10, AC-12)", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({})));
    const view = (path: string) => (
      <QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[path]}><AppEntry /></MemoryRouter></QueryClientProvider>
    );
    const { unmount } = render(view("/transition/nope"));
    await waitFor(() => expect(document.title).toBe("Not found · ARP"));
    unmount();
    render(view("/argus"));
    await waitFor(() => expect(document.title).toBe("Argus View · ARP"));
  });
});

describe("the frames that stay", () => {
  const me = { user_id: "approver1", role: "approver" } as never;
  const fields = { name: "Climate", scoring: { rules: [] } } as never;

  it("Ratify and publish is the decision box (AC-5)", () => {
    render(<RatifyStep fields={fields} version={null} me={me} schemaName="s" busy={false} error={null} act={() => undefined} />);
    expect(screen.getByLabelText("Ratify and publish").getAttribute("data-box")).toBe("decision");
  });

  it("the research pane is the agent box from the press of Draft until the answer, and not before or after (AC-6, AC-6b)", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ session_id: "s1", approved: [{ source_id: "src1", title: "Grid code", doc_id: null, url: null }] })));
    let answer: (v: { value: Record<string, unknown>; ungrounded: string[]; proposal: unknown }) => void = () => undefined;
    let fail: (e: Error) => void = () => undefined;
    const run = vi.fn(() => new Promise<{ value: Record<string, unknown>; ungrounded: string[]; proposal: unknown }>((res, rej) => { answer = res; fail = rej; }));
    render(<ResearchPane agent={{ label: "Barrier Research Agent", run }} onDraft={() => undefined} onOpen={() => undefined} />);
    const pane = () => document.querySelector("section[aria-labelledby='ti-research']")!;
    const draft = await screen.findByRole("button", { name: "Draft with Barrier Research Agent" });
    await waitFor(() => expect((draft as HTMLButtonElement).disabled).toBe(false));
    expect(pane().hasAttribute("data-box")).toBe(false);
    fireEvent.click(draft);
    await waitFor(() => expect(pane().getAttribute("data-box")).toBe("agent"));
    answer({ value: { rating: "H" }, ungrounded: [], proposal: {} });
    await waitFor(() => expect(pane().hasAttribute("data-box")).toBe(false));

    fireEvent.click(draft);
    await waitFor(() => expect(pane().getAttribute("data-box")).toBe("agent"));
    fail(new Error("Draft failed."));
    await waitFor(() => expect(pane().hasAttribute("data-box")).toBe(false));
    expect(screen.getByRole("alert").textContent).toContain("Draft failed.");
  });

  it("the portfolio question and its Ask button sit in one chat box (AC-8)", () => {
    const pane = { selectionLabel: "All", selectedPortfolioIds: [], effectiveAsOf: "", effectiveDateRange: null } as unknown as PaneState;
    render(<PortfolioPaneContext.Provider value={pane}><AskThePortfolio /></PortfolioPaneContext.Provider>);
    const box = document.querySelector("[data-box]")!;
    expect(box.getAttribute("data-box")).toBe("chat");
    expect(box.contains(screen.getByLabelText("Question"))).toBe(true);
    expect(box.contains(screen.getByRole("button", { name: "Ask" }))).toBe(true);
    expect(box.querySelector("h2, h3")).toBeNull();
    expect(document.querySelectorAll("[data-box]")).toHaveLength(1);
  });
});
