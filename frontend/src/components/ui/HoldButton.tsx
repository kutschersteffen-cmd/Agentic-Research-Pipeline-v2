import "./ui.css";
import { useEffect, useRef, useState, type ComponentProps, type KeyboardEvent } from "react";

export const HOLD_MS = 900;

/** A button for what cannot happen by accident: it acts once it was held for a moment, with the pointer or with Space or Enter, and fills
 * as it is held: `Release` reads `Hold to release`. A press from a screen reader or a switch cannot be held, so it asks to be pressed once more. */
export function HoldButton({ onHold, children, disabled, className = "", ...rest }: Omit<ComponentProps<"button">, "onClick" | "children"> & { onHold: () => void; children: string }) {
  const [holding, setHolding] = useState(false);
  const [again, setAgain] = useState(false);
  const [short, setShort] = useState(false);
  const timer = useRef(0);
  const byHand = useRef(false); // the click that follows a pointer or a key is no press of its own
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const act = () => { window.clearTimeout(timer.current); setHolding(false); setAgain(false); setShort(false); onHold(); };
  const start = () => {
    byHand.current = true;
    if (disabled || holding) return;
    setHolding(true);
    setShort(false);
    timer.current = window.setTimeout(act, HOLD_MS);
  };
  const stop = () => {
    if (!holding) return;
    window.clearTimeout(timer.current);
    setHolding(false);
    setShort(true);
  };
  const isPress = (e: KeyboardEvent) => e.key === " " || e.key === "Enter";
  const what = `Hold to ${children.charAt(0).toLowerCase()}${children.slice(1)}`;
  const word = again ? "Press again to confirm" : short ? "Keep holding" : what;
  return (
    <button {...rest} type="button" className={`ui-hold ${className}`.trim()} disabled={disabled} data-holding={holding || undefined}
      onPointerDown={(e) => { if (e.button === 0) start(); }} onPointerUp={stop} onPointerLeave={stop} onPointerCancel={stop} onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => { if (!isPress(e)) return; e.preventDefault(); if (!e.repeat) start(); }} onKeyUp={(e) => { if (isPress(e)) stop(); }}
      onBlur={() => { stop(); setAgain(false); }}
      onClick={() => {
        if (byHand.current) { byHand.current = false; return; }
        if (again) act(); else setAgain(true);
      }}>
      {word}<span aria-hidden="true">{word}</span>
    </button>
  );
}
