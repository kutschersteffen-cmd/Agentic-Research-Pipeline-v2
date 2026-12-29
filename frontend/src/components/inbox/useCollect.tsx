import { useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { announce } from "../../lib/announce";
import { detailOf } from "../../lib/board";
import { isStale, reopenPart, sendDecision, type InboxPart, type TaskPart } from "../../lib/inbox";
import { queryKeys } from "../../lib/queryClient";
import { HoldButton } from "../ui/HoldButton";
import { WorkButton } from "../WorkButton";

/** From this confidence on a part is ticked by itself once a person has opened it. */
const SURE = 85;
/** A part counts as opened when it stood in the panel this long. */
const READ_MS = 500;

const canApprove = (part: InboxPart) => (part.buttons ?? []).some((b) => b.verb === "approve" && !b.reason);
const confidenceOf = (part: TaskPart, columns: string[]): number | null => {
  const found = /^(\d+(?:\.\d+)?)\s*%$/.exec(part.cells[columns.indexOf("Confidence")] ?? "");
  return found ? Number(found[1]) : null;
};

type Opened = { etag: string; title: string; approvable: boolean };
type Result = { task: string; approved: { key: string; title: string; at: string; reopen: boolean }[]; failed: string[] };

/** Approving several parts of one task at once. Only a part that a person has opened can be ticked: nobody decides what they do not see.
 * The server gets one decision per part, each with the state the person saw, so a part that changed since is refused. */
export function useCollect({ task, parts, columns, shown, on }: {
  task: string | null; parts: TaskPart[]; columns: string[];
  /** The part in the panel. */
  shown: { key: string; part: InboxPart } | null;
  on: boolean;
}): { tick: (part: TaskPart) => ReactNode; bar: ReactNode } {
  const queryClient = useQueryClient();
  const [opened, setOpened] = useState<{ task: string | null; parts: Map<string, Opened> }>({ task, parts: new Map() });
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [progress, setProgress] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  if (opened.task !== task) { // another task starts anew
    setOpened({ task, parts: new Map() });
    setTicked(new Set());
    setResult(null);
  }
  const seen = opened.parts;

  const known = shown && seen.get(shown.key)?.etag === shown.part.etag;
  useEffect(() => {
    if (!on || !shown || known) return;
    const { key, part } = shown;
    const timer = setTimeout(() => {
      const approvable = canApprove(part);
      setOpened((o) => ({ ...o, parts: new Map(o.parts).set(key, { etag: part.etag ?? "", title: part.title, approvable }) }));
      const row = parts.find((p) => p.key === key);
      if (approvable && row && (confidenceOf(row, columns) ?? 0) >= SURE) setTicked((t) => new Set(t).add(key));
    }, READ_MS);
    return () => clearTimeout(timer);
  }, [on, shown, known, parts, columns]);

  const open = parts.filter((p) => p.status === "open");
  const chosen = open.filter((p) => ticked.has(p.key) && seen.get(p.key)?.approvable);
  const unseen = open.filter((p) => !seen.has(p.key)).length;

  async function approve() {
    const out: Result = { task: task!, approved: [], failed: [] };
    setResult(null);
    for (const [i, p] of chosen.entries()) {
      const was = seen.get(p.key)!;
      setProgress(`Approving ${i + 1} of ${chosen.length}: ${was.title}`);
      try {
        const done = await sendDecision({ task: task!, key: p.key, etag: was.etag, verb: "approve", reason: "" });
        out.approved.push({ key: p.key, title: was.title, at: done.at ?? "", reopen: done.reopen });
      } catch (err) {
        out.failed.push(`${was.title}: ${detailOf(err)}`);
        if (isStale(err)) setOpened((o) => { const left = new Map(o.parts); left.delete(p.key); return { ...o, parts: left }; }); // it changed: it has to be opened again
      }
    }
    await over(out);
    announce(`${out.approved.length} approved${out.failed.length ? `, ${out.failed.length} not` : ""}`);
  }
  async function undo() {
    const left = { ...result!, failed: [] as string[], approved: [] as Result["approved"] };
    for (const p of result!.approved.filter((a) => a.reopen)) {
      setProgress(`Taking back: ${p.title}`);
      try { await reopenPart(result!.task, p.key, p.at); } catch (err) { left.approved.push(p); left.failed.push(`${p.title}: ${detailOf(err)}`); }
    }
    await over(left.approved.length || left.failed.length ? left : null);
    announce("Open again");
  }
  async function over(next: Result | null) {
    await queryClient.invalidateQueries({ queryKey: queryKeys.inbox });
    setProgress(null);
    setTicked(new Set());
    setResult(next);
  }

  const tick = (p: TaskPart) => {
    if (!on || p.status !== "open") return null;
    const was = seen.get(p.key);
    const why = !was ? "Open it first: nobody decides what they do not see." : !was.approvable ? "This one needs an answer of its own." : undefined;
    return (
      <input type="checkbox" className="ibx-tick" aria-label={`Approve ${p.cells.slice(0, 2).join(", ")}`} title={why} disabled={!!why || progress !== null} checked={!why && ticked.has(p.key)}
        onClick={(e) => e.stopPropagation()} onChange={(e) => setTicked((t) => { const next = new Set(t); if (e.target.checked) next.add(p.key); else next.delete(p.key); return next; })} />
    );
  };
  const mayUndo = result?.approved.some((a) => a.reopen);
  const bar = on && (open.length > 1 || result) && (
    <div className="ibx-collect" data-box="card">
      {open.length > 0 && <HoldButton disabled={chosen.length === 0 || progress !== null} aria-busy={progress !== null} onHold={() => void approve()}>{chosen.length ? `Approve ${chosen.length}` : "Approve"}</HoldButton>}
      <p role="status">
        {progress ?? (result
          ? `${result.approved.length} approved.`
          : chosen.length === 0 && unseen > 0 ? "Open a line to read it. Then you can tick it." : unseen > 0 ? `${unseen} not opened yet, so they stay open.` : `${open.length - chosen.length} stay open.`)}
      </p>
      {mayUndo && !progress && <WorkButton className="link-button" onClick={undo}>Undo</WorkButton>}
      {!!result?.failed.length && <p className="rv-error" role="alert">Not done: {result.failed.join("; ")}</p>}
    </div>
  );
  return { tick, bar };
}
