import { useEffect, useRef, useState } from "react";

/** The right side of a schema. `moved()` says that it shows something else now: on a narrow screen, where it stands below the list, it
 * comes into view. Focus goes to it whenever the button that had it is gone, also when `error` comes up after a save that was refused. */
export function useSidePane(error: string | null) {
  const pane = useRef<HTMLElement>(null);
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    if (turn && window.matchMedia?.("(max-width: 999px)").matches) pane.current?.scrollIntoView({ block: "start" });
  }, [turn]);
  useEffect(() => {
    if ((turn || error) && document.activeElement === document.body) pane.current?.focus({ preventScroll: true });
  }, [turn, error]);
  return { pane, moved: () => setTurn((n) => n + 1) };
}
