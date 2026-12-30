import { useEffect, useMemo, useRef, useState } from "react";
import type { RunManifest } from "../types";
import { onRunPage, runHref, runName } from "./runningNow";
import { progressUnit } from "./runs";
import { isActive } from "./runTrace";

/** So many ended runs stay in the list; older ones are in Run history. */
const ENDED_KEPT = 5;

/** What the island says about the runs that ended last. */
export type RunNews = { text: string; href: string; failed: boolean };

/** How a run ended, in words with its count: `Heat pumps is finished: 40 of 40 companies`. */
export function runEndText(run: RunManifest): string {
  const all = run.company_count > 0 ? `${run.completed_count} of ${run.company_count} ${progressUnit(run.run_type)}` : null;
  if (run.status === "failed") return `${runName(run)} failed${all ? ` after ${all}` : ""}`;
  if (run.status === "cancelled") return `${runName(run)} was stopped${all ? ` after ${all}` : ""}`;
  return `${runName(run)} is finished${all ? `: ${all}` : ""}`;
}

/** The runs that go now, the ones that ended while the app was open, and what to say about those that ended last. Nothing is said about
 * a run that a person stopped, or whose own page (`hash`) is open: they see it there. Nor about a change to a document (`refine`): it takes
 * seconds, its page says how it went, and its run ends as completed also when the change failed. News of a failed run waits until it is dismissed. */
export function useRunWatch(runs: RunManifest[] | null, hash: string) {
  const running = useMemo(() => (runs ?? []).filter(isActive), [runs]);
  const [ended, setEnded] = useState<RunManifest[]>([]);
  const [news, setNews] = useState<RunNews[]>([]);
  const live = useRef(new Set<string>());
  const at = useRef(hash);
  at.current = hash;
  useEffect(() => {
    if (!runs) return; // a list nobody received ends nothing
    const over = runs.filter((r) => live.current.has(r.run_id) && !isActive(r) && r.run_type !== "refine");
    live.current = new Set(running.map((r) => r.run_id));
    if (over.length === 0) return;
    setEnded((before) => [...over, ...before.filter((b) => !over.some((r) => r.run_id === b.run_id))].slice(0, ENDED_KEPT));
    const told = over.filter((r) => r.status !== "cancelled" && !onRunPage(r, at.current));
    if (told.length === 0) return;
    const failed = told.some((r) => r.status === "failed");
    const last: RunNews = told.length === 1
      ? { text: `${runEndText(told[0])}.`, href: runHref(told[0]), failed }
      : { text: `${told.length} runs have ended${failed ? ", not all of them well" : ""}.`, href: "#/argus/runs", failed };
    setNews((before) => [...before.filter((n) => n.failed), last]);
  }, [runs, running]);
  return { running, ended: ended.filter((r) => !running.some((x) => x.run_id === r.run_id)), news: news[0] ?? null, onSeen: () => setNews((n) => n.slice(1)) };
}
