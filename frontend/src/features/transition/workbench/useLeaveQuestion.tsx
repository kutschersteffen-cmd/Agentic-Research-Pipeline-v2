import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Modal } from "../../../components/Modal";
import { setLeaveGuard } from "../../../lib/leaveGuard";
import { useStableCallback } from "../../../lib/useStableCallback";

/** The question `Discard your changes?`. `ask(then)` puts it before any step; while `unsaved`, going to another address asks by itself
 * and `dropAll` runs before the person leaves. Returns the dialog to render. */
export function useLeaveQuestion(unsaved: boolean, dropAll: () => void) {
  const navigate = useNavigate();
  const [next, setNext] = useState<(() => void) | null>(null);
  const agreed = useRef(false); // set for the one move the person agreed to
  const drop = useStableCallback(dropAll);
  const ask = (then: () => void) => setNext(() => then);

  useEffect(() => {
    if (!unsaved) return;
    agreed.current = false;
    setLeaveGuard(() => {
      if (agreed.current) return true;
      const target = window.location.hash.slice(1); // the app puts the old address back when this says no
      setNext(() => () => {
        agreed.current = true;
        drop();
        void navigate(target);
      });
      return false;
    });
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => {
      setLeaveGuard(null);
      window.removeEventListener("beforeunload", warn);
    };
  }, [unsaved, navigate, drop]);

  const question = next && (
    <Modal title="Discard your changes?" compact noClose onClose={() => setNext(null)}>
      <p className="muted">What you changed since the last save is lost.</p>
      <div className="toolbar">
        <button type="button" onClick={() => { setNext(null); next(); }}>Discard</button>
        <button type="button" className="secondary" onClick={() => setNext(null)}>Keep editing</button>
      </div>
    </Modal>
  );
  return { ask, question };
}
