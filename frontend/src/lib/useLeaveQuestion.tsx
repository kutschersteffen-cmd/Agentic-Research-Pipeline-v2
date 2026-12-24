import { useEffect } from "react";
import { setLeaveGuard } from "./leaveGuard";
import { DISCARD, useConfirm } from "./useConfirm";
import { useStableCallback } from "./useStableCallback";

/** The question `Discard your changes?`. `ask(then)` puts it before any step; while `unsaved`, going to another address asks by itself
 * and `dropAll` runs before the person leaves. An address `staysOn` accepts keeps the
 * work, so it opens without the question. Returns the dialog to render. */
export function useLeaveQuestion(unsaved: boolean, dropAll: () => void, staysOn: (path: string) => boolean = () => false) {
  const { ask: confirm, dialog } = useConfirm();
  const drop = useStableCallback(dropAll);
  const keeps = useStableCallback(staysOn);
  const ask = useStableCallback((then: () => void) => confirm(DISCARD, then));

  useEffect(() => {
    if (!unsaved) return;
    setLeaveGuard(() => {
      const target = window.location.hash.slice(1); // the app puts the old address back when this says no
      if (keeps(target)) return true;
      ask(() => {
        setLeaveGuard(null); // the person agreed to this move
        drop();
        window.location.hash = target;
      });
      return false;
    });
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => {
      setLeaveGuard(null);
      window.removeEventListener("beforeunload", warn);
    };
  }, [unsaved, drop, keeps, ask]);

  return { ask, question: dialog };
}
