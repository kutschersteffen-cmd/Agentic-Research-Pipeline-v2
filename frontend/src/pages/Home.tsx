import { useContext, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { DecisionPanel } from "../components/DecisionPanel";
import { RunningNow } from "../components/RunningNow";
import { WorkspaceRows } from "../components/WorkspaceRows";
import { WorkspaceIcon } from "../components/WorkspaceIcon";
import { activatable } from "../lib/activatable";
import { crumbDate, homeRows, homeSentence, itemChip, itemValue, openCounts, pillWorkspaces, workspaceOfItem } from "../lib/home";
import { plainKey } from "../lib/keys";
import { AskDrawerContext } from "../lib/useAskDrawer";
import { useRuns } from "../lib/hubData";
import { itemTitle } from "../lib/itemTitle";
import type { WorkspaceId } from "../lib/processes";
import { queryKeys } from "../lib/queryClient";
import { useNarrow } from "../lib/useNarrow";
import type { ReviewItem } from "../types";
import { useActivity, useHouseFlow } from "./ProcessHub";
import "../styles/home.css";

const DECIDED_NOTE_MS = 8000;
// An item key is only unique within its run.
const keyOf = (i: ReviewItem) => `${i.run_id}/${i.item_key}`;

/** `#/home`: what waits for a decision, the agents running, the five workspaces, and the review items that wait longest, decided in place. */
export function HomePage() {
  const { runs, error, retry } = useRuns();
  const { flow, error: flowError } = useHouseFlow();
  const activity = useActivity();
  // The query App keeps for the sidebar count, so a decision here (announce() fires "arp:decided") refreshes both.
  const waitingQuery = useQuery({ queryKey: queryKeys.waiting, queryFn: () => api.getWaiting() });
  const waiting = waitingQuery.isError ? null : (waitingQuery.data?.total ?? null);
  const stewardship = (waitingQuery.data?.decisions ?? 0) + (waitingQuery.data?.ballots ?? 0);
  const items = useQuery({ queryKey: queryKeys.reviewItems, queryFn: () => api.listReviewItems().then((r) => r.items) }).data ?? [];
  const queryClient = useQueryClient();
  const ask = useContext(AskDrawerContext);
  const phone = useNarrow("(max-width: 640px)");
  const [opened] = useState(() => new Date());
  const counts = openCounts(items);

  const [filter, setFilter] = useState<WorkspaceId | null>(null);
  const [chosen, setChosen] = useState<ReviewItem | null>(null);
  const { rows, total, dateOf } = homeRows(items, runs ?? [], filter);

  // J K choose the next or previous row, A and R press the open panel's Approve and Send back.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!plainKey(e)) return;
      const k = e.key.toLowerCase();
      if (k === "j" || k === "k") {
        const at = chosen ? rows.findIndex((r) => keyOf(r) === keyOf(chosen)) : -1;
        const next = rows[Math.min(Math.max(at + (k === "j" ? 1 : -1), 0), rows.length - 1)];
        if (next) setChosen(next);
      } else if (k === "a" || k === "r") {
        const label = k === "a" ? "Approve" : "Send back";
        [...document.querySelectorAll<HTMLButtonElement>(".decision-actions button")].find((b) => b.textContent === label && !b.disabled)?.click();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });
  // A chip on a workspace row chooses its item here: the list shows that workspace, scrolled to the row.
  const choose = (item: ReviewItem) => {
    setFilter(workspaceOfItem(item).id);
    setChosen(item);
  };
  // A mark of the wait chart chooses its item here too (StatusLine sends it).
  useEffect(() => {
    const onChoose = (e: Event) => choose((e as CustomEvent<ReviewItem>).detail);
    window.addEventListener("arp:choose-item", onChoose);
    return () => window.removeEventListener("arp:choose-item", onChoose);
  });
  useEffect(() => {
    // Braces: scrollIntoView may return a Promise, which React would call as the effect's cleanup.
    document.querySelector("[data-chosen]")?.scrollIntoView?.({ block: "nearest" });
  }, [chosen]);

  const panel = chosen && (
    <DecisionPanel
      item={chosen}
      onClose={() => setChosen(null)}
      // The decided item leaves the list; its panel stays while the note shows, then closes.
      onDecided={() => {
        void queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems });
        const decided = keyOf(chosen);
        window.setTimeout(() => setChosen((c) => (c && keyOf(c) === decided ? null : c)), DECIDED_NOTE_MS);
      }}
    />
  );

  return (
    <div className="home">
      <header className="home-head">
        <p className="home-crumb">{crumbDate(opened)}</p>
        <h1>
          {waiting === null ? "Home" : waiting === 0 ? "Nothing waits for your decision" : (
            <><span>{waiting}</span> {waiting === 1 ? "item waits" : "items wait"} for your decision</>
          )}
        </h1>
        <div className="home-lead-row">
          <p className="home-lead">{homeSentence(items, error ? null : runs, ask.asking)}</p>
          <div className="home-actions">
            <button type="button" className="home-button" onClick={ask.show}>Ask ARP <kbd>/</kbd></button>
            <a className="home-button home-button-primary" href="#/argus/new">New extraction</a>
          </div>
        </div>
      </header>
      {error && (
        <p className="error-text" role="alert">
          Runs could not be loaded: {error}. {runs ? "Showing the last answer." : "Counts are unknown until the backend responds."}{" "}
          <button className="link-button" onClick={retry}>
            Retry
          </button>
        </p>
      )}

      <div className="home-body">
        {runs && <RunningNow runs={runs} />}
        <WorkspaceRows runs={runs} items={items} flow={flow} activity={activity} stewardship={stewardship} known={runs !== null && (flow !== null || flowError !== null)} onChoose={choose} />

        <section className="home-needs" aria-labelledby="home-needs-title">
          <div className="home-title">
            <h2 id="home-needs-title">Needs you, oldest first</h2>
            <p>Across all workspaces.</p>
          </div>
          <div className="home-pills">
            <button type="button" className="home-chip" aria-pressed={filter === null} onClick={() => setFilter(null)}>
              All <span>{items.length}</span>
            </button>
            {pillWorkspaces(items).map((w) => (
              <button key={w.id} type="button" className="home-chip" aria-pressed={filter === w.id} onClick={() => setFilter(w.id)}>
                {w.short ?? w.name} <span>{counts[w.id]}</span>
              </button>
            ))}
          </div>
          <div className={chosen && !phone ? "home-split home-split-open" : "home-split"}>
            <div>
              <div className="home-rows">
                {rows.map((item) => (
                  <div key={keyOf(item)} className="home-row" role="button" data-chosen={(chosen && keyOf(chosen) === keyOf(item)) || undefined} {...activatable(() => setChosen(item))}>
                    <WorkspaceIcon id={workspaceOfItem(item).id} hot />
                    <span className="home-row-title">{itemTitle(item)}</span>
                    <span className="home-row-chip">{itemChip(item)}</span>
                    <span className="home-row-value">{itemValue(item)}</span>
                    <span className="home-row-date">{dateOf(item)}</span>
                  </div>
                ))}
              </div>
              {total > 0 && <p className="home-showing">Showing {rows.length} of {total}</p>}
            </div>
            {panel && !phone && <div className="home-panel">{panel}</div>}
          </div>
        </section>
      </div>
      {panel && phone && (
        <>
          <div className="home-scrim" onClick={() => setChosen(null)} aria-hidden="true" />
          <div className="home-sheet" role="dialog" aria-modal="true" aria-label="Decide a review item">
            {panel}
          </div>
        </>
      )}
    </div>
  );
}
