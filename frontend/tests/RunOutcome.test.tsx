import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { useRunOutcome } from "../src/lib/poll";

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const tick = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

describe("useRunOutcome (a run the page started is a job: the page polls it, spec job-engine-completion slice 3)", () => {
  it("is working while the run is pending or running, then finished once it is completed, and polls no more", async () => {
    const getRun = vi.spyOn(api, "getRun").mockResolvedValueOnce({ status: "pending" }).mockResolvedValueOnce({ status: "running" }).mockResolvedValue({ status: "completed" });
    const settled = vi.fn();
    const { result } = renderHook(() => useRunOutcome("R1", settled));
    expect(result.current).toBe("working");
    await tick(0);
    await tick(2100);
    expect(result.current).toBe("working");
    expect(settled).not.toHaveBeenCalled();
    await tick(2100);
    expect(result.current).toBe("finished");
    expect(settled).toHaveBeenCalledTimes(1);
    await tick(10_000);
    expect(getRun).toHaveBeenCalledTimes(3);
  });

  it("carries the error of a run that failed, and says cancelled when there is none", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue({ status: "failed", error: "interrupted" });
    const failed = renderHook(() => useRunOutcome("R1"));
    await tick(0);
    expect(failed.result.current).toEqual({ error: "interrupted" });
    vi.spyOn(api, "getRun").mockResolvedValue({ status: "cancelled" });
    const cancelled = renderHook(() => useRunOutcome("R2"));
    await tick(0);
    expect(cancelled.result.current).toEqual({ error: "the run cancelled" });
  });

  it("does nothing without a run, and starts again for the next run", async () => {
    const getRun = vi.spyOn(api, "getRun").mockResolvedValue({ status: "completed" });
    const { result, rerender } = renderHook(({ id }: { id: string | null }) => useRunOutcome(id), { initialProps: { id: null as string | null } });
    await tick(5000);
    expect(result.current).toBeNull();
    expect(getRun).not.toHaveBeenCalled();
    rerender({ id: "R1" });
    await tick(0);
    expect(result.current).toBe("finished");
    rerender({ id: "R2" });
    expect(result.current).toBe("working");
    await tick(2100);
    expect(getRun).toHaveBeenLastCalledWith("R2");
    expect(result.current).toBe("finished");
  });
});
