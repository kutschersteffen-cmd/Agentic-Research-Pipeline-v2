import { useEffect, useRef } from "react";

/** For the main part of a screen: it takes the focus when the button that had it is gone, on opening and whenever `state` changes, so the
 * keyboard goes on from there and not from the top of the page. Not while `on` is false. */
export function useKeepFocus(state: unknown, on = true) {
  const pane = useRef<HTMLElement>(null);
  useEffect(() => {
    if (on && document.activeElement === document.body) pane.current?.focus({ preventScroll: true });
  }, [state, on]);
  return pane;
}
