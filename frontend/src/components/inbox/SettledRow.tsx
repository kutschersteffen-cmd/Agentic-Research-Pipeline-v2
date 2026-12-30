import { useEffect, useState } from "react";
import { useStableCallback } from "../../lib/useStableCallback";
import { taskIcon } from "../../lib/icons";
import type { InboxTask } from "../../lib/inbox";
import { Icon } from "../Icon";
import { decisionText, tone, type Decided } from "./decided";

const SHOWN_MS = 6000;
const LEAVE_MS = 240; // --dur-slow

/** A task whose last part was just decided, still in its place in the list: the row, where it stood, and what went wrong with Undo. */
export type Settled = { decided: Decided; row: InboxTask; index: number; pending?: boolean; error?: string };

/** Counts the six seconds of a decided task, also while its row is not in view. The pointer or the focus on the row (`onHold`) holds the time;
 * so does an Undo that is under way or failed. `leaving`: the row folds away. */
export function useSettledTime(settled: Settled | null, onGone: () => void): { leaving: boolean; onHold: (held: boolean) => void } {
  const [onRow, setOnRow] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const gone = useStableCallback(onGone);
  const decided = settled?.decided;
  const held = onRow || !!settled?.pending || !!settled?.error;
  useEffect(() => {
    if (!decided || held) return;
    const fold = setTimeout(() => setLeaving(true), SHOWN_MS);
    const end = setTimeout(gone, SHOWN_MS + LEAVE_MS);
    return () => { clearTimeout(fold); clearTimeout(end); setLeaving(false); };
  }, [decided, held, gone]);
  return { leaving, onHold: setOnRow };
}

/** Says what was decided and offers Undo. */
export function SettledRow({ settled, columns, chosen, leaving, onHold, onPick, onUndo }: { settled: Settled; columns: number; chosen: boolean; leaving: boolean; onHold: (held: boolean) => void; onPick: () => void; onUndo: () => void }) {
  const { decided, row, pending = false, error } = settled;
  const [pointed, setPointed] = useState(false);
  const [focused, setFocused] = useState(false);
  useEffect(() => {
    onHold(pointed || focused);
    return () => onHold(false); // a row that is not drawn any more holds nothing
  }, [pointed, focused, onHold]);
  return (
    <tr
      className="ibx-settled" data-row={row.id} data-leaving={leaving || undefined} aria-selected={chosen} onClick={onPick}
      onPointerEnter={() => setPointed(true)} onPointerLeave={() => setPointed(false)} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)}
    >
      <td colSpan={columns}>
        <div className="ibx-fold">
          <div>
            <span className="ibx-task">
              <Icon name={taskIcon(row.id)} />
              <span>
                <b>{row.title}</b>
                {error ? <small className="ibx-error" role="alert">{error}</small> : <small><span className="ibx-status" data-tone={tone(decided.label)}>{decisionText(decided, !!row.unit)}</span></small>}
              </span>
            </span>
            {decided.reopen && <button type="button" className="secondary" disabled={pending} aria-busy={pending} onClick={(e) => { e.stopPropagation(); onUndo(); }}><Icon name="Undo" />Undo</button>}
          </div>
        </div>
      </td>
    </tr>
  );
}
