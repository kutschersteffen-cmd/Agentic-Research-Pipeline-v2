import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { listAllRuns } from "../lib/poll";
import { itemTitle } from "../lib/itemTitle";
import { queryKeys } from "../lib/queryClient";
import { runTitle, stepBar } from "../lib/runningNow";
import { DAYS, chartDays, dayLabel, waitLanes, type Lane } from "../lib/waitChart";
import type { ReviewItem, RunManifest } from "../types";
import { AgentMark } from "./AgentMark";
import "../styles/waitChart.css";

const REFRESH_MS = 3000;

/** A running run in the today column: the agent mark and its step, as Running now shows it. */
function WaitRun({ run }: { run: RunManifest }) {
  const progress = useQuery({ queryKey: ["run", "progress", run.run_id], queryFn: () => api.getRunProgress(run.run_id), refetchInterval: REFRESH_MS });
  return (
    <a className="wait-run" href={runTitle(run).href}>
      <AgentMark size={16} working named />
      {stepBar(run, progress.data).text}
    </a>
  );
}

function LaneRow({ lane, stewardship, today, onMark }: { lane: Lane; stewardship: number; today: number; onMark: (item: ReviewItem) => void }) {
  const { workspace: w, open } = lane;
  const href = `#/${w.id}`;
  return (
    <div className="wait-lane" role="row">
      <div className="wait-name" role="rowheader">
        <a href={href}>{w.name}</a>{" "}
        <span>{open > 0 ? `${open} open` : "clear"}</span>{" "}
        {stewardship > 0 && <span>{stewardship} stewardship {stewardship === 1 ? "decision" : "decisions"}</span>}
      </div>
      {lane.cells.map((cell, i) => (
        <div key={i} className={i === today ? "wait-cell wait-today" : "wait-cell"} role="cell">
          {cell.marks.map(({ item, since }) => (
            <button key={`${item.run_id}/${item.item_key}`} type="button" className="wait-mark" onClick={() => onMark(item)}
              aria-label={`${itemTitle(item)}, waiting ${since ? `since ${since}` : ""}`.trim()}>
              <span className="wait-dot" aria-hidden="true" />
              <span className="wait-mark-title">{itemTitle(item)}</span>
            </button>
          ))}
          {cell.more > 0 && <a className="wait-more" href={href}>+{cell.more}</a>}
          {i === today && lane.running.map((r) => <WaitRun key={r.run_id} run={r} />)}
        </div>
      ))}
    </div>
  );
}

/** The sheet that rises from the status line (spec app-a1b-layout, slice 3): one lane per workspace, a column per day, a mark
 * for each open review item on the day its run started, and the runs working today. It exists only while open. */
export function WaitChart({ onMark, onClose }: { onMark: (item: ReviewItem) => void; onClose: () => void }) {
  const [now] = useState(() => new Date());
  const items = useQuery({ queryKey: queryKeys.reviewItems, queryFn: () => api.listReviewItems().then((r) => r.items) }).data ?? [];
  const runs = useQuery({ queryKey: queryKeys.allRuns, queryFn: listAllRuns }).data ?? null;
  const waiting = useQuery({ queryKey: queryKeys.waiting, queryFn: () => api.getWaiting() }).data;
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, []);

  const days = chartDays(now);
  const lanes = waitLanes(items, runs, days);
  // Stewardship decisions and ballots have no date: StewardIQ's label counts them.
  const stewardship = (waiting?.decisions ?? 0) + (waiting?.ballots ?? 0);
  return (
    <section className="wait-sheet" id="wait-sheet" aria-label="Wait chart">
      <div className="wait-hint">
        <span>Each mark is an item on the day it started waiting.</span>
        <button type="button" className="wait-close" onClick={onClose}>Close <kbd>W</kbd></button>
      </div>
      <div className="wait-title">
        <h2 ref={heading} tabIndex={-1}>Waiting, {dayLabel(days[0])} to {dayLabel(days[DAYS - 1])}</h2>
        <p className="wait-legend"><span><i className="wait-dot" />needs you</span><span><i className="wait-dot wait-dot-run" />agent running</span></p>
      </div>
      <div className="wait-scroll">
        <div className="wait-grid" role="table" aria-label="Open items by workspace and the day they started waiting">
          <div className="wait-lane wait-days" role="row">
            <div role="columnheader" />
            {days.map((d, i) => (
              <div key={i} className={i === DAYS - 1 ? "wait-day wait-today-head" : "wait-day"} role="columnheader">
                {i === DAYS - 1 ? "today" : i === 0 ? `${dayLabel(d)} and before` : dayLabel(d)}
              </div>
            ))}
          </div>
          {lanes.map((lane) => <LaneRow key={lane.workspace.id} lane={lane} stewardship={lane.workspace.id === "stewardiq" ? stewardship : 0} today={DAYS - 1} onMark={onMark} />)}
        </div>
      </div>
    </section>
  );
}
