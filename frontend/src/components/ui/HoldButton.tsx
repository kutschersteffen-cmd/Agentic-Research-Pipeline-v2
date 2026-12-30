import "./ui.css";
import { useCallback, useEffect, useRef, useState, type ComponentProps, type KeyboardEvent, type PointerEvent } from "react";
import { say } from "../../lib/announce";

export const HOLD_MS = 900;
/** So long after a hand let go, a click still belongs to that press: on a touch screen it comes up to 30 ms after the finger is gone. */
const CLICK_MS = 400;
const ENDS = ["pointerup", "pointercancel", "keyup"] as const;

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
  const byHand = useRef(false); // a pointer or a key is down
  const letGo = useRef(-CLICK_MS); // when it was let go: the click that follows is no press of its own
  // Heard on the window: a button that was disabled or left meanwhile gets no word of it.
  const handGone = useCallback(function gone() {
    for (const type of ENDS) window.removeEventListener(type, gone);
    letGo.current = performance.now();
    byHand.current = false;
  }, []);
  useEffect(() => () => { window.clearTimeout(timer.current); for (const type of ENDS) window.removeEventListener(type, handGone); }, [handGone]);
  const act = () => { window.clearTimeout(timer.current); setHolding(false); setAgain(false); setShort(false); onHold(); };
  const what = `Hold to ${children.charAt(0).toLowerCase()}${children.slice(1)}`;
  const start = () => {
    if (!byHand.current) for (const type of ENDS) window.addEventListener(type, handGone);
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
  const isPress = (e: KeyboardEvent) => e.key === " " || e.key === "Enter";
  const word = again ? "Press again to confirm" : short ? "Keep holding" : what;
  return (
    <button {...rest} type="button" className={`ui-hold ${className}`.trim()} disabled={disabled} data-holding={holding || undefined}
      onPointerDown={(e) => { if (isVirtual(e)) letGo.current = -CLICK_MS; else if (e.button === 0) start(); }} onPointerMove={(e) => { if (holding && isOff(e)) stop(); }} onPointerUp={stop} onPointerLeave={stop} onPointerCancel={stop} onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => { if (!isPress(e)) return; e.preventDefault(); if (!e.repeat) start(); }} onKeyUp={(e) => { if (isPress(e)) stop(); }}
      onBlur={() => { stop(); setAgain(false); }}
      onClick={() => {
        if (byHand.current || performance.now() - letGo.current < CLICK_MS) return;
        if (again) act(); else { setAgain(true); say("Press again to confirm"); }
      }}>
      {word}<span aria-hidden="true">{word}</span>
    </button>
  );
}
