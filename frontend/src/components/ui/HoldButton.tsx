import "./ui.css";
import { useEffect, useRef, useState, type ComponentProps, type KeyboardEvent, type PointerEvent } from "react";
import { say } from "../../lib/announce";

export const HOLD_MS = 900;

/** TalkBack sends a pointer without size or pressure before its click: that is a press of a screen reader, no hand on the button. */
const isVirtual = (e: PointerEvent) => e.pointerType === "mouse" && e.width <= 1 && e.height <= 1 && e.pressure === 0;
/** A finger stays with the button it started on, so the browser does not say when it has left it. */
const isOff = (e: PointerEvent) => {
  const box = e.currentTarget.getBoundingClientRect();
  return e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom;
};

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
  const what = `Hold to ${children.charAt(0).toLowerCase()}${children.slice(1)}`;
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
    say(`Keep holding: ${what}`);
  };
  const up = () => { stop(); window.setTimeout(() => { byHand.current = false; }); }; // after the click that follows at once
  const leave = () => { stop(); byHand.current = false; };
  const isPress = (e: KeyboardEvent) => e.key === " " || e.key === "Enter";
  const word = again ? "Press again to confirm" : short ? "Keep holding" : what;
  return (
    <button {...rest} type="button" className={`ui-hold ${className}`.trim()} disabled={disabled} data-holding={holding || undefined}
      onPointerDown={(e) => { if (e.button === 0 && !isVirtual(e)) start(); }} onPointerMove={(e) => { if (holding && isOff(e)) leave(); }} onPointerUp={up} onPointerLeave={leave} onPointerCancel={leave} onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => { if (!isPress(e)) return; e.preventDefault(); if (!e.repeat) start(); }} onKeyUp={(e) => { if (isPress(e)) up(); }}
      onBlur={() => { stop(); setAgain(false); }}
      onClick={() => {
        if (byHand.current) { byHand.current = false; return; }
        if (again) act(); else { setAgain(true); say("Press again to confirm"); }
      }}>
      {word}<span aria-hidden="true">{word}</span>
    </button>
  );
}
