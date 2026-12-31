import { useEffect, useRef } from "react";
import { setLeaveGuard } from "./leaveGuard";
import { DISCARD, DISCARD_TYPED, useConfirm } from "./useConfirm";
import { useStableCallback } from "./useStableCallback";

/** The question `Discard your changes?`. `ask(then)` puts it before any step; while `unsaved`, going to another address asks by itself
 * and `dropAll` runs before the person leaves. An address `staysOn` accepts keeps the
 * work, so it opens without the question. `typed`: the text says "What you typed here is lost."; `query`: a change of the query alone asks too.
 * `release()` lets the next step go without a question (Cancel, a saved form); `hold()` takes that back. Returns the dialog to render. */
export function useLeaveQuestion(unsaved: boolean, dropAll: () => void, staysOn: (path: string) => boolean = () => false, options: { typed?: boolean; query?: boolean } = {}) {
  const { ask: confirm, dialog } = useConfirm();
  const drop = useStableCallback(dropAll);
  const keeps = useStableCallback(staysOn);
  const released = useRef(false);
  const words = options.typed ? DISCARD_TYPED : DISCARD;
  const ask = useStableCallback((then: () => void) => confirm(words, then));
  const query = !!options.query;

  useEffect(() => {
    if (!unsaved) return;
    released.current = false;
    setLeaveGuard(() => {
      if (released.current) return true;
      const target = window.location.hash.slice(1); // the app puts the old address back when this says no
      if (keeps(target)) return true;
      ask(() => {
        setLeaveGuard(null); // the person agreed to this move
        drop();
        window.location.hash = target;
      });
      return false;
    }, { query });
    const warn = (e: BeforeUnloadEvent) => { if (!released.current) e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => {
      setLeaveGuard(null);
      window.removeEventListener("beforeunload", warn);
    };
  }, [unsaved, drop, keeps, ask, query]);

  return { ask, question: dialog, release: () => { released.current = true; }, hold: () => { released.current = false; } };
}
