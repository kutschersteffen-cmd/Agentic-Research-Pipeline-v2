import { Fragment, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { listAllRuns } from "../lib/poll";
import { queryKeys } from "../lib/queryClient";
import { plainKey, type KeyHints } from "../lib/keys";
import { dropOverlay, pushOverlay, topOverlay } from "../lib/overlays";
import { markHref } from "../lib/waitChart";
import type { ReviewItem } from "../types";
import { WaitChart } from "./WaitChart";
import { ACTIVE_STATUSES } from "../lib/runs";

const clock = (ms: number) => new Date(ms).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

/** The bar at the bottom of every app page (spec app-a1b-layout, slices 1 and 3): what waits (a button that opens the wait
 * chart, also `W`), how many agents run, when the runs were last fetched, and the keys of the page. A figure nobody
 * received is left out, never shown as zero. `home`: a mark of the chart chooses its item on Home instead of leaving.
 * `onOpenPanel` is given while the context panel is closed: it adds the button that opens it. */
export function StatusLine({ keys, home, onOpenPanel }: { keys: KeyHints; home: boolean; onOpenPanel?: () => void }) {
  const waiting = useQuery({ queryKey: queryKeys.waiting, queryFn: () => api.getWaiting() });
  const runs = useQuery({
    queryKey: queryKeys.allRuns,
    queryFn: listAllRuns,
    refetchInterval: (q) => (q.state.data?.some((r) => ACTIVE_STATUSES.has(r.status)) ? 3000 : 15000),
  });
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const close = () => {
    setOpen(false);
    button.current?.focus();
  };
  // W toggles the sheet; Esc closes it when it is the newest panel open (the Ask drawer may be newer).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        // One Esc closes one panel: a handler that closed something marks the event, whichever listener runs first.
        if (e.defaultPrevented || !open || topOverlay() !== "wait" || document.querySelector('dialog[open], [aria-modal="true"]')) return;
        e.preventDefault();
        close();
      } else if (e.key.toLowerCase() === "w" && plainKey(e)) {
        if (open) close();
        else setOpen(true);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  useEffect(() => {
    if (!open) return;
    pushOverlay("wait");
    const leave = () => setOpen(false);
    window.addEventListener("hashchange", leave);
    return () => {
      dropOverlay("wait");
      window.removeEventListener("hashchange", leave);
    };
  }, [open]);
  const choose = (item: ReviewItem) => {
    close();
    if (home) window.dispatchEvent(new CustomEvent("arp:choose-item", { detail: item }));
    else window.location.hash = markHref(item);
  };
  const total = waiting.data?.total;
  const running = runs.data?.filter((r) => ACTIVE_STATUSES.has(r.status)).length;
  return (
    <footer className="app-status">
      {total !== undefined && (
        <button ref={button} type="button" className="app-status-wait" aria-expanded={open} aria-controls="wait-sheet" onClick={() => (open ? close() : setOpen(true))}>
          <svg className="app-status-chevron" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M4 10l4-4 4 4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
          Wait chart{" "}
          {total > 0 ? <b>{total} waiting</b> : <span>Nothing waiting</span>}
        </button>
      )}
      {running !== undefined && (
        <span className="app-status-agents" data-running={running > 0 || undefined}>
          {running > 0 && <span className="pulse" aria-hidden="true" />}
          {running === 0 ? "No agent running" : `${running} ${running === 1 ? "agent" : "agents"} running`}
        </span>
      )}
      {runs.data && <span className="app-status-sync">last sync {clock(runs.dataUpdatedAt)}</span>}
      {onOpenPanel && <button type="button" className="app-status-open" onClick={onOpenPanel}>Open panel</button>}
      <span className="app-status-keys">
        {keys.map(([k, does], i) => (
          <Fragment key={does}>
            {i > 0 && " · "}
            {k.map((x, j) => <Fragment key={x}>{j > 0 && " "}<kbd>{x}</kbd></Fragment>)} {does}
          </Fragment>
        ))}
      </span>
      {open && <WaitChart onMark={choose} onClose={close} />}
    </footer>
  );
}
