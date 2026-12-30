// @vitest-environment jsdom
// What the app says by itself: the work in the background, a run that ended, new tasks that wait, Copy and Toast's link.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { CopyButton } from "../src/components/CopyButton";
import { Toast } from "../src/components/ui/Toast";
import { RunningNow } from "../src/components/workbench/RunningNow";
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
    expect(result.current.said).toBeNull();
    rerender({ runs: [run("a", { status: "completed", completed_count: 40 })] });
    expect(result.current.said).toMatchObject({ text: "Heat pumps is finished: 40 of 40 companies.", link: { href: "#/theme/a" }, lasting: false });
    expect(result.current.ended.map((r) => r.run_id)).toEqual(["a"]);
    act(() => result.current.onGone());
    rerender({ runs: [run("a", { status: "completed", completed_count: 40 })] });
    expect(result.current.said).toBeNull();
  });
  it("stays when it failed", () => {
    const { result, rerender } = watch();
    rerender({ runs: [run("a")] });
    rerender({ runs: [run("a", { status: "failed" })] });
    expect(result.current.said).toMatchObject({ text: "Heat pumps failed after 25 of 40 companies.", lasting: true });
  });
  it("is not said for runs that were over before, that a person stopped, or whose page is open", () => {
    const over = watch();
    over.rerender({ runs: [run("a", { status: "completed" })] });
    expect(over.result.current.said).toBeNull();
    const stopped = watch();
    stopped.rerender({ runs: [run("a")] });
    stopped.rerender({ runs: [run("a", { status: "cancelled" })] });
    expect(stopped.result.current.said).toBeNull();
    const open = watch("#/theme/a");
    open.rerender({ runs: [run("a")] });
    open.rerender({ runs: [run("a", { status: "completed" })] });
    expect(open.result.current.said).toBeNull();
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
        expect(result.current.said?.link?.href).toBe(link);
      }
    }
  });
  it("is not said for a change to a document, whose run ends well also when the change failed", () => {
    const { result, rerender } = watch();
    rerender({ runs: [run("a", { run_type: "refine" })] });
    expect(result.current.running).toHaveLength(1);
    rerender({ runs: [run("a", { run_type: "refine", status: "completed" })] });
    expect(result.current).toMatchObject({ said: null, running: [], ended: [] });
  });
  it("keeps a failure in view when another run finishes", () => {
    const { result, rerender } = watch();
    rerender({ runs: [run("a"), run("b")] });
    rerender({ runs: [run("a", { status: "failed" }), run("b")] });
    rerender({ runs: [run("a", { status: "failed" }), run("b", { status: "completed" })] });
    expect(result.current.said!.text).toContain("failed");
    act(() => result.current.onGone());
    expect(result.current.said!.text).toContain("is finished");
    act(() => result.current.onGone());
    expect(result.current.said).toBeNull();
  });
  it("gives no count for a run without companies", () => {
    expect(runEndText(run("a", { status: "completed", company_count: 0 }))).toBe("Heat pumps is finished");
  });
});

describe("Running now", () => {
  it("is not there while nothing runs", () => {
    const { container } = render(<RunningNow running={[]} ended={[]} />);
    expect(container.innerHTML).toBe("");
  });
  it("lists each run with its workspace and count, and closes on Escape", () => {
    render(<RunningNow running={[run("a")]} ended={[run("b", { status: "failed" })]} />);
    const button = screen.getByRole("button", { name: "1 running, background work" });
    fireEvent.click(button);
    expect([...document.querySelectorAll(".wb-runs-pop a")].map((a) => a.getAttribute("href"))).toEqual(["#/theme/a", "#/theme/b"]);
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("63");
    expect(screen.getByText("Theme Lab")).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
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

it("a message with a link closes once the link is used", () => {
  const gone = vi.fn();
  render(<Toast said={{ text: "Done.", link: { href: "#/x", label: "Open" } }} onGone={gone} />);
  fireEvent.click(screen.getByRole("link", { name: "Open" }));
  expect(gone).toHaveBeenCalledOnce();
});
