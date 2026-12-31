import { useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { announce } from "../../lib/announce";
import { detailOf } from "../../lib/board";
import { isStale, reopenPart, sendDecision, type InboxPart, type TaskPart } from "../../lib/inbox";
import { queryKeys } from "../../lib/queryClient";
import { HoldButton } from "../ui/HoldButton";
import { WorkButton } from "../WorkButton";
import { isUnanswered } from "../../lib/storing";

/** From this confidence on a part is ticked by itself the first time a person has read it. */
const SURE = 85;

const canApprove = (part: InboxPart) => (part.buttons ?? []).some((b) => b.verb === "approve" && !b.reason);
const confidenceOf = (part: TaskPart, columns: string[]): number | null => {
  const found = /^(\d+(?:\.\d+)?)\s*%$/.exec(part.cells[columns.indexOf("Confidence")] ?? "");
  return found ? Number(found[1]) : null;
};

/** A part as the person read it. `again`: it was sent since, or it changed, so it has to be read once more. */
type Seen = { etag: string; title: string; approvable: boolean; again: boolean };
type Marks = { task: string | null; seen: Map<string, Seen>; ticked: Set<string> };
type Approved = { key: string; title: string; at: string; reopen: boolean; waiting: boolean };
type Result = { task: string; approved: Approved[]; failed: string[]; /** Said after Undo of approvals that have no way back. */ stay: string[] };

const none = (task: string | null): Marks => ({ task, seen: new Map(), ticked: new Set() });
function resultText({ approved, failed, stay }: Result): string {
  if (stay.length) return `No way back for: ${stay.join(", ")}.${failed.length ? "" : " The others are open again."}`;
  const second = approved.filter((a) => a.waiting).length;
  return `${approved.length} approved${second === 0 ? "" : second === approved.length ? ", a second person confirms" : `, ${second} of them wait${second === 1 ? "s" : ""} for a second person`}.`;
}

/** Approving several parts of one task at once. Only a part that a person has read in the open panel can be ticked: nobody decides what they
 * do not see. The server gets one decision per part, each with the state the person saw, so a part that changed since is refused. */
export function useCollect({ task, parts, columns, on, onApprove }: { task: string | null; parts: TaskPart[]; columns: string[]; on: boolean; onApprove: () => void }): {
  /** The part stood in the open panel long enough to be read. */
  read: (key: string, part: InboxPart) => void;
  /** The part was decided in the panel: should it open again, its tick is gone. */
  decided: (task: string, key: string) => void;
  tick: (part: TaskPart) => ReactNode; bar: ReactNode;
} {
  const queryClient = useQueryClient();
  const [marks, setMarks] = useState<Marks>(none(task));
  const [progress, setProgress] = useState<{ task: string; text: string } | null>(null);
  const [last, setLast] = useState<Result | null>(null);
  if (marks.task !== task) setMarks(none(task)); // another task starts anew
  const { seen, ticked } = marks;
  const result = last?.task === task ? last : null; // the person may have gone to another task meanwhile

  /** Changes the marks of `of`, unless another task is on screen by now. */
  const change = (of: string, how: (seen: Map<string, Seen>, ticked: Set<string>) => void) => setMarks((m) => {
    if (m.task !== of) return m;
    const next = { task: of, seen: new Map(m.seen), ticked: new Set(m.ticked) };
    how(next.seen, next.ticked);
    return next;
  });

  function read(key: string, part: InboxPart) {
    if (!on || task === null) return;
    const row = parts.find((p) => p.key === key);
    const sure = !!row && (confidenceOf(row, columns) ?? 0) >= SURE;
    change(task, (all, ticks) => {
      const [was, etag, approvable] = [all.get(key), part.etag ?? "", canApprove(part)];
      all.set(key, { etag, title: part.title, approvable, again: false });
      if (was && (was.again || was.etag !== etag)) ticks.delete(key); // the tick was for what stood there before
      if (!was && approvable && sure) ticks.add(key);
    });
  }

  const decided = (of: string, key: string) => change(of, (_, ticks) => ticks.delete(key));

  const open = parts.filter((p) => p.status === "open");
  const readable = (key: string) => { const s = seen.get(key); return s && !s.again ? s : undefined; };
  const chosen = open.filter((p) => ticked.has(p.key) && readable(p.key)?.approvable);
  const unread = open.filter((p) => !readable(p.key)).length;

  async function approve() {
    const out: Result = { task: task!, approved: [], failed: [], stay: [] };
    let stopped = false;
    setLast(null);
    onApprove();
    for (const [i, p] of chosen.entries()) {
      const was = seen.get(p.key)!;
      setProgress({ task: out.task, text: `Approving ${i + 1} of ${chosen.length}: ${was.title}` });
      try {
        const done = await sendDecision({ task: out.task, key: p.key, etag: was.etag, verb: "approve", reason: "" });
        out.approved.push({ key: p.key, title: was.title, at: done.at ?? "", reopen: done.reopen, waiting: done.waiting ?? false });
      } catch (err) {
        out.failed.push(`${was.title}: ${detailOf(err)}`);
        if (isUnanswered(err)) { stopped = true; break; } // the parts after it are not sent and stay ticked
        if (!isStale(err)) continue; // it is as the person saw it, and can be tried again
      }
      change(out.task, (all, ticks) => { all.set(p.key, { ...was, again: true }); ticks.delete(p.key); });
    }
    await over(out, stopped);
    announce(`${out.approved.length ? resultText(out) : "None approved."}${out.failed.length ? ` ${out.failed.length} not done.` : ""}`);
  }
  async function undo() {
    const left: Result = { ...last!, approved: [], failed: [], stay: last!.approved.filter((a) => !a.reopen).map((a) => a.title) };
    let stopped = false;
    const back = last!.approved.filter((a) => a.reopen);
    setLast({ ...last!, failed: [] });
    for (const [i, p] of back.entries()) {
      setProgress({ task: left.task, text: `Taking back: ${p.title}` });
      try { await reopenPart(left.task, p.key, p.at); } catch (err) {
        stopped = isUnanswered(err);
        left.failed.push(`${p.title}: ${detailOf(err)}`);
        left.approved.push(...(stopped ? back.slice(i) : [p]));
        if (stopped) break; // the parts after it are not sent and keep their Undo
      }
    }
    await over(left.approved.length || left.stay.length ? left : null, stopped);
    announce([left.stay.length && resultText(left), left.failed.length && `${left.failed.length} could not be taken back`].filter(Boolean).join(" ") || "Open again");
  }
  async function over(next: Result | null, stopped: boolean) {
    const read = queryClient.invalidateQueries({ queryKey: queryKeys.inbox });
    if (!stopped) await read; // when ARP does not answer, nobody waits for this read too
    setProgress(null);
    setLast(next);
  }

  const tick = (p: TaskPart) => {
    if (!on || p.status !== "open") return null;
    const was = readable(p.key);
    const why = !was ? (seen.has(p.key) ? "Open it again: it may have changed." : "Open it first: nobody decides what they do not see.") : !was.approvable ? "This one needs an answer of its own." : undefined;
    return (
      <input type="checkbox" className="ibx-tick" aria-label={`Approve ${p.cells.slice(0, 2).join(", ")}`} title={why} disabled={!!why || progress !== null} checked={!why && ticked.has(p.key)}
        onClick={(e) => e.stopPropagation()} onChange={(e) => { const yes = e.target.checked; change(task!, (_, ticks) => { if (yes) ticks.add(p.key); else ticks.delete(p.key); }); }} />
    );
  };
  const mayUndo = result?.approved.some((a) => a.reopen);
  const bar = on && (open.length > 1 || result) && (
    <div className="ibx-collect" data-box="card">
      {open.length > 0 && <HoldButton disabled={chosen.length === 0 || progress !== null} aria-busy={progress !== null} onHold={() => void approve()}>{chosen.length ? `Approve ${chosen.length}` : "Approve"}</HoldButton>}
      <p role="status">
        {progress ? (progress.task === task ? progress.text : "Another task is still being sent.") : (result
          ? result.approved.length || result.stay.length ? resultText(result) : "None approved."
          : chosen.length === 0 && unread > 0 ? "Open a line to read it. Then you can tick it." : unread > 0 ? `${unread} not opened yet, so they stay open.` : `${open.length - chosen.length} stay open.`)}
      </p>
      {mayUndo && !progress && <WorkButton className="link-button" onClick={undo}>Undo</WorkButton>}
      {!!result?.failed.length && <p className="rv-error" role="alert">Not done: {result.failed.join("; ")}</p>}
    </div>
  );
  return { read, decided, tick, bar };
}
