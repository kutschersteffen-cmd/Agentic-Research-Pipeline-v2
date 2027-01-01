import { Fragment, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { LoadFailed, RowsLoading } from "../components/inbox/States";
import { Facts } from "../components/inbox/PartBody";
import { tone, type Decided } from "../components/inbox/decided";
import { SettledRow, useSettledTime, type Settled } from "../components/inbox/SettledRow";
import { useCollect } from "../components/inbox/useCollect";
import { useTaskPanel } from "../components/inbox/useTaskPanel";
import { StepTabs } from "../components/StepTabs";
import { announce } from "../lib/announce";
import { detailOf } from "../lib/board";
import { PANEL_DOCKED, PanelHideContext, PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { doneQuery, dueText, inboxQuery, isToday, openText, reopenPart, type DoneRow, type InboxPart, type InboxTask, type TaskPart } from "../lib/inbox";
import { plainKey } from "../lib/keys";
import { useMe } from "../lib/reviewer";
import { clock, dayMonth, when } from "../lib/runs";
import { useNarrow } from "../lib/useNarrow";
import { useListSearch } from "../lib/useListSearch";
import { useArrivals } from "../lib/useArrivals";
import "../styles/inbox.css";
import { Icon } from "../components/Icon";
import { WorkButton } from "../components/WorkButton";
import { taskIcon } from "../lib/icons";
import { Ring } from "../components/ui/Ring";
import { useRuns } from "../lib/hubData";
import { runHref, runName, runProgress, workspaceOf } from "../lib/runningNow";
import { isActive } from "../lib/runTrace";
import { timeGroup } from "../lib/timeGroups";
import { runEndText } from "../lib/useRunWatch";
import type { RunManifest } from "../types";
import { GAP } from "../lib/gap";

type Tab = "you" | "waiting" | "info" | "done";
const TABS: Tab[] = ["you", "waiting", "info", "done"];
const NO_TASKS: InboxTask[] = [];
const NO_ROWS: DoneRow[] = [];
const NO_PARTS: TaskPart[] = [];
const NO_COLUMNS: string[] = [];
const PART_STATUS = { open: "Open", waiting: "Waiting", done: "Decided" };

const since = (iso: string | null | undefined) => (iso ? dayMonth(iso) : "");
const whenDone = (iso: string) => (isToday(iso) ? clock(iso) : dayMonth(iso));
const doneKey = (r: DoneRow) => `${r.task} ${r.key} ${r.at}`;

type Row = { key: string; cells: ReactNode[]; /** When it came: a list by time has a heading for each group. */ group?: string; /** Stands before the first cell's text and takes its own clicks. */ before?: ReactNode; /** Said under the first cell on a phone, which has no room for the second column. */ under?: string; /** A row that draws itself. */ whole?: ReactNode; /** It folds away. */ leaving?: boolean };

/** The headings of a list by time, by the row they stand over. One heading over everything says nothing. */
function headings(rows: Row[]): Map<string, string> {
  if (new Set(rows.map((r) => r.group)).size < 2) return new Map();
  return new Map(rows.flatMap((r, i) => (r.group && r.group !== rows[i - 1]?.group ? [[r.key, r.group] as const] : [])));
}
/** One list of the Inbox: always the same columns and the same height, so nothing moves while someone types or decides. */
function List({ name, columns, rows, chosen, onPick }: { name: string; columns: string[]; rows: Row[]; chosen: string | null; onPick: (key: string) => void }) {
  const across = useNarrow("(max-width: 759px)") ? Math.min(2, columns.length) : columns.length; // a phone shows two columns
  const heads = headings(rows);
  const staying = rows.filter((r) => !r.leaving);
  const later = headings(staying);
  /** A heading that the list will not need without the leaving row folds away with it. */
  const headLeaves = (i: number) => later.get(rows.slice(i).find((r) => !r.leaving)?.key ?? "") !== rows[i].group;
  return (
    <div className="scroll-box scroll-page inbox-list" role="region" aria-label={name} tabIndex={0}>
      <table className="inbox-table" data-list={name}>
        <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <Fragment key={r.key}>
            {heads.has(r.key) && <tr className="ibx-when" data-leaving={headLeaves(i) || undefined}><th colSpan={across} scope="colgroup"><div className="ibx-fold"><div>{r.group}</div></div></th></tr>}
            {r.whole || <tr data-row={r.key} aria-selected={r.key === chosen} onClick={() => onPick(r.key)}>
              {r.cells.map((c, i) => <td key={columns[i]} className={i === 0 && r.before ? "ibx-with-tick" : undefined} data-under={i === 0 ? r.under : undefined}>{i === 0 ? <>{r.before}<button type="button" className="inbox-pick">{c}</button></> : c}</td>)}
            </tr>}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Nothing({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="inbox-nothing"><h2>{title}</h2>{children}</div>;
}

/** The button that had the focus is gone or was switched off: it goes to `selector`. */
const focusBack = (selector: string) => requestAnimationFrame(() => {
  if (document.activeElement === document.body) document.querySelector<HTMLElement>(selector)?.focus();
});

/** What ran or runs since yesterday: nothing here waits for the person. A change to a document (`refine`) is left out once it is over: its run
 * ends as completed also when the change failed. */
export const runsToKnow = (runs: RunManifest[]) =>
  runs.filter((r) => isActive(r) || (r.run_type !== "refine" && timeGroup(r.updated_at) !== "Earlier")).sort((a, b) => Number(isActive(b)) - Number(isActive(a)) || b.updated_at.localeCompare(a.updated_at));
/** `Finished: 40 of 40 companies`, `Failed after 9 of 40 companies`; the name stands above it. */
const endText = (r: RunManifest) => { const text = runEndText(r).slice(runName(r).length + 1).replace(/^(is|was) /, ""); return text.charAt(0).toUpperCase() + text.slice(1); };
const runRow = (r: RunManifest): Row => {
  const active = isActive(r);
  const { percent, text } = runProgress(r);
  return { key: r.run_id, group: active ? "Running now" : timeGroup(r.updated_at), cells: [
    <span key="t" className="ibx-task">{active ? <Ring percent={percent} /> : <Icon name={r.status === "completed" ? "Approve" : "Failed"} />}<span><b>{runName(r)}</b><small>{active ? text : endText(r)}</small></span></span>,
    workspaceOf(r)?.name ?? "", active ? "" : whenDone(r.updated_at),
  ] };
};

const named = (t: InboxTask) => <span className="ibx-task"><Icon name={taskIcon(t.id)} /><span><b>{t.title}</b><small>{t.about && <span>{t.about}{GAP}</span>}{t.why}</small></span></span>;

/** A decision of the person, with the way back where there is one. */
function useDonePanel(row: DoneRow | null, onGone: () => void): PanelSelection | null {
  const me = useMe();
  const [failed, setFailed] = useState<{ key: string; text: string } | null>(null);
  const gone = useRef(onGone);
  gone.current = onGone;
  return useMemo(() => {
    if (!row) return null;
    const reopen = () => reopenPart(row.task, row.key, row.at).then(
      () => { gone.current(); announce(`Open again: ${row.title}`); },
      (err) => setFailed({ key: doneKey(row), text: detailOf(err) }),
    );
    const facts = [["Decision", row.label], ["Decided by", me?.name ?? ""], ["When", when(row.at)], ["Workspace", row.workspace]].map(([label, value]) => ({ label, value }));
    return {
      title: row.title, tabs: {}, actionsAtFoot: true, clearOnEscape: () => gone.current(),
      panes: [{ id: "task", label: "Task", content: <div className="ibx-part"><Facts rows={facts} />{row.reason && <section><h4>Reason</h4><p>{row.reason}</p></section>}</div> }],
      actions: (
        <div className="ibx-foot">
          {failed?.key === doneKey(row) && <p className="rv-error" role="alert">{failed.text}</p>}
          {row.reopen && <div className="ibx-buttons"><WorkButton className="ibx-ghost" onClick={reopen}>Open again</WorkButton></div>}
          <p className="ibx-note">{row.reopen ? "It goes back to “For you”." : row.note}</p>
        </div>
      ),
    };
  }, [row, me?.name, failed]);
}

/** `#/inbox`: what waits for the person, what they wait for, and what they decided. The tab and the chosen task live in the address
 * (`?tab=`, `?task=`); a task is decided part by part in the panel. */
export function Inbox({ search }: { search: string }) {
  const q = new URLSearchParams(search);
  const asked = q.get("tab");
  const tab: Tab = TABS.find((t) => t === asked) ?? "you";
  const id = tab === "done" || tab === "info" ? null : q.get("task");
  const navigate = useNavigate();
  const go = (to: Tab, task: string | null) => {
    const next = new URLSearchParams();
    if (to !== "you") next.set("tab", to);
    if (task !== null) next.set("task", task);
    navigate({ search: next.toString() }, { replace: true });
  };

  const inbox = useQuery(inboxQuery);
  const done = useQuery({ ...doneQuery, enabled: tab === "done" });
  const you = inbox.data?.you ?? NO_TASKS;
  const others = inbox.data?.waiting ?? NO_TASKS;
  const arrivals = useArrivals(inbox.data?.you, tab, id);
  const waits = tab === "waiting" ? others : arrivals.shown;
  const [settled, setSettled] = useState<Settled | null>(null); // the task whose last part was just decided
  const tasks = useMemo(() => (tab === "you" && settled && !waits.some((t) => t.id === settled.row.id) ? waits.toSpliced(settled.index, 0, settled.row) : waits), [tab, settled, waits]);
  const [listed, setListed] = useState<string | null>(null); // the task whose parts replace the list of tasks
  const [picked, setPicked] = useState<string | null>(null); // the chosen row of Done
  const asList = id !== null && listed === id;

  const docked = useNarrow(PANEL_DOCKED);
  const hidePanel = useContext(PanelHideContext);
  const showParts = () => {
    setListed(id);
    if (!docked) hidePanel(); // it lies over the list that was asked for
  };

  const readRef = useRef<(key: string, part: InboxPart) => void>(() => {});
  const task = useTaskPanel({
    id, waiting: tab === "waiting", row: waits.find((t) => t.id === id), next: arrivals.shown.find((t) => t.id !== id), asList,
    onList: showParts, onOpen: (to) => go("you", to), onClose: () => go(tab, null), onDecided: settle,
    onRead: (key, part) => readRef.current(key, part),
  });
  const collect = useCollect({ task: id, parts: task.detail?.parts ?? NO_PARTS, columns: task.detail?.columns ?? NO_COLUMNS, on: tab === "you", onApprove: endSettled });
  readRef.current = collect.read;
  /** The last decision on a task stays in its row, where the list is in view; a further decision ends the one before. */
  function settle(decided: Decided, last: boolean): boolean {
    collect.decided(decided.task, decided.key);
    const row = last && docked && tab === "you" && !asList ? mine.shown.find((t) => t.id === decided.task) : undefined;
    if (row) setSettled({ decided, row, index: waits.indexOf(row) });
    else endSettled();
    return row !== undefined;
  }
  /** Ends the decided row, but not an Undo under way, nor a reason that nobody saw because the list was not in view. */
  function endSettled() {
    const unseen = tab !== "you" || asList;
    setSettled((s) => (s && (s.pending || (s.error && unseen)) ? s : null));
  }
  const { leaving, onHold } = useSettledTime(settled, () => setSettled(null));
  const queryClient = useQueryClient();
  async function undo({ decided, row, index }: Settled) {
    const change = (to: Partial<Settled> | null) => setSettled((s) => (s?.decided === decided ? to && { ...s, ...to } : s));
    change({ pending: true, error: undefined });
    try {
      await reopenPart(decided.task, decided.key, decided.at);
    } catch (err) {
      setSettled({ decided, row, index, error: detailOf(err) }); // also when a further decision has taken its place: nobody may think that it was undone
      return focusBack(".ibx-settled button");
    }
    // The task is back at once, not only when the list has been read again.
    queryClient.setQueryData(inboxQuery.queryKey, (d) => d && (d.you.some((t) => t.id === row.id) ? d : { ...d, you: d.you.toSpliced(index, 0, row) }));
    task.reopened(decided.task, decided.key);
    change(null);
    announce(`Open again: ${decided.title}`);
    focusBack(`.inbox-table [data-row="${CSS.escape(row.id)}"] .inbox-pick`);
  }
  const doneRows = done.data?.rows ?? NO_ROWS;
  const runs = useRuns();
  const known = useMemo(() => runsToKnow(runs.runs ?? []), [runs.runs]);
  const info = useListSearch(known, (r) => `${runName(r)} ${workspaceOf(r)?.name ?? ""} ${r.status}`, "Search the runs", true, "Nothing found");
  const old = useDonePanel((tab === "done" && doneRows.find((r) => doneKey(r) === picked)) || null, () => setPicked(null));
  useContextSelection(tab === "done" ? old : task.selection);

  // The panel starts closed: a chosen row opens it, also when the address names the task (a row of Home).
  const showPanel = useContext(PanelShowContext);
  const showRef = useRef(showPanel);
  showRef.current = showPanel;
  useEffect(() => { if (id !== null) showRef.current(); }, [id]);

  const [mostOpen, setMostOpen] = useState(false);
  const ordered = useMemo(() => (mostOpen && tab === "you" ? [...tasks].sort((a, b) => b.open - a.open) : tasks), [tasks, mostOpen, tab]);
  const order = tab === "you" && (
    <>
    {arrivals.fresh > 0 && <button type="button" className="secondary ibx-new" onClick={arrivals.show}>{arrivals.fresh === 1 ? "Show 1 new task" : `Show ${arrivals.fresh} new tasks`}</button>}
    <span className="seg ibx-order" role="group" aria-label="Order">
      <button type="button" aria-pressed={!mostOpen} onClick={() => setMostOpen(false)}>Newest</button>
      <button type="button" aria-pressed={mostOpen} onClick={() => setMostOpen(true)}>Most open</button>
    </span>
    </>
  );
  const mine = useListSearch(ordered, (t) => `${t.title} ${t.about} ${t.why} ${t.workspace} ${openText(t)} ${dueText(t.due)} ${since(t.since)} ${t.waits_for ?? ""}`, "Search the inbox", true, "Nothing found", order);
  const parts = useListSearch(asList ? task.detail?.parts ?? NO_PARTS : NO_PARTS, (p) => `${p.cells.join(" ")} ${p.label ?? PART_STATUS[p.status]}`, "Search this list", true, "Nothing found");
  const past = useListSearch(doneRows, (r) => `${r.title} ${r.workspace} ${r.label} ${r.reason} ${whenDone(r.at)}`, "Search your decisions", true, "Nothing found");

  let list: { name: string; columns: string[]; rows: Row[]; search: ReactNode; chosen: string | null; pick: (key: string) => void };
  if (asList) {
    list = {
      name: "Parts", columns: [...(task.detail?.columns ?? []), "Status"], search: parts.search, chosen: task.partKey, pick: task.showPart,
      rows: parts.shown.map((p) => ({ key: p.key, before: collect.tick(p), under: p.cells[1], cells: [<b key="b">{p.cells[0]}</b>, ...p.cells.slice(1), <span key="s" className="ibx-status" data-tone={p.status === "open" ? "open" : p.label ? tone(p.label) : "settled"}>{p.label ?? PART_STATUS[p.status]}</span>] })),
    };
  } else if (tab === "done") {
    list = {
      name: "Done", columns: ["Task", "Workspace", "Decision", "When"], search: past.search, chosen: picked, pick: setPicked,
      rows: past.shown.map((r) => ({ key: doneKey(r), group: timeGroup(r.at), cells: [<><b>{r.title}</b>{r.reason && <small>{r.reason}</small>}</>, r.workspace, <span key="s" className="ibx-status" data-tone={tone(r.label)}>{r.label}</span>, whenDone(r.at)] })),
    };
  } else if (tab === "info") {
    list = { name: "Recent runs", columns: ["Run", "Workspace", "When"], search: info.search, chosen: null, rows: info.shown.map(runRow), pick: (key) => { const run = known.find((r) => r.run_id === key); if (run) navigate(runHref(run).slice(1)); } };
  } else {
    const yours = tab === "you";
    const due = tasks.some((t) => t.due); // a column nobody fills is left out; with due dates the server puts these first, so the list is not in the order of time
    list = {
      name: yours ? "For you" : "Waiting for others", columns: yours ? ["Task", "Workspace", "Open", ...(due ? ["Due"] : []), "Since"] : ["Task", "Workspace", "Waits for", "Since"], search: mine.search,
      chosen: id, pick: (key) => go(tab, key),
      rows: mine.shown.map((t) => ({ key: t.id, group: due || (mostOpen && yours) ? undefined : timeGroup(t.since), ...(yours && settled?.row.id === t.id && { whole: settledRow(settled, due ? 5 : 4), leaving }), cells: yours ? [named(t), t.workspace, openText(t), ...(due ? [<span key="d" className="ibx-due">{dueText(t.due)}</span>] : []), since(t.since)] : [named(t), t.workspace, t.waits_for, since(t.since)] })),
    };
  }
  function settledRow(s: Settled, columns: number): ReactNode {
    return <SettledRow key={s.row.id} settled={s} columns={columns} chosen={s.row.id === id} leaving={leaving} onHold={onHold} onPick={() => pick(s.row.id)} onUndo={() => void undo(s)} />;
  }
  const pick = (key: string) => {
    list.pick(key);
    if (tab !== "info") showRef.current(); // also for the row that is chosen already: the person may have closed the panel
  };

  const listShown = list.rows.some((r) => r.key === list.chosen);
  useEffect(() => { // also a row that the address names or a decision moved on to
    if (listShown) document.querySelector(".inbox-table [aria-selected=true]")?.scrollIntoView?.({ block: "nearest" });
  }, [list.chosen, listShown]);

  // J K move through the list; A, O and R press the panel's button with that letter. A closed panel is opened first: nobody decides what they do not see.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!plainKey(e)) return;
      const k = e.key.toLowerCase();
      if (k === "j" || k === "k") {
        const now = list.rows.findIndex((r) => r.key === list.chosen);
        const to = list.rows[Math.min(Math.max(now + (k === "j" ? 1 : -1), 0), list.rows.length - 1)];
        if (!to) return;
        pick(to.key);
      } else if (id !== null && !e.repeat && (k === "a" || k === "o" || k === "r")) { // a key held down decides once
        const button = document.querySelector<HTMLButtonElement>(`.ctx-panel [data-box="decision"] button[data-key="${k}"]:not(:disabled)`);
        if (!button) return showRef.current();
        e.preventDefault(); // the letter must not land in the field its form opens
        button.click();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  const source = tab === "done" ? done : tab === "info" ? { data: runs.runs, isError: runs.error !== null, refetch: runs.retry } : inbox;
  const total = tab === "done" ? doneRows.length : tab === "info" ? known.length : tasks.length;
  const empty = !asList && !!source.data && total === 0;

  function body(): ReactNode {
    if (source.isError && !source.data) {
      return <LoadFailed title="The Inbox could not be loaded" text="Nothing is lost. Your decisions so far are saved." onRetry={() => void source.refetch()} />;
    }
    if (!source.data) return <RowsLoading rows={9} />;
    if (empty && tab === "you") return <Nothing title="Nothing waits for you."><p>New decisions from every workspace appear here.</p><a className="ibx-link" href="#/home">Back to Home</a></Nothing>;
    if (empty) return <Nothing title={tab === "done" ? "You have not decided anything yet." : tab === "info" ? "Nothing ran since yesterday." : "Nothing of yours waits for someone else."} />;
    return <>{list.search}<List name={list.name} columns={list.columns} rows={list.rows} chosen={list.chosen} onPick={pick} />{asList && collect.bar}</>;
  }

  return (
    <section className="inbox" aria-label="Inbox">
      <header className="page-bar"><h1>Inbox</h1></header>
      <StepTabs label="Inbox lists" active={tab} onSelect={(t) => { setListed(null); setPicked(null); endSettled(); go(t as Tab, null); }}
        tabs={[{ id: "you", label: "For you", badge: you.length }, { id: "waiting", label: "Waiting for others", badge: others.length }, { id: "info", label: "Recent runs" }, { id: "done", label: "Done" }]} />
      {asList && <div className="inbox-back"><button type="button" className="ibx-ghost" onClick={() => setListed(null)}><Icon name="Back" />Back to all tasks</button><h2>{task.detail?.title}</h2></div>}
      {body()}
    </section>
  );
}
