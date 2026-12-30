import "./runIsland.css";
import { useEffect, useRef, useState, type FocusEvent } from "react";
import { runHref, runName, runProgress, workspaceOf } from "../../lib/runningNow";
import { runEndText, type RunNews } from "../../lib/useRunWatch";
import { clock } from "../../lib/runs";
import { useAway } from "../../lib/useAway";
import type { RunManifest } from "../../types";
import { Icon } from "../Icon";
import { QuietRun } from "../QuietRun";
import { Progress } from "../ui/Progress";

const SHOWN_MS = 6000;
const STILL_MS = 700;

/** True while the page scrolls and a moment after: on a phone the island then leaves the lines free. */
function useScrolling(): boolean {
  const [scrolling, setScrolling] = useState(false);
  useEffect(() => {
    let timer = 0;
    const on = () => { setScrolling(true); window.clearTimeout(timer); timer = window.setTimeout(() => setScrolling(false), STILL_MS); };
    document.addEventListener("scroll", on, { passive: true, capture: true });
    return () => { window.clearTimeout(timer); document.removeEventListener("scroll", on, { capture: true }); };
  }, []);
  return scrolling;
}

/** What works in the background, on every page: a small island over the page's lower edge, there while a run goes. It opens into the list of
 * runs, and it says when one is over; a failed one stays until it is dismissed. */
export function RunIsland({ running, ended, news, onSeen, high, covered = false }: { running: RunManifest[]; ended: RunManifest[]; news: RunNews | null; onSeen: () => void;
  /** The page has a field at its lower edge: the island stands above it. */
  high: boolean;
  /** A panel lies over the page, with its buttons at the lower edge: the island goes, and what it has to say comes at the top. */
  covered?: boolean }) {
  const [open, setOpen] = useState(false);
  const [held, setHeld] = useState(false);
  const scrolling = useScrolling();
  const box = useRef<HTMLDivElement>(null);
  const inside = useRef(false); // the focus is in the island
  useAway(open, box, setOpen);
  const seen = useRef(onSeen);
  seen.current = onSeen;
  useEffect(() => {
    if (!news || news.failed || held) return;
    const timer = setTimeout(() => seen.current(), SHOWN_MS);
    return () => clearTimeout(timer);
  }, [news, held]);
  const there = (running.length > 0 && !covered) || news !== null;
  // The list goes when a run is over: else it would open by itself with the next run. What had the focus may be gone with it, and no blur tells
  // so: then the focus goes to the island's button, or to the page.
  useEffect(() => {
    if (!there || news) setOpen(false);
    if (inside.current && document.activeElement === document.body) (box.current?.querySelector<HTMLElement>(":scope > button") ?? document.getElementById("main"))?.focus();
    setHeld(box.current?.contains(document.activeElement) ?? false);
  }, [there, news, open]);
  const one = running.length === 1 ? running[0] : null;
  const onBlur = (e: FocusEvent) => {
    inside.current = false;
    setHeld(false);
    if (e.relatedTarget && !box.current?.contains(e.relatedTarget)) setOpen(false);
  };
  return (
    <div className="run-island" data-high={high || undefined} data-covered={covered || undefined} data-away={(scrolling && !news && !open) || undefined} ref={box}
      onPointerMove={() => setHeld(true)} onPointerLeave={() => setHeld(false)} onFocus={() => { inside.current = true; setHeld(true); }} onBlur={onBlur}>
      <div role="status">
        {news && (
          <div className="run-island-body run-island-news" data-failed={news.failed || undefined}>
            <Icon name={news.failed ? "Failed" : "Approve"} /><span>{news.text}</span>
            <a href={news.href} onClick={onSeen}>Open</a>
            <button type="button" aria-label="Dismiss" onClick={onSeen}><Icon name="Reject" /></button>
          </div>
        )}
      </div>
      {there && !news && !open && (
        <button type="button" className="run-island-body" aria-expanded={false} aria-label={one ? `${runName(one)}, background work` : `${running.length} running, background work`} onClick={() => setOpen(true)}>
          <i className="loading" aria-hidden="true" /><b>{one ? runName(one) : `${running.length} running`}</b>{one && <span>{runProgress(one).text}</span>}
        </button>
      )}
      {open && there && !news && (
        <div className="run-island-body run-island-list" role="group" aria-label="Background work" onClick={(e) => (e.target as HTMLElement).closest("a") && setOpen(false)}>
          <div className="run-island-head"><h2>Running now</h2><button type="button" autoFocus aria-label="Close" onClick={() => setOpen(false)}><Icon name="Reject" /></button></div>
          <ul>{running.map((r) => <Running key={r.run_id} run={r} />)}</ul>
          {ended.length > 0 && <h2>Ended</h2>}
          {ended.length > 0 && <ul>{ended.map((r) => <li key={r.run_id}><a href={runHref(r)}><b>{runName(r)}</b><span>{runEndText(r).slice(runName(r).length + 1)}, {clock(r.updated_at)}</span></a></li>)}</ul>}
          <p>You can leave the page. The work goes on, and ARP tells you here when it is over.</p>
        </div>
      )}
    </div>
  );
}

function Running({ run }: { run: RunManifest }) {
  const { percent, text } = runProgress(run);
  const where = workspaceOf(run)?.name;
  return (
    <li>
      <a href={runHref(run)}>
        <b>{runName(run)}</b>
        {where && <span>{where}</span>}
        {run.company_count > 0 ? <Progress percent={percent}>{text}</Progress> : <span>{text}</span>}
        <QuietRun run={run} />
      </a>
    </li>
  );
}
