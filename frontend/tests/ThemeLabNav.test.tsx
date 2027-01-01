import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { HashRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Page } from "../src/pages/theme-builder/address";
import { ThemeLabNav } from "../src/pages/theme-builder/ThemeLabNav";
import type { ThemeState } from "../src/pages/theme-builder/themeApi";

beforeEach(() => { vi.stubGlobal("fetch", async () => Response.json({})); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

type Over = Partial<Omit<ThemeState, "build" | "ratings">> & { build?: string; unclear?: number; ratings?: string };
const theme = ({ build = "idle", unclear = 0, ratings = "draft", ...over }: Over = {}) => ({
  taxonomy_id: "t1", version: 1, status: "draft", boxes: 0, boxes_open: 0, run_id: null, run_status: null, new_filings: 0,
  build: { state: build }, ratings: { state: ratings, unclear }, ...over,
}) as unknown as ThemeState;
const approved = (over: Over = {}) => theme({ status: "approved", boxes: 9, ...over });

const show = (t: ThemeState | null, screenName: Page | "start" = "start") =>
  render(<QueryClientProvider client={new QueryClient()}><HashRouter><ThemeLabNav theme={t} address={{ screen: screenName, theme: null } as never} /></HashRouter></QueryClientProvider>);
/** The rows of the group Theme: `name count [state]`, in brackets while it has no link. */
const rows = () => within(screen.getByRole("group", { name: "Theme" })).getAllByRole("listitem").map((li) => {
  const a = li.querySelector("a");
  return a ? [a.textContent, a.dataset.state].filter(Boolean).join(" · ") : `(${li.textContent})`;
});

describe("Theme Lab's left pane", () => {
  it("without a theme only Theme Machine has a link, beside New", () => {
    show(null);
    expect(rows()).toEqual(["1. Theme Machine", "(2. Companies)", "(3. Search & Results)"]);
    expect(screen.getByRole("link", { name: "New theme graph" }).getAttribute("href")).toBe("#/rdLab/machine");
    expect(screen.getByRole("link", { current: "page" }).textContent).toBe("Overview");
  });

  it("a row with a link and a row without one start at the same edge: both hold the icon slot, empty or not", () => {
    show(null);
    const [linked, off] = ["1. Theme Machine", "2. Companies"].map((name) => screen.getByText(name).closest("li")!);
    expect(linked.querySelector("a > .wb-page-icon")).toBeTruthy();
    expect(off.querySelector(".wb-row-off > .wb-page-icon")).toBeTruthy();
  });

  it("a page out of reach says why, a count says what it counts", () => {
    show(theme({ boxes: 9, boxes_open: 1284 }));
    expect(screen.getByText("2. Companies").closest("li")!.firstElementChild!.getAttribute("title")).toBe("Opens once the work gets here");
    expect(screen.getByRole("link", { name: "1. Theme Machine 1,284" }).getAttribute("aria-description")).toBe("Waiting for you");
  });

  it("an open page keeps its link, also when the theme has not reached it", () => {
    show(null, "search");
    expect(rows()).toContain("3. Search & Results");
  });

  it.each<[string, ThemeState, string[]]>([
    ["a graph is being built", theme({ boxes: 2, build: "running" }), ["1. Theme Machine · running", "(2. Companies)", "(3. Search & Results)"]],
    ["the build failed", theme({ build: "failed" }), ["1. Theme Machine · waiting", "(2. Companies)", "(3. Search & Results)"]],
    ["boxes are to be checked", theme({ boxes: 9, boxes_open: 3 }), ["1. Theme Machine 3 · waiting", "(2. Companies)", "(3. Search & Results)"]],
    ["the theme is to be approved", theme({ boxes: 9 }), ["1. Theme Machine · waiting", "(2. Companies)", "(3. Search & Results)"]],
    ["the theme is approved", approved(), ["1. Theme Machine", "2. Companies", "3. Search & Results"]],
    ["the schema waits for its approval", approved({ next_step: "machine" }), ["1. Theme Machine · waiting", "2. Companies", "3. Search & Results"]],
    ["the companies are to be chosen", approved({ next_step: "companies" }), ["1. Theme Machine", "2. Companies · waiting", "3. Search & Results"]],
    ["a run goes", approved({ run_id: "r1", run_status: "running", unclear: 2 }), ["1. Theme Machine", "2. Companies", "3. Search & Results · running"]],
    ["a run failed", approved({ run_id: "r1", run_status: "failed" }), ["1. Theme Machine", "2. Companies", "3. Search & Results · waiting"]],
    ["assignments are unclear", approved({ run_id: "r1", run_status: "completed", unclear: 2 }), ["1. Theme Machine", "2. Companies", "3. Search & Results 2 · waiting"]],
    ["a new filing came", approved({ run_id: "r1", run_status: "completed", new_filings: 1, ratings: "approved" }), ["1. Theme Machine", "2. Companies", "3. Search & Results · waiting"]],
    ["ratings are to be approved", approved({ run_id: "r1", run_status: "completed" }), ["1. Theme Machine", "2. Companies", "3. Search & Results · waiting"]],
    ["all is done", approved({ run_id: "r1", run_status: "completed", ratings: "approved" }), ["1. Theme Machine", "2. Companies", "3. Search & Results"]],
  ])("shows how far a theme is: %s", (_, t, expected) => {
    show(t);
    expect(rows()).toEqual(expected);
  });
});
