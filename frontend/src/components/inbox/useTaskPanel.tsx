import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { announce } from "../../lib/announce";
import { detailOf } from "../../lib/board";
import type { PanelSelection } from "../../lib/contextPanel";
import { isGone, isStale, partQuery, reopenPart, sendDecision, taskQuery, withdrawTask, type InboxPart, type InboxTask, type TaskDetail, type TaskPart } from "../../lib/inbox";
import { queryKeys } from "../../lib/queryClient";
import { useStableCallback } from "../../lib/useStableCallback";
import { AskHere } from "./AskHere";
import { decisionText, type Decided } from "./decided";
import { DecisionFoot, type Answer } from "./DecisionFoot";
import { Facts, PartBody } from "./PartBody";
import { LoadFailed } from "./States";

/** How long the buttons of a part rest once it is shown: the second press of a double click was meant for the part before. */
const REST_MS = 500;

/** The first part after `i` that has `status`, going round once. */
const nextWith = (parts: TaskPart[], status: string, i: number): TaskPart | undefined => [...parts.slice(i + 1), ...parts.slice(0, i + 1)].find((p) => p.status === status);

/** How often each decision was made, in the order of the parts. */
function tally(parts: TaskPart[]): { label: string; value: string }[] {
  const counts = new Map<string, number>();
  for (const p of parts) {
    const label = p.status === "waiting" ? "Waits for a second person" : p.label ?? "Decided";
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  return [...counts].map(([label, n]) => ({ label, value: String(n) }));
}

/** When a click took the focused button away, keyboard focus goes to the head of what came instead, not to the top of the page. */
const keepFocus = () => requestAnimationFrame(() => {
  if (document.activeElement === document.body) document.querySelector<HTMLElement>(".ibx-part h3")?.focus();
});

/** Calls back once it stood on screen for a moment. It is part of what the panel shows, so a closed panel or another tab reads nothing. */
function WhenRead({ onRead }: { onRead: () => void }) {
  const latest = useRef(onRead);
  latest.current = onRead;
  useEffect(() => {
    const timer = setTimeout(() => latest.current(), REST_MS);
    return () => clearTimeout(timer);
  }, []);
  return null;
}

/** The chosen task: its parts, which one is shown, and the panel that decides it. `row` is the task in the list (missing once every
 * part is decided), `next` the task that comes after it. `onDecided` hears of every decision (`last`: no part is open any more) and
 * answers whether the list shows it with its Undo; then the panel shows none. `reopened` tells the panel of an Undo made there. */
export function useTaskPanel({ id, waiting, row, next, asList, onList, onOpen, onClose, onDecided, onRead }: {
  id: string | null; waiting: boolean; row: InboxTask | undefined; next: InboxTask | undefined;
  asList: boolean; onList: () => void; onOpen: (id: string) => void; onClose: () => void;
  onDecided: (decided: Decided, last: boolean) => boolean;
  /** The part stood in the open panel long enough to be read. */
  onRead: (key: string, part: InboxPart) => void;
}): { detail: TaskDetail | undefined; partKey: string | null; showPart: (key: string) => void; reopened: (task: string, key: string) => void; selection: PanelSelection | null } {
  const queryClient = useQueryClient();
  const status = waiting ? "waiting" : "open";
  const taskRead = useQuery({ ...taskQuery(id ?? ""), enabled: id !== null });
  const detail = taskRead.data;
  const parts = useMemo(() => detail?.parts ?? [], [detail]);
  const [at, setAt] = useState<{ task: string; key: string } | null>(null);
  const [last, setLast] = useState<Decided | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // A task opens on its first part that waits, and stays on that part when the task is read again.
  const start = parts.find((p) => p.status === status) ?? parts[0];
  if (id !== null && start && at?.task !== id) {
    setAt({ task: id, key: start.key });
    setLast(null);
    setError(null);
  }
  const partKey = at?.task === id && at ? at.key : null;
  const index = parts.findIndex((p) => p.key === partKey);
  const finished = !waiting && parts.length > 0 && !parts.some((p) => p.status === "open");
  const toConfirm = parts.filter((p) => p.status === "waiting").length;
  const partRead = useQuery({ ...partQuery(id ?? "", partKey ?? ""), enabled: id !== null && partKey !== null && !finished });
  const part = partRead.data;

  const onScreen = part ? `${id} ${partKey} ${part.etag}` : null;
  const [rested, setRested] = useState<string | null>(null);
  const resting = onScreen !== rested;
  useEffect(() => {
    const timer = setTimeout(() => setRested(onScreen), REST_MS);
    return () => clearTimeout(timer);
  }, [onScreen]);

  const upcoming = nextWith(parts, status, index)?.key;
  useEffect(() => {
    if (id !== null && upcoming !== undefined && upcoming !== partKey) void queryClient.prefetchQuery({ ...partQuery(id, upcoming), staleTime: 60_000 });
  }, [id, upcoming, partKey, queryClient]);

  const tell = useStableCallback(onDecided); // the panel keeps its buttons over several renders of the list
  const mark = (task: string, key: string, change: Partial<TaskPart>) => {
    queryClient.setQueryData(taskQuery(task).queryKey, (d: TaskDetail | undefined) => d && { ...d, parts: d.parts.map((p) => (p.key === key ? { ...p, ...change } : p)) });
    queryClient.removeQueries({ queryKey: partQuery(task, key).queryKey });
  };

  async function run(what: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await what();
      keepFocus();
    } catch (err) {
      setError(detailOf(err));
      if (isStale(err)) void queryClient.invalidateQueries({ queryKey: queryKeys.inbox });
    } finally {
      setBusy(false);
    }
  }

  const show = (key: string) => {
    setAt({ task: id!, key });
    setLast(null);
    setError(null);
  };
  const send = (shown: InboxPart, answer: Answer) => run(async () => {
    const [task, key] = [id!, partKey!];
    const out = await sendDecision({ task, key, etag: shown.etag ?? "", ...answer });
    const then = nextWith(parts.map((p) => (p.key === key ? { ...p, status: "done" as const } : p)), "open", index);
    if (then) setAt({ task, key: then.key });
    const decided = { task, key, title: shown.title, label: out.label, at: out.at ?? "", reopen: out.reopen, waiting: out.waiting ?? false };
    setLast(tell(decided, !then) ? null : decided);
    mark(task, key, { status: out.waiting ? "waiting" : "done", label: out.label });
    announce(`${out.label}: ${shown.title}`);
  });
  const reopened = (task: string, key: string) => {
    // Compared when the answer is there: the person may have gone to another task meanwhile.
    setAt((a) => (a?.task === task ? { task, key } : a));
    setLast((l) => (l?.task === task ? null : l));
    mark(task, key, { status: "open", label: null });
  };
  const reopen = (key: string, title: string, when: string) => run(async () => {
    await reopenPart(id!, key, when);
    reopened(id!, key);
    announce(`Open again: ${title}`);
  });
  const withdraw = () => run(async () => {
    await withdrawTask(id!);
    onClose();
    announce(`Withdrawn: ${detail!.title}`);
  });

  const line = last && (
    <p className="ibx-undo" role="status">
      <span>{decisionText(last)}</span>
      {last.reopen && <button type="button" className="link-button" disabled={busy} aria-busy={busy} onClick={() => void reopen(last.key, last.title, last.at)}>Undo</button>}
    </p>
  );

  function foot(shown: InboxPart): ReactNode {
    if (shown.buttons?.length) return <DecisionFoot key={`${id} ${partKey}`} part={shown} busy={busy || resting} error={error} onSend={(a) => void send(shown, a)} />;
    const { decided } = shown;
    return (
      <>
        {error && <p className="rv-error" role="alert">{error}</p>}
        {decided && <p className="ibx-decided"><b>{decided.label}</b>{decided.reason && <span>{decided.reason}</span>}</p>}
        {shown.note && <p className="ibx-note">{shown.note}</p>}
        {(decided?.reopen || (waiting && row?.withdraw)) && (
          <div className="ibx-buttons">
            {decided?.reopen && !waiting && <button type="button" className="ibx-ghost" disabled={busy} aria-busy={busy} onClick={() => void reopen(partKey!, shown.title, decided.at)}>Open again</button>}
            {waiting && row?.withdraw && <button type="button" className="ibx-ghost" disabled={busy} aria-busy={busy} onClick={() => void withdraw()}>Withdraw</button>}
          </div>
        )}
      </>
    );
  }

  function selection(): PanelSelection | null {
    const title = detail?.title ?? (id !== null ? row?.title ?? (taskRead.isError && !isGone(taskRead.error) ? "Task" : undefined) : undefined);
    if (title === undefined) return null;
    const base = { title, tabs: {}, actionsAtFoot: true, clearOnEscape: onClose };
    const pane = (content: ReactNode) => [{ id: "task", label: "Task", content: <div className="ibx-part">{line}{content}</div> }];
    const notYet = (read: typeof taskRead | typeof partRead) => (read.isError
      ? <LoadFailed title="This could not be loaded" text="Nothing is lost. Your decisions so far are saved." onRetry={() => void read.refetch()} />
      : <p className="loading" role="status">Loading…</p>);
    if (!detail) return { ...base, panes: pane(notYet(taskRead)) };
    if (finished) {
      return {
        ...base,
        panes: pane(<>
          <h3 tabIndex={-1}>{toConfirm ? "Your part is done" : "All done"}</h3>
          <Facts rows={tally(parts)} />
          <p>{toConfirm ? "ARP goes on once a second person has decided. You find it under “Waiting for others”." : "ARP goes on with this right away. You find it under “Done”."}</p>
        </>),
        actions: (
          <div data-box="decision" className="ibx-foot">
            {next ? <><div className="ibx-buttons"><button type="button" data-key="a" onClick={() => onOpen(next.id)}>Next task</button></div><p className="ibx-note">{next.title}</p></>
              : <a className="ibx-link" href="#/home">Back to Home</a>}
          </div>
        ),
      };
    }
    const step = (by: number) => show(parts[index + by].key);
    return {
      ...base,
      panes: pane(
        <>
          {parts.length > 1 && (
            <div className="ibx-steps">
              <button type="button" className="ibx-ghost" aria-label="Previous" disabled={index <= 0} onClick={() => step(-1)}>‹</button>
              <span>{index + 1} of {parts.length}</span>
              <button type="button" className="ibx-ghost" aria-label="Next" disabled={index >= parts.length - 1} onClick={() => step(1)}>›</button>
              {!asList && <button type="button" className="link-button" onClick={onList}>Show as a list</button>}
            </div>
          )}
          {waiting && row?.waits_for && <p className="ibx-note">Waits for: {row.waits_for}</p>}
          <h3 tabIndex={-1}>{part?.title ?? parts[index]?.cells[0]}</h3>
          {part && <WhenRead key={`${onScreen} read`} onRead={() => onRead(partKey!, part)} />}
          {part ? <PartBody key={partKey} part={part} fromReport={/^(theme|values):/.test(detail.id)} /> : notYet(partRead)}
          {part && <AskHere key={`ask ${id} ${partKey}`} about={part.title === detail.title ? `“${part.title}”` : `“${part.title}” (${detail.title})`} />}
        </>,
      ),
      actions: (
        <div data-box="decision" className="ibx-foot" data-resting={resting || undefined}>
          {part && foot(part)}
          {(part?.href || detail.href) !== "#/inbox" && <a className="ibx-open" href={part?.href || detail.href}>Open in {detail.workspace}</a>}
        </div>
      ),
    };
  }

  // The panel gets a new selection only when something it shows changed: a new one on every render would publish without end.
  const latest = useRef(selection);
  latest.current = selection;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const shown = useMemo(() => latest.current(), [detail, part, taskRead.isError, partRead.isError, partKey, last, busy, resting, error, waiting, row, next?.id, asList]);
  return { detail, partKey, showPart: show, reopened, selection: shown };
}
