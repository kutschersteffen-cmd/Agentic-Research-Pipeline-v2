import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { RunManifest } from "../types";

const hidden = () => document.visibilityState === "hidden";

/** setTimeout for a poll loop: a tick that falls due while the tab is hidden
 * waits for the tab to be visible again, then runs at once. Returns a cancel. */
export function pollAfter(fn: () => void, ms: number): () => void {
  const onVisible = () => {
    if (hidden()) return;
    document.removeEventListener("visibilitychange", onVisible);
    fn();
  };
  const timer = window.setTimeout(() => (hidden() ? document.addEventListener("visibilitychange", onVisible) : fn()), ms);
  return () => {
    window.clearTimeout(timer);
    document.removeEventListener("visibilitychange", onVisible);
  };
}

/** Calls `fn`, then again `ms` after each call settles, while `enabled`, paused while the tab is hidden (see pollAfter).
 * The first call is immediate; a changed `ms` reschedules without an extra call. */
export function usePoll(fn: () => unknown, ms: number, enabled = true) {
  const fnRef = useRef(fn);
  const lastRef = useRef(0);
  useEffect(() => {
    fnRef.current = fn;
  });
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    let cancel = () => {};
    const tick = async () => {
      lastRef.current = Date.now();
      try {
        await fnRef.current();
      } catch {
        // the caller shows its own errors; keep polling
      }
      if (live) cancel = pollAfter(tick, ms);
    };
    const wait = lastRef.current + ms - Date.now();
    if (wait > 0) cancel = pollAfter(tick, wait);
    else tick();
    return () => {
      live = false;
      cancel();
    };
  }, [enabled, ms]);
}

/** Every run (`GET /api/runs`). Readers go through `runListQuery`, so one request serves all of them. */
export async function listAllRuns(): Promise<RunManifest[]> {
  return ((await api.listRuns()) as { runs: RunManifest[] }).runs;
}

const beats = new Map<string, { holders: number; stop: () => void }>();
/** One poll loop per `key`, however many components hold it: `tick` runs `ms` after the last one settled, paused while the
 * tab is hidden. The loop ends with its last holder. Returns the release. */
export function holdBeat(key: string, ms: number, tick: () => Promise<unknown>): () => void {
  let beat = beats.get(key);
  if (!beat) {
    let live = true;
    let cancel = () => {};
    const run = async () => {
      await tick().catch(() => undefined);
      if (live) cancel = pollAfter(run, ms);
    };
    cancel = pollAfter(run, ms);
    beat = { holders: 0, stop: () => { live = false; cancel(); } };
    beats.set(key, beat);
  }
  const mine = beat;
  mine.holders++;
  return () => {
    if (--mine.holders === 0) {
      mine.stop();
      beats.delete(key);
    }
  };
}

/** How a run a page started ended: `null` for no run, "working" while it is pending or running, "finished", or the
 * error of a run that failed or was cancelled. Polls `GET /api/runs/{id}` until it is over, then calls `onSettled`. */
export type RunOutcome = "working" | "finished" | { error: string };

export function useRunOutcome(runId: string | null, onSettled?: () => void): RunOutcome | null {
  const [settled, setSettled] = useState<{ runId: string; outcome: RunOutcome } | null>(null);
  const done = settled !== null && settled.runId === runId ? settled.outcome : null;
  usePoll(async () => {
    if (!runId) return;
    const manifest = (await api.getRun(runId)) as RunManifest;
    if (manifest.status === "running" || manifest.status === "pending") return;
    const failed = manifest.status === "failed" || manifest.status === "cancelled";
    setSettled({ runId, outcome: failed ? { error: manifest.error ?? `the run ${manifest.status}` } : "finished" });
    onSettled?.();
  }, 2000, runId !== null && done === null);
  return runId === null ? null : (done ?? "working");
}
