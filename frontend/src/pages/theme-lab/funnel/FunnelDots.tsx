import { useEffect, useMemo, useRef, useState } from "react";
import "./funnel.css";
import { funnelState, perDot, type FunnelNumbers } from "./funnelState";
import { FunnelPlayer } from "./player";

/** The runs whose movement has been played on this visit to the app: a run plays once, "Show it again" plays it again. */
const played = new Set<string>();

const reducedMotion = (): boolean => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);

/**
 * The funnel of a run: dots from the left to the right through the five stages, with the numbers of each stage below. It starts with the
 * whole list, and each stage appears when its dots arrive. The numbers are right without the movement and never ahead of the run.
 */
export function FunnelDots({ runId, numbers, fits, running, searchName }: { runId: string; numbers: FunnelNumbers; fits: Map<string, boolean>; running: boolean; searchName: string }) {
  const canvas = useRef<HTMLCanvasElement>(null), list = useRef<HTMLOListElement>(null), player = useRef<FunnelPlayer | null>(null);
  const [again, setAgain] = useState(0);
  const n = numbers;
  const stages = funnelState(n);
  const input = useMemo(() => ({ n, fits, running }), [n, fits, running]);

  useEffect(() => {
    const p = new FunnelPlayer(canvas.current!, () => [...(list.current?.children ?? [])] as HTMLElement[], reducedMotion, () => { played.add(runId); });
    player.current = p;
    const box = canvas.current!.parentElement!;
    const watch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => p.redraw());
    watch?.observe(box);
    const theme = new MutationObserver(() => p.redraw()); // the canvas holds the colours of the theme it was drawn in
    theme.observe(document.documentElement, { attributeFilter: ["data-theme"] });
    return () => { watch?.disconnect(); theme.disconnect(); p.stop(); player.current = null; };
  }, [runId]);

  useEffect(() => {
    const p = player.current;
    if (!p) return;
    if (!running && (reducedMotion() || (played.has(runId) && !again))) p.showFinal(input);
    else p.set(input);
  }, [input, runId, running, again]);

  const stage = n.searching ? 2 : 3;
  const waiting = n.waiting ?? 0, soFar = waiting && !n.searching ? " so far" : "", per = perDot(n.universe);
  const calm = reducedMotion();
  const word = (i: number) => (stages[i].shown ? "true" : "false");
  return (
    <section className="tl-funnel" aria-label="Funnel of this run">
      <div className="tl-funnel-head">
        <h2>{searchName}</h2>
        <span className="muted">{running ? "The search you chose, live." : "The search of this run."}</span>
        {!running && !calm && (
          <button type="button" className="secondary" onClick={() => { played.delete(runId); setAgain((x) => x + 1); player.current?.replay(); }}>Show it again</button>
        )}
      </div>
      <div className="tl-funnel-canvas"><canvas ref={canvas} aria-hidden="true" /></div>
      <ol className="tl-stages" ref={list}>
        <li data-shown={word(0)}>
          <h3>1. Companies</h3>
          <p className="tl-line">{`${n.companies} ${plural(n.companies, "company", "companies")} in this run`}</p>
        </li>
        <li data-shown={word(1)}>
          <h3>2. Reports</h3>
          <p className="tl-line">{n.searching ? "… ARP looks for the reports" : `${n.withReport - waiting} ${plural(n.withReport - waiting, "has a report", "have a report")}${soFar}`}</p>
          <p className="muted">All stored reports and the Company Ledger.</p>
        </li>
        <li data-shown={word(2)} aria-current={running && stage === 2 ? "step" : undefined}>
          <h3>3. {n.searching ? "Searching now" : "Search"}</h3>
          <p className="tl-line">{`${n.searching ? "…" : n.toModel} ${n.searching ? "ARP goes through the reports" : plural(n.toModel, "goes to the model", "go to the model") + soFar}`}</p>
        </li>
        <li data-shown={word(3)} aria-current={running && stage === 3 ? "step" : undefined}>
          <h3>4. {running && !n.searching ? "The model is reading" : "The model reads"}</h3>
          <p className="tl-line">{`${n.searching ? "–" : n.read} ${n.searching ? "starts after the search" : n.read < n.toModel ? `of ${n.toModel} read` : `read${soFar}`}`}</p>
        </li>
        <li data-shown={word(4)} className={n.needYou && !n.searching ? "tl-warn" : undefined}>
          <h3>5. You decide</h3>
          <p className="tl-line">{`${n.searching ? "–" : n.needYou} ${n.needYou === 1 ? "needs you" : "need you"}`}</p>
          {!n.searching && <p className="muted">{n.fit} fit or may fit so far.</p>}
        </li>
      </ol>
      {per > 1 && <p className="muted">One dot is {per} companies.</p>}
    </section>
  );
}
