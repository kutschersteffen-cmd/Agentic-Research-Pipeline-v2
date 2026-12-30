import "./ui.css";
import { useEffect, useRef, useState } from "react";
import { useStableCallback } from "../../lib/useStableCallback";
import { Icon } from "../Icon";

export type Said = {
  text: string;
  undo?: () => void;
  /** Does not go by itself. */
  lasting?: boolean;
};

const SHOWN_MS = 6000;

/** The short message at the bottom right. It goes after six seconds without the pointer or the focus on it; one with `Undo` or a
 * lasting one stays until it is dismissed. The element is always there, so a screen reader hears what comes into it. */
export function Toast({ said, onGone }: { said: Said | null; onGone: () => void }) {
  const layer = useRef<HTMLDivElement>(null);
  const [held, setHeld] = useState(false);
  const gone = useStableCallback(onGone);
  useEffect(() => {
    layer.current?.showPopover?.(); // jsdom has none
  }, []);
  useEffect(() => {
    if (!said || said.undo || said.lasting || held) return;
    const timer = setTimeout(gone, SHOWN_MS);
    return () => clearTimeout(timer);
  }, [said, held, gone]);
  const go = (then?: () => void) => { setHeld(false); onGone(); then?.(); };
  return (
    <div className="toasts" role="status" popover="manual" ref={layer}>
      {said && (
        <div className="toast" onPointerEnter={() => setHeld(true)} onPointerLeave={() => setHeld(false)} onFocus={() => setHeld(true)} onBlur={() => setHeld(false)}>
          <span>{said.text}</span>
          {said.undo && <button type="button" className="secondary" onClick={() => go(said.undo)}><Icon name="Undo" />Undo</button>}
          {(said.undo || said.lasting) && <button type="button" className="toast-x" aria-label="Dismiss" onClick={() => go()}><Icon name="Reject" /></button>}
        </div>
      )}
    </div>
  );
}
