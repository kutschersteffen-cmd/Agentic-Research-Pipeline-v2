import { useEffect, useRef } from "react";

/** For the main part of a screen: it takes the focus when the control that had it is gone or locked, on opening and whenever `state` changes, so the
 * keyboard goes on from there and not from the top of the page. Not while `on` is false. */
export function useKeepFocus(state: unknown, on = true) {
  const pane = useRef<HTMLElement>(null);
  useEffect(() => {
    if (on && (document.activeElement === document.body || document.activeElement?.matches(":disabled"))) pane.current?.focus({ preventScroll: true });
  }, [state, on]);
  return pane;
}

/** Before a button that takes itself away: its group (with `tabIndex={-1}`) takes the focus. */
export const keepFocusInGroup = (button: HTMLElement) => button.closest<HTMLElement>("[role=group]")?.focus({ preventScroll: true });
