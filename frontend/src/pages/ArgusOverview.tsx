import { useOpenPanel } from "../lib/useOpenPanel";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { DeskCard } from "../components/argus/DeskCard";
import { ItemHead, itemTabs } from "../components/review/ItemPanel";
import { CallTrace } from "../components/TraceLines";
import { WorkspaceHead } from "../components/WorkspaceHead";
import {
  GROUPS, headPill, oldestItem, overviewRows, visibleRows,
  type GroupId, type OverviewData, type OverviewRow, type Schedule,
} from "../lib/argusOverview";
import { ARGUS_RUN_TYPES } from "../lib/argusStart";
import { errorDetail } from "../lib/barrier";
import { useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { useRuns } from "../lib/hubData";
import { PROMISES } from "../lib/landing";
import { usePoll } from "../lib/poll";
import { queryKeys } from "../lib/queryClient";
import { reasonCodes, reviewRow, valueHead, waitsForSecond } from "../lib/reviewRows";
import { reasonWords } from "../lib/routeReasons";
import { reviewItemsQuery } from "../lib/sharedQueries";
import { useItemDecision } from "../lib/useItemDecision";
import "../styles/argusOverview.css";
import type { ReviewItem } from "../types";

/** `#/argus`: what runs, what waits for a person and what is planned, with the oldest open value beside it. */
export function ArgusOverview() {
  const queryClient = useQueryClient();
  const { runs: manifests } = useRuns();
  const items = useQuery(reviewItemsQuery);
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [schedules, setSchedules] = useState<Schedule[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [plannedError, setPlannedError] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [group, setGroup] = useState<GroupId | null>(null);
  const [filter, setFilter] = useState("");
  const [pickedId, setPickedId] = useState<string | null>(() => new URLSearchParams(window.location.hash.split("?")[1]).get("run"));
  const show = useOpenPanel(false, "checks");
  const search = useRef<HTMLInputElement>(null);
  const resuming = useRef(false);

  const load = useCallback(async () => {
    try {
      setOverview(await api.getArgusOverview());
      setError(null);
    } catch (err) {
      setError(errorDetail(err as Error));
    }
    api.listArgusSchedules().then((s) => (setSchedules(s), setPlannedError(false)), () => setPlannedError(true));
  }, []);
  const runs = overview?.runs ?? null;
  const active = runs?.some((r) => r.status === "running" || r.status === "open" || r.status === "pending");
  usePoll(load, active ? 3000 : 15000);

  // Ctrl F (or Cmd F) goes to the Filter box instead of the browser's find bar.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
        e.preventDefault();
        search.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const flows = overview?.flows;
  const rows = useMemo(() => (runs === null ? [] : overviewRows(runs, flows ?? [], schedules)), [runs, flows, schedules]);
  const shown = visibleRows(rows, group, filter);
  const argusRuns = (manifests ?? []).filter((r) => ARGUS_RUN_TYPES.includes(r.run_type));
  const needYou = (items.data ?? []).filter((i) => ARGUS_RUN_TYPES.includes(i.run_type)).length;
  const pill = manifests === null ? null : headPill(
    argusRuns.filter((r) => r.status === "running" || r.status === "pending").length, needYou,
    argusRuns.filter((r) => ["failed", "cancelled", "partially_completed"].includes(r.status)).length,
  );
  const oldest = oldestItem((items.data ?? []).filter((i) => !waitsForSecond(i)), ARGUS_RUN_TYPES, new Map((manifests ?? []).map((r) => [r.run_id, r.created_at])));

  const picked = rows.find((r) => r.run && r.id === pickedId) ?? null;
  useOverviewPanel(picked, items.data, oldest, () => void queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems }));

  // Escape in the run list lets go of the picked run: the panel shows the oldest open value again.
  function backToOldest(e: ReactKeyEvent<HTMLDivElement>) {
    if (e.key !== "Escape" || !pickedId) return;
    e.preventDefault();
    setPickedId(null);
  }

  async function resume(runIds: string[]) {
    if (resuming.current) return;
    resuming.current = true;
    setActionError(null);
    try {
      for (const id of runIds) await api.resumeRun(id);
      await load();
    } catch (err) {
      setActionError(errorDetail(err as Error));
    } finally {
      resuming.current = false;
    }
  }

  return (
    <div className="ov">
      <WorkspaceHead id="argus" pill={pill} accent={needYou > 0 ? "wait" : null} known={manifests !== null}>
        <a className="button-link" href="#/argus/new">New extraction run →</a>
        <a className="button-link secondary" href="#/argus/desk">Open Research Desk</a>
        {overview && <a className="button-link secondary" href="#/argus/settings">Profile: {overview.profile.name}</a>}
      </WorkspaceHead>
      {error && <p className="error-text" role="alert">Runs could not be loaded: {error}.</p>}
      {actionError && <p className="error-text" role="alert">The run could not be resumed: {actionError}.</p>}
      <section className="ov-list" aria-label="Runs">
        <div className="ov-tools">
          <div role="group" aria-label="Show" className="ov-pills">
            <button type="button" aria-pressed={group === null} onClick={() => setGroup(null)}>All runs <span>{rows.length}</span></button>
            {GROUPS.map((g) => (
              <button key={g.id} type="button" aria-pressed={group === g.id} onClick={() => setGroup(group === g.id ? null : g.id)}>
                {g.pill} <span>{rows.filter((r) => r.group === g.id).length}</span>
              </button>
            ))}
          </div>
          <label className="ov-filter">
            <input ref={search} type="search" value={filter} placeholder="Filter" aria-label="Filter runs" onChange={(e) => setFilter(e.target.value)} />
            <kbd aria-hidden="true">Ctrl F</kbd>
          </label>
        </div>
        <div className="ov-box" tabIndex={-1} onKeyDown={backToOldest}>
          {runs === null && !error && <p className="ov-empty" role="status">Loading runs…</p>}
          {runs !== null && shown.length === 0 && (
            <p className="ov-empty">{rows.length === 0 ? "No runs yet. Start one with New extraction run." : "No run matches."}</p>
          )}
          {GROUPS.map((g) => {
            const inGroup = shown.filter((r) => r.group === g.id);
            return inGroup.length === 0 ? null : (
              <section key={g.id} className="ov-group" aria-label={g.title}>
                <h2>{g.title} <span>{inGroup.length}</span></h2>
                <ul>{inGroup.map((r) => <Row key={r.key} row={r} picked={r === picked} onPick={id => {setPickedId(id); show();}} onResume={resume} />)}</ul>
              </section>
            );
          })}
        </div>
        {plannedError && <p className="ov-note" role="status">Scheduled runs could not be loaded.</p>}
      </section>
      <DeskCard chats={overview?.recent_chats ?? []} />
      <ul className="ov-strip" aria-label="How Argus works">
        {PROMISES.map(([n, title, line]) => (
          <li key={n}><b>{n}</b><span>{title}</span><small>{line}</small></li>
        ))}
      </ul>
    </div>
  );
}

