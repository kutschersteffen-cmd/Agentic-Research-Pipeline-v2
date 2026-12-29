import { useEffect, useMemo, useRef, useState } from "react";
import type { Said } from "../components/ui/Toast";
import type { RunManifest } from "../types";
import { runHref, runName } from "./runningNow";
import { progressUnit } from "./runs";
import { isActive } from "./runTrace";

/** So many ended runs stay in the list; older ones are in Run history. */
const ENDED_KEPT = 5;

/** How a run ended, in words with its count: `Heat pumps is finished: 40 of 40 companies`. */
export function runEndText(run: RunManifest): string {
  const all = run.company_count > 0 ? `${run.completed_count} of ${run.company_count} ${progressUnit(run.run_type)}` : null;
  if (run.status === "failed") return `${runName(run)} failed${all ? ` after ${all}` : ""}`;
  if (run.status === "cancelled") return `${runName(run)} was stopped${all ? ` after ${all}` : ""}`;
  return `${runName(run)} is finished${all ? `: ${all}` : ""}`;
}

/** The runs that go now, the ones that ended while the app was open, and the short message about those that ended last. No message about
 * a run that a person stopped, or whose own page (`hash`) is open: they see it there. */
export function useRunWatch(runs: RunManifest[] | null, hash: string) {
  const running = useMemo(() => (runs ?? []).filter(isActive), [runs]);
  const [ended, setEnded] = useState<RunManifest[]>([]);
  const [said, setSaid] = useState<Said | null>(null);
  const live = useRef(new Set<string>());
  const at = useRef(hash);
  at.current = hash;
  useEffect(() => {
    if (!runs) return; // a list nobody received ends nothing
    const over = runs.filter((r) => live.current.has(r.run_id) && !isActive(r));
    live.current = new Set(running.map((r) => r.run_id));
    if (over.length === 0) return;
    setEnded((before) => [...over, ...before.filter((b) => !over.some((r) => r.run_id === b.run_id))].slice(0, ENDED_KEPT));
    const news = over.filter((r) => r.status !== "cancelled" && !at.current.includes(encodeURIComponent(r.run_id)));
    if (news.length === 0) return;
    const failed = news.some((r) => r.status === "failed");
    setSaid(news.length === 1
      ? { text: `${runEndText(news[0])}.`, link: { href: runHref(news[0]), label: "Open" }, lasting: failed }
      : { text: `${news.length} runs have ended${failed ? ", not all of them well" : ""}.`, link: { href: "#/argus/runs", label: "Open" }, lasting: failed });
  }, [runs, running]);
  return { running, ended: ended.filter((r) => !running.some((x) => x.run_id === r.run_id)), said, onGone: () => setSaid(null) };
}
