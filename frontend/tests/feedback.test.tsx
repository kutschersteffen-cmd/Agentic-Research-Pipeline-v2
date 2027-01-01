// @vitest-environment jsdom
// What the app says by itself: the work in the background, a run that ended, new tasks that wait, and Copy.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { CopyButton } from "../src/components/CopyButton";
import { RunIsland } from "../src/components/workbench/RunIsland";
import { useArrivals } from "../src/lib/useArrivals";
import { runEndText, useRunWatch } from "../src/lib/useRunWatch";
import type { RunManifest } from "../src/types";

const run = (run_id: string, o: Partial<RunManifest> = {}) => {
  const now = new Date().toISOString();
  return { run_id, run_type: "theme", status: "running", created_at: now, updated_at: now, params: { theme_name: "Heat pumps" }, company_count: 40, completed_count: 25, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0, ...o } as RunManifest;
};
afterEach(cleanup);

describe("a run that ends", () => {
  const watch = (hash = "#/home") => renderHook(({ runs }: { runs: RunManifest[] | null }) => useRunWatch(runs, hash), { initialProps: { runs: null as RunManifest[] | null } });

  it("is said once, with its count and the way to it", () => {
    const { result, rerender } = watch();
    rerender({ runs: [run("a")] });
    expect(result.current.news).toBeNull();
    rerender({ runs: [run("a", { status: "completed", completed_count: 40 })] });
    expect(result.current.news).toEqual({ text: "Heat pumps is finished: 40 of 40 companies.", href: "#/theme/a", failed: false });
    expect(result.current.ended.map((r) => r.run_id)).toEqual(["a"]);
    act(() => result.current.onSeen());
    rerender({ runs: [run("a", { status: "completed", completed_count: 40 })] });
    expect(result.current.news).toBeNull();
  });
  it("is marked when it failed", () => {
    const { result, rerender } = watch();
    rerender({ runs: [run("a")] });
    rerender({ runs: [run("a", { status: "failed" })] });
    expect(result.current.news).toMatchObject({ text: "Heat pumps failed after 25 of 40 companies.", failed: true });
  });
  it("is not said for runs that were over before, that a person stopped, or whose page is open", () => {
    const over = watch();
    over.rerender({ runs: [run("a", { status: "completed" })] });
    expect(over.result.current.news).toBeNull();
    const stopped = watch();
    stopped.rerender({ runs: [run("a")] });
    stopped.rerender({ runs: [run("a", { status: "cancelled" })] });
    expect(stopped.result.current.news).toBeNull();
    const open = watch("#/theme/a");
    open.rerender({ runs: [run("a")] });
    open.rerender({ runs: [run("a", { status: "completed" })] });
    expect(open.result.current.news).toBeNull();
  });
  it("is not said on the page of its report or RFP, and leads there from elsewhere", () => {
    const cases = [
      [run("p", { run_type: "presentation", params: { report_id: "rep_1" }, company_count: 0 }), "#/agent?mode=presentation&id=rep_1"],
      [run("q", { run_type: "rfp", params: { project_id: 1 }, company_count: 0 }), "#/agent?mode=rfp&project=1"],
    ] as const;
    for (const [r, page] of cases) {
      for (const [hash, link] of [[page, undefined], [`${page}2`.replace("rep_12", "other"), page]] as const) {
        const { result, rerender } = watch(hash);
        rerender({ runs: [r] });
        rerender({ runs: [{ ...r, status: "completed" }] });
        expect(result.current.news?.href).toBe(link);
      }
    }
  });
  it("is not said for a change to a document, whose run ends well also when the change failed", () => {
    const { result, rerender } = watch();
    rerender({ runs: [run("a", { run_type: "refine" })] });
    expect(result.current.running).toHaveLength(1);
    rerender({ runs: [run("a", { run_type: "refine", status: "completed" })] });
    expect(result.current).toMatchObject({ news: null, running: [], ended: [] });
  });
  it("keeps a failure in view when another run finishes", () => {
    const { result, rerender } = watch();
    rerender({ runs: [run("a"), run("b")] });
    rerender({ runs: [run("a", { status: "failed" }), run("b")] });
    rerender({ runs: [run("a", { status: "failed" }), run("b", { status: "completed" })] });
    expect(result.current.news!.text).toContain("failed");
    act(() => result.current.onSeen());
    expect(result.current.news!.text).toContain("is finished");
    act(() => result.current.onSeen());
    expect(result.current.news).toBeNull();
  });
  it("gives no count for a run without companies", () => {
    expect(runEndText(run("a", { status: "completed", company_count: 0 }))).toBe("Heat pumps is finished");
  });
});