function Row({ row, picked, onPick, onResume }: { row: OverviewRow; picked: boolean; onPick: (id: string) => void; onResume: (runIds: string[]) => void }) {
  const a = row.action;
  const { percent } = row;
  return (
    <li className={`ov-row${row.running ? " ov-running" : ""}${picked ? " ov-picked" : ""}`}>
      {row.run
        ? <button type="button" className="ov-id mono" aria-pressed={picked} onClick={() => onPick(row.id)}>{row.id}</button>
        : <span className="ov-id mono">{row.id}</span>}
      <span className="ov-line" onClick={() => row.run && onPick(row.id)}>{row.line}</span>
      <span className="ov-pct mono">
        {percent !== null && (
          <>
            <span className="mon-bar" aria-hidden="true">{Array.from({ length: 10 }, (_, i) => <i key={i} className={i < Math.floor(percent / 10) ? "on" : undefined} />)}</span>
            {percent}%
          </>
        )}
      </span>
      <span className="ov-act">
        {a.kind === "resume" && <button type="button" className="secondary" onClick={() => onResume(a.runIds)}>Resume</button>}
        {a.kind === "review" && <a href={a.href}>{a.count} to review</a>}
        {a.kind === "setup" && <a href={a.href}>Continue setup</a>}
        {a.kind === "date" && <span className="mono">{a.text}</span>}
      </span>
    </li>
  );
}

