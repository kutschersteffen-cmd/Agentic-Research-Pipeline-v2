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

/** Says what was decided and offers Undo for six seconds. The pointer or the focus on the row holds the time; so does an Undo that is under way or failed. */
export function SettledRow({ settled, columns, chosen, onPick, onUndo, onGone }: { settled: Settled; columns: number; chosen: boolean; onPick: () => void; onUndo: () => void; onGone: () => void }) {
  const { decided, row, pending = false, error } = settled;
  const [pointed, setPointed] = useState(false);
  const [focused, setFocused] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const gone = useStableCallback(onGone);
  const held = pointed || focused || pending || !!error;
  useEffect(() => {
    if (held) return;
    const fold = setTimeout(() => setLeaving(true), SHOWN_MS);
    const end = setTimeout(gone, SHOWN_MS + LEAVE_MS);
    return () => { clearTimeout(fold); clearTimeout(end); setLeaving(false); };
  }, [held, gone]);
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