describe("the island", () => {
  const island = (o: Partial<Parameters<typeof RunIsland>[0]> = {}) => render(<RunIsland running={[]} ended={[]} news={null} onSeen={() => undefined} high={false} {...o} />);
  it("shows nothing while nothing runs", () => {
    island();
    expect(screen.queryByRole("button")).toBeNull();
    expect(document.querySelector(".run-island-body")).toBeNull();
  });
  it("names the one run with its count, opens into the list with the workspace, and closes on Escape", () => {
    island({ running: [run("a")], ended: [run("b", { status: "failed" })] });
    const button = screen.getByRole("button", { name: "Heat pumps, background work" });
    expect(button.textContent).toContain("25 of 40 companies");
    fireEvent.click(button);
    expect([...document.querySelectorAll(".run-island-list a")].map((a) => a.getAttribute("href"))).toEqual(["#/theme/a", "#/theme/b"]);
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("63");
    expect(screen.getByText("Theme Lab")).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.getByRole("button", { name: "Heat pumps, background work" }).getAttribute("aria-expanded")).toBe("false");
  });
  it("stays closed when another run starts, also when its list was open as the last one ended", () => {
    const { rerender } = island({ running: [run("a")] });
    fireEvent.click(screen.getByRole("button"));
    expect(document.querySelector(".run-island-list")).toBeTruthy();
    rerender(<RunIsland running={[]} ended={[]} news={null} onSeen={() => undefined} high={false} />);
    rerender(<RunIsland running={[run("b")]} ended={[]} news={null} onSeen={() => undefined} high={false} />);
    expect(document.querySelector(".run-island-list")).toBeNull();
    expect(screen.getByRole("button", { name: /background work/ })).toBeTruthy();
  });
  it("says that a run is over in place of the open list, and goes after a while then too", () => {
    vi.useFakeTimers();
    const seen = vi.fn();
    const { rerender } = island({ running: [run("a")] });
    fireEvent.click(screen.getByRole("button"));
    fireEvent.focus(screen.getByRole("button", { name: "Close" }));
    rerender(<RunIsland running={[]} ended={[]} news={{ text: "Done.", href: "#/theme/a", failed: false }} onSeen={seen} high={false} />);
    act(() => void vi.advanceTimersByTime(6500));
    expect(seen).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });
  it("gives the focus back to its button, and to the page when it is gone", () => {
    const more = { ended: [], onSeen: () => undefined, high: false };
    render(<main id="main" tabIndex={-1} />);
    const { rerender } = island({ running: [run("a")] });
    fireEvent.click(screen.getByRole("button"));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Close" }));
    fireEvent.click(document.activeElement!);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /background work/ }));
    fireEvent.click(document.activeElement!);
    rerender(<RunIsland running={[]} news={{ text: "Done.", href: "#/theme/a", failed: false }} {...more} />);
    expect(document.activeElement?.id).toBe("main");
    act(() => screen.getByRole("button", { name: "Dismiss" }).focus());
    rerender(<RunIsland running={[run("b")]} news={null} {...more} />);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /background work/ }));
  });
  it("says that a run is over and goes after a while; a failed one stays until it is dismissed", () => {
    vi.useFakeTimers();
    const seen = vi.fn();
    const { rerender } = island({ news: { text: "Done.", href: "#/theme/a", failed: false }, onSeen: seen });
    expect(screen.getByRole("status").textContent).toContain("Done.");
    vi.advanceTimersByTime(7000);
    expect(seen).toHaveBeenCalledOnce();
    rerender(<RunIsland running={[]} ended={[]} news={{ text: "Failed.", href: "#/theme/a", failed: true }} onSeen={seen} high={false} />);
    vi.advanceTimersByTime(60_000);
    expect(seen).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(seen).toHaveBeenCalledTimes(2);
    vi.useRealTimers();
  });
});

describe("new tasks", () => {
  const t = (id: string) => ({ id });
  const arrivals = () => renderHook(({ rows, keep }: { rows: { id: string }[]; keep: string | null }) => useArrivals(rows, "you", keep), { initialProps: { rows: [t("a")], keep: null as string | null } });
  it("wait until they are asked for, and one that is opened shows at once", () => {
    const { result, rerender } = arrivals();
    rerender({ rows: [t("n"), t("a")], keep: null });
    expect(result.current).toMatchObject({ shown: [t("a")], fresh: 1 });
    rerender({ rows: [t("n"), t("a")], keep: "n" });
    expect(result.current).toMatchObject({ shown: [t("n"), t("a")], fresh: 0 });
    rerender({ rows: [t("n"), t("a")], keep: null });
    expect(result.current).toMatchObject({ shown: [t("n"), t("a")], fresh: 0 }); // and stays
    rerender({ rows: [t("m"), t("n"), t("a")], keep: null });
    expect(result.current).toMatchObject({ shown: [t("n"), t("a")], fresh: 1 });
    act(() => result.current.show());
    expect(result.current).toMatchObject({ shown: [t("m"), t("n"), t("a")], fresh: 0 });
  });
  it("show at once in an empty list", () => {
    const { result, rerender } = arrivals();
    rerender({ rows: [], keep: null });
    rerender({ rows: [t("n")], keep: null });
    expect(result.current).toMatchObject({ shown: [t("n")], fresh: 0 });
  });
});

describe("Copy", () => {
  it("says Copied only when it worked", async () => {
    const copy = vi.fn().mockRejectedValueOnce(new Error("no")).mockResolvedValueOnce(undefined);
    render(<CopyButton copy={copy}>Copy brief</CopyButton>);
    fireEvent.click(screen.getByRole("button"));
    await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button").disabled).toBe(false));
    expect(screen.getByRole("button").textContent).toBe("Copy brief");
    fireEvent.click(screen.getByRole("button"));
    await waitFor(() => expect(screen.getByRole("button").textContent).toBe("Copied"));
    await waitFor(() => expect(screen.getByRole("button").textContent).toBe("Copy brief"), { timeout: 2500 });
  });
});