/** The reasons a run's open items wait for a person, one line each, the most common first (the panel's Checks tab for a picked run). */
function RunChecks({ items }: { items: ReviewItem[] }) {
  const counts = new Map<string, number>();
  for (const item of items) for (const code of reasonCodes(item).filter((c) => !c.startsWith("check:"))) counts.set(code, (counts.get(code) ?? 0) + 1);
  if (counts.size === 0) return <p className="muted ctx-empty">Nothing waits for review in this run.</p>;
  return (
    <ul className="ctx-reasons">
      {[...counts].sort((a, b) => b[1] - a[1]).map(([code, n]) => <li key={code}><span>{reasonWords(code)}</span> <span className="mono">{n}</span></li>)}
    </ul>
  );
}

/** What the panel shows on the Overview: the picked run's open reasons and last calls, else the oldest open value as Review shows it. */
function useOverviewPanel(picked: OverviewRow | null, items: ReviewItem[] | undefined, oldest: ReviewItem | null, onDecided: () => void) {
  const value = picked ? null : oldest;
  const valueKey = value && `${value.run_id}/${value.item_key}`;
  const context = useQuery({
    queryKey: ["review", "context", value?.run_id, valueKey],
    queryFn: () => api.getItemContext(value!.run_id, value!.item_key),
    enabled: !!value,
  });
  const ctx = context.data;
  const [overridingKey, setOverridingKey] = useState<string | null>(null);
  const { busy, error, note, decide } = useItemDecision(value, ctx, () => { setOverridingKey(null); onDecided(); });
  const selection = useMemo<PanelSelection | null>(() => {
    if (picked) {
      return {
        title: picked.id,
        detail: picked.line,
        tabs: { checks: <>
          <p><a href={`#/argus/monitor/${encodeURIComponent(picked.id)}`}>Monitor</a> · <a href={`#/argus/review/${encodeURIComponent(picked.id)}`}>Open review</a> · <a href={`#/argus/run/${encodeURIComponent(picked.id)}`}>Results</a></p>
          {items ? <RunChecks items={items.filter((i) => i.run_id === picked.id)} /> : <p>Review counts unavailable.</p>}
        </>, trace: <CallTrace key={picked.id} runId={picked.id} last={20} /> },
      };
    }
    if (!value) return null;
    const argusValue = value.kind === "value";
    const ready = !!ctx && !busy;
    return {
      ...valueHead(reviewRow(value)),
      tabs: itemTabs(value, ctx, context.isError, argusValue),
      actions: argusValue ? (
        <ItemHead key={valueKey} overriding={overridingKey === valueKey && ready} ready={ready} error={error} loadFailed={context.isError}
          onNote={(text) => { note.current = text; }} onDecide={(d) => void decide(d)} onOpenOverride={() => setOverridingKey(valueKey)}
          onOverride={(v) => void decide("correct", { corrected_value: { value: v } })} onCloseOverride={() => setOverridingKey(null)} />
      ) : (
        <a href={`#/argus/review/${encodeURIComponent(value.run_id)}/${encodeURIComponent(value.item_key)}`}>Decide in Review →</a>
      ),
    };
  }, [picked, items, value, valueKey, ctx, context.isError, busy, error, overridingKey, note, decide]);
  useContextSelection(selection);
}
